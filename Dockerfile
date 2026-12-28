FROM python:3.13-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 FOLIO_BIND=0.0.0.0 FOLIO_DATA=/data
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && mkdir /data && chown 10001:10001 /data
COPY folio ./folio
USER 10001:10001
EXPOSE 8080
CMD ["python","-m","folio.bootstrap"]
