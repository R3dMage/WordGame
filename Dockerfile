FROM python:3.14-slim

WORKDIR /app

COPY requirements.txt .

RUN python -m pip install --no-cache-dir -r requirements.txt

COPY app.py .
COPY startup.py .
COPY api ./api
COPY application ./application
COPY infrastructure ./infrastructure

RUN useradd --create-home appuser
RUN mkdir /data && chown appuser:appuser /data
ENV WORDGAME_DATABASE=/data/wordgame.sqlite3
USER appuser

# Docker handles lifecycle; an overridden runtime user does not need a home socket.
CMD ["gunicorn", "--no-control-socket", "--worker-class", "gthread", "--threads", "2", "--bind", "0.0.0.0:8000", "startup:create_app()"]
