import json
import os
import platform
import random
import re
import time
import tracemalloc
from datetime import datetime, timezone

import boto3
import numpy as np
import sklearn
from botocore.config import Config
from sklearn.base import clone
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (accuracy_score, confusion_matrix, f1_score, precision_score,
                             recall_score, roc_auc_score)
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline

BUCKET = os.environ["BUCKET"]
INPUT_KEY = os.environ.get("INPUT_KEY", "arabic-raw-text/combined.txt")
OUT = os.environ.get("OUT_PREFIX", "results-model/")
MAX_BYTES = int(float(os.environ.get("MAX_BYTES", "2e9")))
SAMPLING = os.environ.get("SAMPLING", "prefix")
SAMPLE_ROWS = int(os.environ.get("SAMPLE_ROWS", "1000000"))
DATA_BYTES = int(os.environ.get("DATA_BYTES", "0"))
SEED = 42
random.seed(SEED)
s3 = boto3.client("s3", region_name="eu-north-1", config=Config(retries={"max_attempts": 10}))

ARABIC_RE = re.compile("[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF\uFB50-\uFDFF\uFE70-\uFEFF]")
LATIN_RE = re.compile("[A-Za-z]")
DIGIT_RE = re.compile("[0-9\u0660-\u0669\u06F0-\u06F9]")
PUNCT_RE = re.compile("[.,;:!?\u060C\u061B\u061F]")
LOG = []


def log(msg):
    line = f"[{datetime.now(timezone.utc).strftime('%H:%M:%S')}] {msg}"
    print(line, flush=True)
    LOG.append(line)


def features(text):
    L = len(text)
    _, a = ARABIC_RE.subn("", text)
    _, l = LATIN_RE.subn("", text)
    _, d = DIGIT_RE.subn("", text)
    _, p = PUNCT_RE.subn("", text)
    words = text.split()
    wc = len(words)
    awl = (sum(len(w) for w in words) / wc) if wc else 0.0
    url = 1.0 if ("http" in text or "www." in text) else 0.0
    return [L, a / L, l / L, d / L, p / L, wc, awl, url]


def label(f):
    L, ar, _, dig, _, _, _, url = f
    return int(L >= 50 and ar >= 0.5 and dig <= 0.2 and url == 0.0)


def random_read(process):
    size = s3.head_object(Bucket=BUCKET, Key=INPUT_KEY)["ContentLength"]
    size = min(size, DATA_BYTES) if DATA_BYTES else size
    n = int(os.environ.get("RANDOM_CHUNKS", "2000"))
    chunk = 1 << 20
    rng = random.Random(SEED)
    offsets = sorted(rng.randrange(0, size - chunk) for _ in range(n))
    log(f"random sampling: {n} blocks of 1 MB across {size/1e9:.2f} GB")
    for i, off in enumerate(offsets):
        for attempt in range(1, 7):
            try:
                data = s3.get_object(Bucket=BUCKET, Key=INPUT_KEY,
                                     Range=f"bytes={off}-{off + chunk - 1}")["Body"].read()
                break
            except Exception as e:
                log(f"block {i} at {off}: {type(e).__name__}; retry {attempt}")
                time.sleep(min(30, 2 ** attempt))
        else:
            raise RuntimeError(f"block {i} failed after retries")
        lines = data.split(b"\n")
        if off > 0:
            lines = lines[1:]
        lines = lines[:-1]
        for raw in lines:
            process(raw)
        if (i + 1) % 200 == 0:
            log(f"random block {i + 1}/{n}")


def main():
    t0 = time.time()
    reservoir_X, reservoir_y, seen = [], [], 0
    pos = 0
    buf = b""
    retries = 0

    def process(raw):
        nonlocal seen
        line = raw.decode("utf-8", "replace").strip()
        if not line:
            return
        seen += 1
        f = features(line)
        if len(reservoir_X) < SAMPLE_ROWS:
            reservoir_X.append(f)
            reservoir_y.append(label(f))
        else:
            j = random.randint(0, seen - 1)
            if j < SAMPLE_ROWS:
                reservoir_X[j] = f
                reservoir_y[j] = label(f)
        if seen % 2_000_000 == 0:
            log(f"read {(pos + len(buf))/1e9:.2f} GB, lines {seen:,}, sample {len(reservoir_X):,}")

    if SAMPLING == "random":
        random_read(process)
    while SAMPLING != "random":
        start = pos + len(buf)
        if start >= MAX_BYTES:
            break
        try:
            body = s3.get_object(Bucket=BUCKET, Key=INPUT_KEY, Range=f"bytes={start}-{MAX_BYTES - 1}")["Body"]
            for chunk in body.iter_chunks(chunk_size=16 * 1024 * 1024):
                buf += chunk
                parts = buf.split(b"\n")
                tail = parts.pop()
                done = len(buf) - len(tail)
                for raw in parts:
                    process(raw)
                pos += done
                buf = tail
            break
        except Exception as e:
            retries += 1
            if retries > 50:
                raise
            log(f"stream error at byte {pos + len(buf):,} ({type(e).__name__}); retry {retries}")
            time.sleep(min(60, 2 ** min(retries, 6)))
    if buf.strip():
        process(buf)
    log(f"sample done: lines seen {seen:,}, sample {len(reservoir_X):,}, positives {sum(reservoir_y):,}, retries {retries}")

    X = np.array(reservoir_X, dtype=float)
    y = np.array(reservoir_y, dtype=int)
    Xtr, Xte, ytr, yte = train_test_split(X, y, test_size=0.2, stratify=y, random_state=SEED)

    t_base = time.perf_counter()
    base_pred = (Xte[:, 0] >= 50).astype(int)
    base_seconds = time.perf_counter() - t_base
    tracemalloc.start()
    (Xte[:, 0] >= 50).astype(int)
    base_gb = tracemalloc.get_traced_memory()[1] / 1e9
    tracemalloc.stop()
    base_score = Xte[:, 0]

    models = {
        "Logistic regression": make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000)),
        "Gradient-boosted trees": HistGradientBoostingClassifier(max_iter=200, random_state=SEED),
    }
    results = {"Baseline: length >= 50 rule": {
        "accuracy": accuracy_score(yte, base_pred), "precision": precision_score(yte, base_pred, zero_division=0),
        "recall": recall_score(yte, base_pred, zero_division=0), "f1": f1_score(yte, base_pred, zero_division=0),
        "roc_auc": roc_auc_score(yte, base_score), "confusion_matrix": confusion_matrix(yte, base_pred).tolist(),
        "fit_seconds": base_seconds, "peak_memory_gb": base_gb}}
    for name, m in models.items():
        t_fit = time.perf_counter()
        m.fit(Xtr, ytr)
        fit_seconds = time.perf_counter() - t_fit
        tracemalloc.start()
        clone(m).fit(Xtr, ytr)
        peak_gb = tracemalloc.get_traced_memory()[1] / 1e9
        tracemalloc.stop()
        pred = m.predict(Xte)
        prob = m.predict_proba(Xte)[:, 1]
        results[name] = {
            "accuracy": accuracy_score(yte, pred), "precision": precision_score(yte, pred, zero_division=0),
            "recall": recall_score(yte, pred, zero_division=0), "f1": f1_score(yte, pred, zero_division=0),
            "roc_auc": roc_auc_score(yte, prob), "confusion_matrix": confusion_matrix(yte, pred).tolist(),
            "fit_seconds": fit_seconds, "peak_memory_gb": peak_gb}
        log(f"{name}: f1={results[name]['f1']:.4f} auc={results[name]['roc_auc']:.4f}")

    out = {
        "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "sample_source": (f"{int(os.environ.get('RANDOM_CHUNKS', '2000'))} random 1 MB blocks of the analysed {DATA_BYTES/1e9:.2f} GB of {INPUT_KEY}"
                          if SAMPLING == "random" else f"first {MAX_BYTES/1e9:.1f} GB of {INPUT_KEY}"),
        "sample_lines": int(len(y)),
        "positive_rate": float(y.mean()),
        "test_size": int(len(yte)),
        "label_rule": "length >= 50, Arabic share >= 50%, digits <= 20%, no link (duplicates excluded)",
        "features": ["chars", "arabic_share", "latin_share", "digit_share", "punct_share", "words", "avg_word_len", "has_link"],
        "results": results,
        "runtime_seconds": round(time.time() - t0),
        "versions": {"python": platform.python_version(), "numpy": np.__version__, "scikit-learn": sklearn.__version__},
    }
    s3.put_object(Bucket=BUCKET, Key=OUT + "model_results.json", Body=json.dumps(out, ensure_ascii=False).encode("utf-8"),
                  ContentType="application/json")
    s3.put_object(Bucket=BUCKET, Key=OUT + "run_log.txt", Body=("\n".join(LOG) + "\n").encode("utf-8"),
                  ContentType="text/plain; charset=utf-8")
    log("results written")


if __name__ == "__main__":
    main()
