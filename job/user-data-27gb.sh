#!/bin/bash
PART=all
exec > /var/log/run27.log 2>&1
set -x
B=fw2-arb-sample-110936969125
R=eu-north-1
BYTES=27850000000
up() { aws s3 cp /var/log/run27.log s3://$B/logs-27gb/run-$PART.log --region $R; }
date -u
nproc; free -g
dnf install -y docker gawk python3-pip zstd
systemctl enable --now docker
mkdir -p /opt/job /data
aws s3 cp s3://$B/code-27gb/ /opt/job/ --recursive --region $R
cd /opt/job
if [ "$PART" != models ]; then
docker build -t arb-stats:27 .
for attempt in 1 2 3; do
  docker run --rm --network host -e BUCKET=$B -e INPUT_KEY=arabic-raw-text/combined.txt -e OUT_PREFIX=results-27gb/ \
    -e AWS_REGION=$R -e MAX_BYTES=$BYTES -e CKPT_EVERY_S=999999 arb-stats:27 && break
  sleep 30
done
up
fi
if [ "$PART" != stats ]; then
pip3 install --quiet boto3 numpy scikit-learn
BUCKET=$B OUT_PREFIX=results-27gb/ SAMPLING=random RANDOM_CHUNKS=2000 DATA_BYTES=$BYTES SAMPLE_ROWS=1000000 python3 -u job_model.py
up
aws s3 cp s3://$B/arabic-raw-text/combined.txt - --region $R 2>/dev/null | head -c $BYTES | grep -v '^[[:space:]]*$' \
  | LC_ALL=C sort -S 2G --parallel=2 --compress-program=zstd -T /data | LC_ALL=C uniq -c \
  | gawk '{t+=$1; d++} END{printf "{\"total_nonempty\": %d, \"distinct\": %d, \"duplicate_occurrences\": %d, \"duplicate_rate\": %.6f, \"method\": \"exact: sort and count\", \"generated\": \"%s\"}\n", t, d, t-d, (t-d)/t, strftime("%Y-%m-%dT%H:%M:%SZ")}' > /data/dedup.json
aws s3 cp /data/dedup.json s3://$B/results-27gb/dedup.json --region $R
fi
date -u
up
shutdown -h now
