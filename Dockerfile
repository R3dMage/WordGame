FROM python:3.14-slim

WORKDIR /app

COPY requirements.txt .

RUN python -m pip install --no-cache-dir -r requirements.txt

COPY app.py .

RUN useradd --create-home appuser
USER appuser

CMD ["gunicorn", "--worker-class", "gthread", "--threads", "2", "--bind", "0.0.0.0:8000", "app:app"]
