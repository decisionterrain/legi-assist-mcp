FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    LEGI_ASSIST_DATA_DIR=/data
WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY src/legi_assist_mcp/*.py ./src/legi_assist_mcp/
RUN pip install --no-cache-dir .
USER 10001:10001
ENTRYPOINT ["legi-assist-mcp"]
