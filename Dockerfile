FROM python:3.12-slim

# Install OpenJDK for Java (javac + java) code execution
RUN apt-get update && apt-get install -y --no-install-recommends default-jdk && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

ENV PORT=10000
EXPOSE 10000

CMD ["sh", "-c", "uvicorn run:app --host 0.0.0.0 --port ${PORT:-10000}"]
