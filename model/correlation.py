import json
import os
import random
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from scipy.stats import spearmanr

from job_model import BUCKET, DATA_BYTES, INPUT_KEY, SEED, features, s3

NAMES = ["chars", "arabic_share", "latin_share", "digit_share", "punct_share", "words", "avg_word_len", "has_link"]
BLOCK = 1 << 20


def read(offset):
    body = s3.get_object(Bucket=BUCKET, Key=INPUT_KEY, Range=f"bytes={offset}-{offset + BLOCK - 1}")["Body"].read()
    lines = (raw.decode("utf-8", "replace").strip() for raw in body.split(b"\n")[1:-1])
    return [features(line) for line in lines if line]


blocks = int(os.environ.get("RANDOM_CHUNKS", "200"))
rng = random.Random(SEED)
offsets = sorted(rng.randrange(0, DATA_BYTES - BLOCK) for _ in range(blocks))
with ThreadPoolExecutor(8) as pool:
    X = np.array([row for rows in pool.map(read, offsets) for row in rows])
C = spearmanr(X).statistic
json.dump({"method": "Spearman", "blocks": blocks, "lines": len(X), "features": NAMES, "matrix": C.round(4).tolist()},
          open(sys.argv[1], "w"), indent=1)
