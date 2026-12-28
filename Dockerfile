FROM python:3.12-slim
WORKDIR /srv/examhub
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 EXAMHUB_ENV=production
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
COPY templates ./templates
COPY static ./static
COPY run.py manage.py ./
USER 65534:65534
EXPOSE 8000
CMD ["python","-m","uvicorn","run:app","--host","0.0.0.0","--port","8000","--timeout-graceful-shutdown","110"]
