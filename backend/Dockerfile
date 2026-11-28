FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 PATH="/app/.venv/bin:$PATH"
RUN pip install --no-cache-dir uv==0.13.10
WORKDIR /app

COPY pyproject.toml uv.lock .python-version ./
COPY src ./src
RUN uv sync --frozen --no-dev

CMD ["python", "-m", "sga.synthetic.generate", "--dry-run"]
