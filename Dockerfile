FROM python:3.12-slim-bookworm
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/app/src \
    IMAGE_ROOT=/data HEALTH_FILE=/tmp/vision-inspection.connected
WORKDIR /app
COPY requirements.txt requirements.txt
RUN pip install --no-cache-dir -r requirements.txt
ARG INSTALL_YOLO=0
RUN if [ "$INSTALL_YOLO" = 1 ]; then \
    apt-get update && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 && \
    rm -rf /var/lib/apt/lists/* && \
    pip install --no-cache-dir torch==2.15.0+cpu torchvision==0.29.2+cpu --index-url https://download.pytorch.org/whl/cpu && \
    pip install --no-cache-dir ultralytics==8.4.220; fi
ARG INSTALL_OPENVINO=0
RUN if [ "$INSTALL_OPENVINO" = 1 ]; then pip install --no-cache-dir openvino==2026.4.1; fi
COPY src/ src/
HEALTHCHECK --interval=3s --timeout=2s --start-period=10s --retries=3 \
  CMD test -f "$HEALTH_FILE"
ENTRYPOINT ["python", "-m", "vision_inspection"]
