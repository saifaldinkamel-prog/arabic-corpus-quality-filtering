#!/bin/bash
CORES=2
exec > /var/log/spark27.log 2>&1
set -x
B=fw2-arb-sample-110936969125
R=eu-north-1
export HOME=/root PATH=$PATH:/usr/local/bin
OUT=s3://$B/results-spark-27gb
up() { aws s3 cp /var/log/spark27.log s3://$B/logs-27gb/spark-$CORES-cores.log --region $R --only-show-errors; }
shutdown -h +150
date -u; nproc; free -g
dnf install -y java-17-amazon-corretto-headless python3-pip
pip3 install --quiet pyspark==3.5.3
mkdir -p /data/parts /data/events /data/tmp
cd /data
aws s3 cp s3://$B/code-27gb/spark_filter.py . --region $R
aws s3 cp s3://$B/arabic-raw-text/combined.txt - --region $R 2>/dev/null | head -c 27850000000 | split -C 6962500000 -d - parts/p
ls -l parts; up
P=(parts/p*)
for n in 1 2 ${#P[@]}; do
  echo 3 > /proc/sys/vm/drop_caches
  spark-submit --master "local[$CORES]" --driver-memory 5g --conf spark.local.dir=/data/tmp \
    --conf spark.eventLog.enabled=true --conf spark.eventLog.dir=file:/data/events \
    spark_filter.py $CORES 5g out-$CORES-$n.json "${P[@]:0:$n}"
  aws s3 cp out-$CORES-$n.json $OUT/ --region $R
  aws s3 cp events $OUT/events/ --recursive --region $R --only-show-errors
  up
done
date -u; up
shutdown -h now
