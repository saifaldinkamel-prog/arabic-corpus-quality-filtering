# Arabic Text Corpus Quality Filtering at Scale on AWS

Measures and filters the quality of 27.85 GB of Arabic text on AWS, then tests whether trained models beat a simple rule.

[Live dashboard](https://arabic-corpus-dashboard-110936969125.s3.eu-north-1.amazonaws.com/dashboard.html) · [Report](report/Arabic_Corpus_Quality_Filtering_Report.pdf) · [Demo video](demo/Arabic_Corpus_Quality_Filtering_Demo.mp4)

![Share of lines that pass each rule](presentation/charts/filter_pass_rates.png)

## Results

| Measure | Result |
|---|---|
| Lines analysed | 83.1 million |
| Characters | 15.5 billion |
| Exact repeated lines | 31.7% |
| Lines that pass all five rules | 53.5 million (64.5%) |
| Run time on one EC2 server | 1,970 seconds |

A line passes if it has at least 50 characters, at least 50% Arabic script, at most 20% digits, no link, and is not a repeat.

| Model (200,000 test lines) | F1 | ROC AUC |
|---|---|---|
| Baseline: length rule only | 0.9962 | 0.9864 |
| Logistic regression | 0.9880 | 0.9913 |
| Gradient-boosted trees | 0.9999 | 1.0000 |

The labels come from the quality rules, so these scores show how well a model learns the rules, not human judgement.

**Built with:** Python, PySpark, scikit-learn, Docker, Amazon S3 and EC2

## Dataset

The first 27.85 GB of [ARABIC-RAW-TEXT](https://huggingface.co/datasets/riotu-lab/ARABIC-RAW-TEXT) (49.25 GB), stored in
`s3://fw2-arb-sample-110936969125/arabic-raw-text/combined.txt` (eu-north-1).

## Files

| Path | Purpose |
|---|---|
| `job/job_ckpt.py` | Statistics and the five quality rules |
| `job/dashboard.py` | HTML dashboard |
| `job/show_results.py` | Prints the saved results |
| `job/user-data-27gb.sh` | Runs all jobs on an EC2 server |
| `spark/spark_filter.py` | Same rules in PySpark, with exact duplicates and timing |
| `spark/user-data-spark-27gb.sh` | Runs the PySpark job on an EC2 server |
| `model/job_model.py` | Baseline and classifiers |
| `model/correlation.py` | Correlations between line features |
| `presentation/make_charts.py` | Charts |
| `results-27gb/`, `logs/`, `screenshots/` | Results, execution logs, server and Spark UI screenshots |
| `report/`, `presentation/`, `demo/` | Report, slides and demo video |

## Run the pipeline

1. Upload the code to S3 (`job_ckpt.py` is uploaded as `job.py`):

   ```
   aws s3 cp job/Dockerfile s3://fw2-arb-sample-110936969125/code-27gb/Dockerfile
   aws s3 cp job/job_ckpt.py s3://fw2-arb-sample-110936969125/code-27gb/job.py
   aws s3 cp job/dashboard.py s3://fw2-arb-sample-110936969125/code-27gb/dashboard.py
   aws s3 cp model/job_model.py s3://fw2-arb-sample-110936969125/code-27gb/job_model.py
   ```

2. Run `job/user-data-27gb.sh` as root on an Amazon Linux 2023 EC2 server that can read and write the bucket.
   The server stops itself at the end.
   The PySpark test runs the same way: upload `spark/spark_filter.py` to `code-27gb/` and run `spark/user-data-spark-27gb.sh`.
3. Download the results:

   ```
   aws s3 cp s3://fw2-arb-sample-110936969125/results-27gb/ results-27gb/ --recursive
   ```

4. Compute the correlations:

   ```
   cd model
   BUCKET=fw2-arb-sample-110936969125 DATA_BYTES=27850000000 python correlation.py ../results-27gb/correlation.json
   ```

## Demo

Video of an end-to-end run: `demo/Arabic_Corpus_Quality_Filtering_Demo.mp4`. The same steps on 100 MB:

```
export BUCKET=fw2-arb-sample-110936969125 INPUT_KEY=arabic-raw-text/combined.txt OUT_PREFIX=results-demo/
MAX_BYTES=100000000 python job/job_ckpt.py
SAMPLING=random RANDOM_CHUNKS=60 SAMPLE_ROWS=100000 DATA_BYTES=27850000000 python model/job_model.py
```

## Build the charts

```
pip install matplotlib arabic-reshaper python-bidi
python presentation/make_charts.py results-27gb presentation/charts
```

## Team

Serageldin Mohamed, Mahmoud Hossam and Seifeldin Kamel.
Project for the Big Data Analytics course (CS455) at MSA University, supervised by Dr. Rabab Nabawy.
