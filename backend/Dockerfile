FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 PATH="/app/.venv/bin:$PATH"
RUN pip install --no-cache-dir uv==0.13.10 \
    && useradd --system --uid 10001 --no-create-home --shell /usr/sbin/nologin app
WORKDIR /app

COPY pyproject.toml uv.lock .python-version ./
COPY src ./src
RUN uv sync --frozen --no-dev

# D6 : l'API ne tourne pas en root ; les services `seed`, `graph-seed` et `hr-bootstrap` du
# compose remplacent la commande mais gardent cet utilisateur.
USER app
EXPOSE 8000
CMD ["uvicorn", "sga.main:app", "--host", "0.0.0.0", "--port", "8000"]
