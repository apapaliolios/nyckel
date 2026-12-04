FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 TZ=Europe/Stockholm NYCKEL_DB=/data/nyckel.db NYCKEL_SCHEDULER=1
WORKDIR /app
COPY pyproject.toml ./
COPY nyckel ./nyckel
RUN pip install --no-cache-dir .
COPY config.yaml ./
VOLUME /data
EXPOSE 8000
HEALTHCHECK CMD python -c "import urllib.request;urllib.request.urlopen('http://localhost:8000/healthz')"
CMD ["nyckel", "serve", "--port", "8000"]
