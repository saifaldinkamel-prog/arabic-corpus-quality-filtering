FROM python:3.12-slim
RUN pip install --no-cache-dir boto3
WORKDIR /app
COPY job.py dashboard.py /app/
CMD ["python","-u","job.py"]
