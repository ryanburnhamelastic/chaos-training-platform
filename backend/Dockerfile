FROM python:3.12-slim

WORKDIR /app

COPY pyproject.toml README.md ./
COPY chaos_platform ./chaos_platform

RUN pip install --no-cache-dir -e .

EXPOSE 8000

CMD ["uvicorn", "chaos_platform.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
