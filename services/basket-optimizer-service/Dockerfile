FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY services/basket-optimizer-service/requirements.txt /tmp/requirements.txt
RUN pip install --upgrade pip && pip install -r /tmp/requirements.txt && rm -f /tmp/requirements.txt

COPY packages/pricing-core-py /app/packages/pricing-core-py
COPY services/basket-optimizer-service /app/services/basket-optimizer-service
RUN pip install --no-deps /app/packages/pricing-core-py /app/services/basket-optimizer-service

RUN useradd --create-home --uid 10001 appuser
USER appuser

EXPOSE 8002

HEALTHCHECK --interval=10s --timeout=3s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8002/api/v1/basket/health', timeout=2).read()"

CMD ["uvicorn", "basket_optimizer_service.app:app", "--host", "0.0.0.0", "--port", "8002", "--workers", "2"]
