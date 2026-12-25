# Wafir on a cloud host (Render): WhatsApp webhook + Muse connector + pages, with a headless
# Chromium for reading store websites.
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PLAYWRIGHT_BROWSERS_PATH=/ms-playwright \
    WAFIR_CLOUD=1 BROWSER_HEADLESS=1 BROWSER_CHANNEL=
WORKDIR /app
COPY requirements-cloud.txt .
RUN pip install -r requirements-cloud.txt && python -m playwright install --with-deps chromium
COPY . .
RUN rm -f .env && mkdir -p data
EXPOSE 10000
CMD ["python", "server.py"]
