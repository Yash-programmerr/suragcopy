FROM surag-api:latest
COPY vendor_wheels/torch-2.5.1+cpu-cp311-cp311-linux_x86_64.whl /tmp/torch-2.5.1+cpu-cp311-cp311-linux_x86_64.whl
RUN echo '07d7c9e069123d5af08b0cf0013d74f680b2d8be7d9e2cf561a52c90c55d9409  /tmp/torch-2.5.1+cpu-cp311-cp311-linux_x86_64.whl' | sha256sum -c -
RUN --mount=type=cache,target=/root/.cache/pip pip install --retries 8 --timeout 180 /tmp/torch-2.5.1+cpu-cp311-cp311-linux_x86_64.whl torchvision==0.20.1 --index-url https://download.pytorch.org/whl/cpu && rm /tmp/torch-2.5.1+cpu-cp311-cp311-linux_x86_64.whl
RUN --mount=type=cache,target=/root/.cache/pip pip install --retries 8 --timeout 180 open-clip-torch==3.2.0
ENV HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
CMD ["celery", "-A", "app.workers.celery_app:celery_app", "worker", "--loglevel=info", "--concurrency=1", "--queues=ml"]
