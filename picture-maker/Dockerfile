# picture-maker: draws the Kindle wall display picture.
FROM python:3.12-slim

# The font the approved layout uses (DejaVu Sans Bold).
RUN apt-get update \
 && apt-get install -y --no-install-recommends fonts-dejavu-core \
 && rm -rf /var/lib/apt/lists/*

# Run as an ordinary user, not root.
RUN useradd --system --uid 10001 --no-create-home --shell /usr/sbin/nologin picture

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app/ app/

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    CONFIG_PATH=/config/config.yaml

USER picture
EXPOSE 8099

HEALTHCHECK --interval=60s --timeout=10s --start-period=20s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8099/health', timeout=8).read().startswith(b'ok') else 1)"

CMD ["python", "-m", "app.server"]
