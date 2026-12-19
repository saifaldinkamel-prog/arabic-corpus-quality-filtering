import collections
import json
import os
import re
import time
from datetime import datetime, timezone

import boto3
from botocore.config import Config

BUCKET = os.environ["BUCKET"]
INPUT_KEY = os.environ["INPUT_KEY"]
OUT_PREFIX = os.environ.get("OUT_PREFIX", "results/")
MAX_LINES = int(os.environ.get("MAX_LINES", "0"))
SAMPLE_LINES = 300_000
PROGRESS_EVERY = 2_000_000
REGION = os.environ.get("AWS_REGION", "eu-north-1")

s3 = boto3.client("s3", region_name=REGION,
                  config=Config(retries={"max_attempts": 10, "mode": "standard"}))

LOG_LINES = []


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def log(msg):
    line = f"[{now()}] {msg}"
    print(line, flush=True)
    LOG_LINES.append(line)


def put_json(key, obj):
    s3.put_object(Bucket=BUCKET, Key=OUT_PREFIX + key, Body=json.dumps(obj, ensure_ascii=False).encode("utf-8"),
                  ContentType="application/json")


def put_text(key, text, ctype="text/plain; charset=utf-8"):
    s3.put_object(Bucket=BUCKET, Key=OUT_PREFIX + key, Body=text.encode("utf-8"), ContentType=ctype)


ARABIC_RE = re.compile("[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF\uFB50-\uFDFF\uFE70-\uFEFF]")
LATIN_RE = re.compile("[A-Za-z]")
DIGIT_RE = re.compile("[0-9\u0660-\u0669\u06F0-\u06F9]")
WORD_RE = re.compile("[\u0600-\u06FF]+")

LEN_BINS = [(0, 9, "0-9"), (10, 49, "10-49"), (50, 99, "50-99"), (100, 199, "100-199"),
            (200, 499, "200-499"), (500, 999, "500-999"), (1000, 1999, "1000-1999"), (2000, 10**12, "2000+")]

BITS = 1 << 33
bitmap = bytearray(BITS // 8)


def seen_before(line):
    import hashlib
    h = int.from_bytes(hashlib.blake2b(line.encode("utf-8", "surrogatepass"), digest_size=8).digest(), "big")
    idx = h & (BITS - 1)
    byte, bit = idx >> 3, 1 << (idx & 7)
    if bitmap[byte] & bit:
        return True
    bitmap[byte] |= bit
    return False


CKPT_EVERY_S = int(os.environ.get("CKPT_EVERY_S", "1200"))
MAX_BYTES = int(os.environ.get("MAX_BYTES", "0"))
RESUME = os.environ.get("RESUME", "0") == "1"
RESTORED = {}


def save_checkpoint(start_offset, c, len_hist, class_counts, word_counts, samples, bytes_read):
    s3.put_object(Bucket=BUCKET, Key=OUT_PREFIX + "ckpt/bitmap.bin", Body=bytes(bitmap))
    state = {"offset": start_offset, "c": dict(c), "len_hist": dict(len_hist),
             "class_counts": dict(class_counts), "word_counts": dict(word_counts),
             "samples": samples, "bytes_read": bytes_read, "saved": now()}
    put_json("ckpt/state.json", state)
    log(f"checkpoint saved at byte {start_offset:,} docs={c['docs']:,}")


def load_checkpoint():
    try:
        state = json.loads(s3.get_object(Bucket=BUCKET, Key=OUT_PREFIX + "ckpt/state.json")["Body"].read())
    except Exception:
        return None
    data = s3.get_object(Bucket=BUCKET, Key=OUT_PREFIX + "ckpt/bitmap.bin")["Body"].read()
    bitmap[:] = data
    log(f"resumed from checkpoint at byte {state['offset']:,} saved {state['saved']}")
    return state


def main():
    t0 = time.time()
    head = s3.head_object(Bucket=BUCKET, Key=INPUT_KEY)
    total_bytes = head["ContentLength"]
    log(f"input s3://{BUCKET}/{INPUT_KEY} size={total_bytes} bytes")

    c = collections.Counter()
    len_hist = collections.Counter()
    class_counts = collections.Counter()
    word_counts = collections.Counter()
    samples = []
    bytes_read = 0

    buf = b""
    stop = False
    offset = 0
    if RESUME:
        st = load_checkpoint()
        if st:
            offset = st["offset"]
            c = collections.Counter(st["c"])
            len_hist = collections.Counter(st["len_hist"])
            class_counts = collections.Counter(st["class_counts"])
            word_counts = collections.Counter(st["word_counts"])
            samples = st["samples"]
            bytes_read_restored = st["bytes_read"]
        else:
            bytes_read_restored = 0
            log("RESUME=1 but no checkpoint found; starting from byte 0")

    def process(raw):
        nonlocal stop
        bytes_read_local = len(raw) + 1
        line = raw.decode("utf-8", "replace").strip()
        c["lines_total"] += 1
        if not line:
            c["lines_empty"] += 1
            return bytes_read_local
        L = len(line)
        _, a = ARABIC_RE.subn("", line)
        _, l = LATIN_RE.subn("", line)
        _, d = DIGIT_RE.subn("", line)
        c["docs"] += 1
        c["chars"] += L
        c["arabic_chars"] += a
        c["latin_chars"] += l
        c["digit_chars"] += d

        for lo, hi, name in LEN_BINS:
            if lo <= L <= hi:
                len_hist[name] += 1
                break

        ar_ratio = a / L
        if ar_ratio >= 0.5:
            class_counts["arabic_dominant"] += 1
        elif l / L >= 0.5:
            class_counts["latin_dominant"] += 1
        else:
            class_counts["mixed_or_other"] += 1

        dup = seen_before(line)
        len_ok = L >= 50
        ar_ok = ar_ratio >= 0.5
        dig_ok = (d / L) <= 0.2
        url_ok = ("http" not in line) and ("www." not in line)
        uniq_ok = not dup
        if dup:
            c["dup_docs"] += 1
        for name, ok in (("len_ge_50", len_ok), ("arabic_ge_50pct", ar_ok), ("digits_le_20pct", dig_ok),
                         ("no_url", url_ok), ("not_duplicate", uniq_ok)):
            if ok:
                c["pass_" + name] += 1
        if len_ok and ar_ok and dig_ok and url_ok and uniq_ok:
            c["pass_all"] += 1
            if len(samples) < 20 and c["docs"] % 97 == 0:
                samples.append(line[:240])

        if c["docs"] <= SAMPLE_LINES:
            word_counts.update(WORD_RE.findall(line))

        if c["docs"] % PROGRESS_EVERY == 0:
            elapsed = time.time() - t0
            log(f"progress docs={c['docs']:,} bytes_read~{bytes_read_local_total[0]:,} "
                f"elapsed={elapsed:.0f}s rate={bytes_read_local_total[0]/max(elapsed,1)/1e6:.1f} MB/s")
            put_text("progress.json", json.dumps({"docs": c["docs"], "elapsed_s": round(elapsed),
                                                 "updated": now()}), "application/json")
            put_text("run_log.txt", "\n".join(LOG_LINES) + "\n")
        if MAX_LINES and c["docs"] >= MAX_LINES:
            stop = True
        return bytes_read_local

    bytes_read_local_total = [bytes_read_restored if RESUME else 0]
    retries = 0
    last_ckpt = time.time()
    end_byte = min(total_bytes, MAX_BYTES) if MAX_BYTES else total_bytes
    while offset < end_byte and not stop:
        try:
            body = s3.get_object(Bucket=BUCKET, Key=INPUT_KEY, Range=f"bytes={offset}-{end_byte - 1}")["Body"]
            for chunk in body.iter_chunks(chunk_size=16 * 1024 * 1024):
                offset += len(chunk)
                buf += chunk
                parts = buf.split(b"\n")
                buf = parts.pop()
                for raw in parts:
                    bytes_read_local_total[0] += process(raw)
                    if stop:
                        break
                if stop:
                    break
                if time.time() - last_ckpt >= CKPT_EVERY_S:
                    save_checkpoint(offset - len(buf), c, len_hist, class_counts, word_counts, samples, bytes_read_local_total[0])
                    last_ckpt = time.time()
            retries = 0
        except Exception as exc:
            retries += 1
            log(f"read interrupted at byte {offset} ({type(exc).__name__}: {exc}); resuming, retry {retries}")
            if retries > 50:
                raise
            time.sleep(min(60, 2 ** min(retries, 6)))
    if buf and not stop:
        bytes_read_local_total[0] += process(buf)

    elapsed = time.time() - t0
    docs = c["docs"]
    chars = c["chars"]
    stats = {
        "input": f"s3://{BUCKET}/{INPUT_KEY}",
        "input_bytes": total_bytes,
        "full_file_processed": (not stop) and end_byte == total_bytes,
        "byte_limit": end_byte,
        "generated_utc": now(),
        "runtime_seconds": round(elapsed),
        "documents_nonempty_lines": docs,
        "empty_lines": c["lines_empty"],
        "total_characters": chars,
        "avg_chars_per_doc": round(chars / max(docs, 1), 1),
        "char_mix": {
            "arabic_share": round(c["arabic_chars"] / max(chars, 1), 4),
            "latin_share": round(c["latin_chars"] / max(chars, 1), 4),
            "digit_share": round(c["digit_chars"] / max(chars, 1), 4),
        },
        "document_classes": dict(class_counts),
        "length_histogram": [{"bin": name, "count": len_hist[name]} for _, _, name in LEN_BINS],
        "quality_filter": {
            "rules": {
                "len_ge_50": "at least 50 characters",
                "arabic_ge_50pct": "at least 50% of characters are Arabic script",
                "digits_le_20pct": "at most 20% digits",
                "no_url": "no http or www. link",
                "not_duplicate": "not a repeat of an earlier line (approximate, see note)",
            },
            "pass_rate": {name: round(c["pass_" + name] / max(docs, 1), 4)
                          for name in ["len_ge_50", "arabic_ge_50pct", "digits_le_20pct",
                                       "no_url", "not_duplicate", "all"]},
            "docs_passing_all": c["pass_all"],
            "duplicate_rate_estimate": round(c["dup_docs"] / max(docs, 1), 4),
            "duplicate_note": "Bitmap-based, so collisions can overcount duplicates (upper bound, about 1 percent at most).",
        },
        "top_words_sample": {"sample_docs": min(docs, SAMPLE_LINES),
                             "words": word_counts.most_common(50)},
        "sample_passing_docs": samples,
        "throughput_mb_s": round(bytes_read_local_total[0] / max(elapsed, 1) / 1e6, 2),
    }
    put_json("stats.json", stats)
    log(f"stats written: docs={docs:,} chars={chars:,} runtime={elapsed:.0f}s")

    import dashboard
    html = dashboard.build(stats)
    put_text("dashboard.html", html, "text/html; charset=utf-8")
    log("dashboard.html written")
    put_text("run_log.txt", "\n".join(LOG_LINES) + "\n")


if __name__ == "__main__":
    main()
