import json
import sys
import time

from pyspark.sql import SparkSession, functions as F

cores, memory, out, inputs = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4:]
ARABIC = r"[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF\uFB50-\uFDFF\uFE70-\uFEFF]+"
DIGIT = r"[0-9\u0660-\u0669\u06F0-\u06F9]+"

spark = (SparkSession.builder.appName(f"arabic-quality-filter-{cores}-cores").master(f"local[{cores}]")
         .config("spark.driver.memory", memory)
         .config("spark.sql.shuffle.partitions", "200")
         .config("spark.sql.files.maxPartitionBytes", str(128 * 1024 * 1024))
         .config("spark.ui.showConsoleProgress", "false")
         .getOrCreate())
spark.sparkContext.setLogLevel("WARN")


def chars(pattern):
    return F.col("chars") - F.length(F.regexp_replace("line", pattern, ""))


t0 = time.time()
lines = (spark.read.option("lineSep", "\n").text(inputs)
         .select(F.regexp_replace("value", r"(?U)^\s+|\s+$", "").alias("line"))
         .withColumn("chars", F.length("line")).filter("chars > 0"))
features = lines.select(
    F.xxhash64("line").alias("key"), "chars", chars(ARABIC).alias("arabic"), chars(DIGIT).alias("digits"),
    (F.col("line").contains("http") | F.col("line").contains("www.")).alias("link"))
distinct = features.groupBy("key").agg(F.count("*").alias("n"), *[F.first(c).alias(c) for c in ("chars", "arabic", "digits", "link")])
rules = {"len_ge_50": F.col("chars") >= 50, "arabic_ge_50pct": F.col("arabic") / F.col("chars") >= 0.5,
         "digits_le_20pct": F.col("digits") / F.col("chars") <= 0.2, "no_url": ~F.col("link")}
every = rules["len_ge_50"] & rules["arabic_ge_50pct"] & rules["digits_le_20pct"] & rules["no_url"]
row = distinct.agg(
    F.sum("n").alias("lines"), F.count("*").alias("distinct"), F.sum(F.col("n") * F.col("chars")).alias("characters"),
    *[F.sum(F.when(rule, F.col("n")).otherwise(0)).alias(name) for name, rule in rules.items()],
    F.sum(F.when(every, 1).otherwise(0)).alias("kept")).first().asDict()
row.update(cores=int(cores), seconds=round(time.time() - t0, 1), files=len(inputs), spark=spark.version)
print(json.dumps(row), flush=True)
json.dump(row, open(out, "w"))
spark.stop()
