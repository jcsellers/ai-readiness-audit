FROM apify/actor-python:3.12

COPY pyproject.toml uv.lock README.md ./
COPY src ./src
RUN pip install --no-cache-dir . && python -c "import ai_readiness_audit.main"

CMD ["python", "-m", "ai_readiness_audit"]
