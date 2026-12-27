FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=8080 DATA_DIR=/data
RUN useradd -r -u 10001 -s /usr/sbin/nologin appuser && mkdir /data && chown appuser:appuser /data
COPY --chown=appuser:appuser server.py schema.sql ./
COPY --chown=appuser:appuser static ./static
USER appuser
EXPOSE 8080
HEALTHCHECK --interval=20s --timeout=5s --start-period=15s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/health', timeout=3)"
CMD ["python","server.py"]
