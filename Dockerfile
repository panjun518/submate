FROM python:3.12-slim
WORKDIR /app
COPY submate ./submate
ENV MEDIA_DIR=/media SUB_POOL_DIR=/subs PORT=8765 TZ=Asia/Shanghai
VOLUME ["/media", "/subs"]
EXPOSE 8765
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8765/')" || exit 1
CMD ["python", "-m", "submate", "serve"]
