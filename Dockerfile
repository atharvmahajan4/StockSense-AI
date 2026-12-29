FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 TZ=Asia/Kolkata OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
RUN apt-get update && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 libgomp1 tzdata && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd -m stocksense
COPY benchmark.json services.py app.py intelligence.py retail.py storage.py index.html reader.js recovery.js THIRD_PARTY.md ./
USER stocksense
CMD ["sh","-c","exec python -m uvicorn app:app --host 0.0.0.0 --port ${PORT:-8000}"]
