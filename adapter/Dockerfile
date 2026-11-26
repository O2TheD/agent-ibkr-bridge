FROM python:3.12-slim
RUN pip install --no-cache-dir uv
WORKDIR /app
COPY pyproject.toml uv.lock* ./
RUN uv sync --frozen --no-dev || uv sync --no-dev
COPY ibkr_bridge ./ibkr_bridge
EXPOSE 8080
CMD ["uv", "run", "uvicorn", "ibkr_bridge.main:app", "--host", "0.0.0.0", "--port", "8080"]
