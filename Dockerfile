FROM python:3.12-slim AS builder

WORKDIR /build

RUN apt-get update && apt-get install -y --no-install-recommends curl \
    && curl -fsSL -o /usr/local/bin/dbmate https://github.com/amacneil/dbmate/releases/latest/download/dbmate-linux-amd64 \
    && chmod +x /usr/local/bin/dbmate \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir --user -r requirements.txt

FROM python:3.12-slim

WORKDIR /app

COPY --from=builder /usr/local/bin/dbmate /usr/local/bin/dbmate
COPY --from=builder /root/.local /root/.local
ENV PATH=/root/.local/bin:$PATH

COPY db ./db
COPY app ./app
COPY models.yaml .

EXPOSE 8090

CMD ["sh", "-c", "dbmate -d db/migrations -u $DATABASE_URL up && uvicorn app.main:app --host 0.0.0.0 --port 8090 --timeout-graceful-shutdown 65"]
