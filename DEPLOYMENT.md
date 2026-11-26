# Deployment Information

## Public URL
https://agent-production-f8d277fb.up.railway.app

## Platform
- **Platform:** Railway (deploy trực tiếp từ thư mục `06-lab-complete/` bằng `railway.toml` và multi-stage `Dockerfile`)
- **Services:** `agent` (FastAPI + Uvicorn 2 workers) + `Redis` (Railway managed Redis)

## Test Commands

Đặt biến môi trường trước khi chạy:

```bash
BASE="https://agent-production-f8d277fb.up.railway.app"
AGENT_API_KEY="<YOUR_AGENT_API_KEY>"
```

### 1. Health Check (200)

```bash
curl -sS -o /dev/null -w '%{http_code}\n' "$BASE/health"
# Output: 200
# Body: {"status":"ok","environment":"production","uptime_seconds":272.1}
```

### 2. Readiness Check (200 — kết nối Redis thành công)

```bash
curl -sS -o /dev/null -w '%{http_code}\n' "$BASE/ready"
# Output: 200
# Body: {"status":"ready"}
```

### 3. API Test không có API Key (401)

```bash
curl -sS -o /dev/null -w '%{http_code}\n' -X POST "$BASE/ask" \
  -H 'Content-Type: application/json' \
  -d '{"question":"Hello"}'
# Output: 401
# Body: {"detail":"Missing or invalid API key"}
```

### 4. API Test có API Key hợp lệ (200)

```bash
curl -sS -o /dev/null -w '%{http_code}\n' -X POST "$BASE/ask" \
  -H 'Content-Type: application/json' \
  -H "X-API-Key: $AGENT_API_KEY" \
  -d '{"question":"Hello"}'
# Output: 200
# Body: {"question":"Hello","answer":"Agent đang hoạt động tốt! (mock response) Hỏi thêm câu hỏi đi nhé.","cost_usd":1.59e-05}
```

## Environment Variables Set (trên Railway Dashboard / CLI — không lưu secret trong repo)
- `PORT` (`8000`)
- `ENVIRONMENT` (`production`)
- `REDIS_URL` (`${{Redis.REDIS_URL}}`)
- `AGENT_API_KEY` *(đặt trên Railway secret, không commit)*
- `RATE_LIMIT_PER_MINUTE` (`10`)
- `DAILY_BUDGET_USD` (`1.0`)
- `MONTHLY_BUDGET_USD` (`10.0`)

## Screenshots
- [Deployment dashboard](screenshots/dashboard.png)
- [Service running](screenshots/running.png)
- [Test results](screenshots/test.png)
