FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends default-jdk-headless && rm -rf /var/lib/apt/lists/*
WORKDIR /grader
COPY app/runner.py judge/entry.py ./
USER 65534:65534
ENTRYPOINT ["python","-B","/grader/entry.py"]
