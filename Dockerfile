FROM python:3.12-slim
WORKDIR /srv
ENV PYTHONUNBUFFERED=1 DB_PATH=/data/records.db
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
RUN useradd --create-home appuser && mkdir -p /data && chown appuser /data
USER appuser
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/status')"
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
