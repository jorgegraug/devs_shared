FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY run.py .

RUN useradd --create-home appuser && mkdir -p /app/instance /app/copias && chown -R appuser /app
USER appuser

EXPOSE 8765
CMD ["waitress-serve", "--listen=0.0.0.0:8765", "--threads=8", "--call", "app:create_app"]
