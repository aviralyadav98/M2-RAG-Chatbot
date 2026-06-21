# Deployment Plan — HDFC MF FAQ Assistant

Production deployment guide for the RAG-based FAQ chatbot.  
Two paths are covered: **Docker on a VPS** (recommended) and **bare-metal Linux** (alternative).

---

## 1. Stack at a Glance

| Component | Technology | Notes |
|---|---|---|
| API + UI server | FastAPI + uvicorn | Single process, port 8000 |
| LLM | Groq API (`llama-3.3-70b-versatile`) | External — only API key required |
| Embeddings | BGE-small-en-v1.5 (CPU) | ~130 MB, cached after first run |
| Vector store | ChromaDB (file-based) | Lives in `./data/index/` |
| Daily scheduler | APScheduler (blocking) | Separate process from the API |
| Scraper | Playwright + headless Chromium | Used only during ingestion |

---

## 2. Infrastructure Requirements

| Resource | Minimum | Recommended |
|---|---|---|
| RAM | 1 GB | 2 GB |
| vCPU | 1 | 2 |
| Disk | 5 GB | 10 GB |
| OS | Ubuntu 22.04 LTS | Ubuntu 22.04 LTS |
| Open ports | 80, 443 | 80, 443 |

**Suitable providers:** DigitalOcean Droplet ($6/mo), Hetzner CX22 (€4/mo), AWS EC2 t3.micro, Render Web Service (free tier), Railway.

**Not needed:** GPU, Redis, PostgreSQL, a separate database process.

---

## 3. Option A — Docker (Recommended)

### 3.1 Dockerfile

Place at project root alongside `requirements.txt`.

```dockerfile
FROM python:3.12-slim

# System deps for Playwright Chromium
RUN apt-get update && apt-get install -y \
    wget curl gnupg ca-certificates \
    libglib2.0-0 libnss3 libnspr4 libatk1.0-0 libatk-bridge2.0-0 \
    libcups2 libdrm2 libdbus-1-3 libxkbcommon0 libxcomposite1 \
    libxdamage1 libxfixes3 libxrandr2 libgbm1 libasound2 \
    --no-install-recommends && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Install Playwright's bundled Chromium (no system browser needed)
RUN playwright install chromium --with-deps

COPY . .

EXPOSE 8000
```

### 3.2 docker-compose.yml

Two services share a single `data` volume so the scheduler's ingestion writes are
immediately visible to the API server's ChromaDB reads.

```yaml
version: "3.9"

services:
  api:
    build: .
    command: uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 2
    ports:
      - "8000:8000"
    env_file: .env
    volumes:
      - mf_data:/app/data
    restart: unless-stopped
    healthcheck:
      test: ["CMD", "curl", "-f", "http://localhost:8000/health"]
      interval: 30s
      timeout: 5s
      retries: 3
      start_period: 20s

  scheduler:
    build: .
    command: python -m scheduler.daily
    env_file: .env
    volumes:
      - mf_data:/app/data
    restart: unless-stopped
    depends_on:
      api:
        condition: service_healthy

volumes:
  mf_data:
```

### 3.3 First Deploy

```bash
# 1. Clone the repo on the server
git clone <repo-url> mf-chatbot && cd mf-chatbot

# 2. Create .env from the template and fill in GROQ_API_KEY
cp .env.example .env
nano .env

# 3. Build image
docker compose build

# 4. Run ingestion once to populate the vector store before starting the API
docker compose run --rm api python -m ingestion.run

# 5. Start all services
docker compose up -d

# 6. Verify
curl http://localhost:8000/health
```

### 3.4 Updates

```bash
git pull
docker compose build
docker compose up -d --force-recreate
```

---

## 4. Option B — Bare-Metal Linux (No Docker)

### 4.1 System Setup

```bash
# Python 3.12
sudo add-apt-repository ppa:deadsnakes/ppa -y
sudo apt update && sudo apt install -y python3.12 python3.12-venv

# Playwright system dependencies
sudo apt install -y libglib2.0-0 libnss3 libnspr4 libatk1.0-0 \
  libatk-bridge2.0-0 libcups2 libdrm2 libdbus-1-3 libxkbcommon0 \
  libxcomposite1 libxdamage1 libxfixes3 libxrandr2 libgbm1 libasound2

# Clone and install
git clone <repo-url> /srv/mf-chatbot && cd /srv/mf-chatbot
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/playwright install chromium

# Populate vector store
cp .env.example .env && nano .env
.venv/bin/python -m ingestion.run
```

### 4.2 systemd — API Server

`/etc/systemd/system/mf-api.service`

```ini
[Unit]
Description=MF FAQ Assistant API
After=network.target

[Service]
User=www-data
WorkingDirectory=/srv/mf-chatbot
EnvironmentFile=/srv/mf-chatbot/.env
ExecStart=/srv/mf-chatbot/.venv/bin/uvicorn app.main:app \
    --host 127.0.0.1 --port 8000 --workers 2
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
```

### 4.3 systemd — Scheduler

`/etc/systemd/system/mf-scheduler.service`

```ini
[Unit]
Description=MF FAQ Assistant Daily Scheduler
After=network.target

[Service]
User=www-data
WorkingDirectory=/srv/mf-chatbot
EnvironmentFile=/srv/mf-chatbot/.env
ExecStart=/srv/mf-chatbot/.venv/bin/python -m scheduler.daily
Restart=always
RestartSec=30

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now mf-api mf-scheduler
sudo systemctl status mf-api mf-scheduler
```

### 4.4 Nginx Reverse Proxy + TLS

```bash
sudo apt install -y nginx certbot python3-certbot-nginx
sudo certbot --nginx -d yourdomain.com
```

`/etc/nginx/sites-available/mf-chatbot`

```nginx
server {
    listen 443 ssl;
    server_name yourdomain.com;

    ssl_certificate     /etc/letsencrypt/live/yourdomain.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/yourdomain.com/privkey.pem;

    # Security headers
    add_header X-Content-Type-Options nosniff;
    add_header X-Frame-Options DENY;
    add_header Referrer-Policy strict-origin-when-cross-origin;

    location / {
        proxy_pass         http://127.0.0.1:8000;
        proxy_set_header   Host $host;
        proxy_set_header   X-Real-IP $remote_addr;
        proxy_set_header   X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header   X-Forwarded-Proto $scheme;
        proxy_read_timeout 60s;
    }
}

server {
    listen 80;
    server_name yourdomain.com;
    return 301 https://$host$request_uri;
}
```

```bash
sudo ln -s /etc/nginx/sites-available/mf-chatbot /etc/nginx/sites-enabled/
sudo nginx -t && sudo systemctl reload nginx
```

---

## 5. Environment Variables

**Required on the server** — never commit `.env` to version control.

| Variable | Example value | Required |
|---|---|---|
| `GROQ_API_KEY` | `gsk_...` | Yes |
| `LLM_MODEL` | `llama-3.3-70b-versatile` | No (default set) |
| `CHROMA_PERSIST_DIR` | `./data/index` | No (default set) |
| `RAW_DATA_DIR` | `./data/raw` | No (default set) |
| `PROCESSED_DATA_DIR` | `./data/processed` | No (default set) |
| `LOG_LEVEL` | `INFO` | No |
| `INGESTION_HOUR_UTC` | `4` | No (= 10:00 AM IST) |
| `INGESTION_MINUTE_UTC` | `30` | No |

`.env.example` to commit alongside the code:

```env
GROQ_API_KEY=<your_groq_api_key>
LLM_MODEL=llama-3.3-70b-versatile
CHROMA_PERSIST_DIR=./data/index
RAW_DATA_DIR=./data/raw
PROCESSED_DATA_DIR=./data/processed
LOG_LEVEL=INFO
INGESTION_HOUR_UTC=4
INGESTION_MINUTE_UTC=30
```

---

## 6. First-Deploy Checklist

```
[ ] Server provisioned, SSH key added
[ ] Domain DNS A-record pointing to server IP
[ ] .env created with GROQ_API_KEY filled in
[ ] Ingestion run manually — verified "Upserted 311 chunks" in logs
[ ] API server started — /health returns {"status":"ok"}
[ ] Browser opens yourdomain.com — full UI loads
[ ] Test factual query → bot bubble with answer and source card
[ ] Test advisory query → amber refusal bubble
[ ] Scheduler service running — check next-fire time in logs
[ ] TLS certificate issued and auto-renewal confirmed (certbot timer)
[ ] /health endpoint returns 200 (for uptime monitor)
```

---

## 7. Routine Maintenance

### Manual corpus refresh

```bash
# Docker
docker compose run --rm api python -m ingestion.run

# Bare-metal
cd /srv/mf-chatbot && .venv/bin/python -m ingestion.run
```

### View live logs

```bash
# Docker
docker compose logs -f api
docker compose logs -f scheduler

# Bare-metal
sudo journalctl -fu mf-api
sudo journalctl -fu mf-scheduler
```

### Rotate GROQ_API_KEY

```bash
# 1. Edit .env with new key
# 2. Restart only the affected services
docker compose up -d --force-recreate api scheduler   # Docker
sudo systemctl restart mf-api mf-scheduler            # bare-metal
```

---

## 8. Rollback

```bash
# Docker — revert to previous image
docker compose down
git checkout <previous-commit>
docker compose build
docker compose up -d

# Bare-metal
cd /srv/mf-chatbot
git stash          # save local changes if any
git checkout <previous-commit>
sudo systemctl restart mf-api mf-scheduler
```

The ChromaDB vector store in `./data/` is not touched by a code rollback. If the
previous version relied on a different chunk schema, re-run ingestion after rollback:

```bash
python -m ingestion.run
```

---

## 9. Monitoring (Optional)

A simple uptime check is enough for this scale:

- **[UptimeRobot](https://uptimerobot.com)** (free) — monitor `GET /health`, alert on non-200
- **Log-based alerting** — grep scheduler logs for `Ingestion failed` and pipe to email/Slack

For more detail, add Prometheus metrics to FastAPI with `prometheus-fastapi-instrumentator`
and scrape from Grafana Cloud (free tier). This is not required for the current 5-scheme corpus.
