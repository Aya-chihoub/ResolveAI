FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --uid 10001 --create-home lab && mkdir /data && chown lab /data
COPY resolveai ./resolveai
COPY docs/results.json ./docs/results.json
USER lab
CMD ["uvicorn","resolveai.api:app","--host","0.0.0.0","--port","8000"]
