# Day 14 Lab — Mission Answers

> **Môn học:** AICB-P1 · VinUniversity 2026  
> **Repository:** `K5-L3B-DAY14-LePhamThanhDat-2A202604027-Deployment-Benchmark-Observability`

---

## Part 1: Localhost vs Production (CP1)

### Exercise 1.1: Anti-patterns phát hiện trong `01-localhost-vs-production/develop/app.py`

1. **Hardcode secrets ngay trong source code (dòng 17–18):**
   - `OPENAI_API_KEY = "sk-hardcoded-fake-key-never-do-this"`
   - `DATABASE_URL = "postgresql://admin:password123@localhost:5432/mydb"`
   - *Rủi ro:* Khi push lên GitHub (đặc biệt repo public), secret và mật khẩu database bị lộ ngay lập tức và lưu vĩnh viễn trong git history.
2. **Hardcode cấu hình ứng dụng (dòng 21–22):**
   - `DEBUG = True`, `MAX_TOKENS = 500` gắn cứng trong code, không thể đổi linh hoạt giữa môi trường `dev` / `staging` / `production` mà không sửa code.
3. **Dùng `print()` thay cho structured logging và in thẳng secret ra stdout (dòng 33–38):**
   - `print(f"[DEBUG] Using key: {OPENAI_API_KEY}")` làm lộ API key vào hệ thống log; text tự do không có cấu trúc JSON nên khó lọc/truy vấn trên Datadog/Loki.
4. **Không có endpoint health check & readiness probe (dòng 42–43):**
   - Thiếu `/health` và `/ready`, nên cloud platform hoặc load balancer không biết container còn sống hay đã sẵn sàng nhận traffic để restart hoặc điều hướng.
5. **Bind cứng `host="localhost"` và `port=8000` (dòng 51–52):**
   - `host="localhost"` chỉ nghe trên loopback `127.0.0.1`, bên ngoài Docker container hoặc platform cloud không gọi vào được; `port=8000` cố định bỏ qua biến `PORT` do Railway/Render/Cloud Run cấp phát động.
6. **Bật `reload=True` trong cấu hình chạy mặc định (dòng 53):**
   - File watcher tiêu tốn CPU/RAM và có thể tự restart process bất ngờ khi chạy production.
7. **Không xử lý Graceful Shutdown & không có input validation cho JSON body (dòng 30–31):**
   - `POST /ask` nhận `question` qua query string (`question: str`) thay vì JSON body có schema validation; thiếu `SIGTERM` handler / `lifespan` cleanup nên request đang chạy có thể bị ngắt ngang khi container tắt.

---

### Exercise 1.2: Kết quả chạy bản `develop`

Lệnh gọi (`01-localhost-vs-production/develop/app.py` nhận `question` qua query param):

```bash
curl -sS -i -X POST "http://localhost:8000/ask?question=Hello"
```

Output thực tế:

```http
HTTP/1.1 200 OK
date: Thu, 26 Nov 2026 07:41:59 GMT
server: uvicorn
content-length: 103
content-type: application/json

{"answer":"Tôi là AI agent được deploy lên cloud. Câu hỏi của bạn đã được nhận."}
```

Log phía server (cho thấy `print()` tự do và lộ secret):

```text
Starting agent on localhost:8000...
[DEBUG] Got question: Hello
[DEBUG] Using key: sk-hardcoded-fake-key-never-do-this
[DEBUG] Response: Tôi là AI agent được deploy lên cloud. Câu hỏi của bạn đã được nhận.
INFO:     127.0.0.1:44556 - "POST /ask?question=Hello HTTP/1.1" 200 OK
```

---

### Exercise 1.3: So sánh `develop/app.py` vs `production/app.py`

#### Kết quả test bản `production` (`01-localhost-vs-production/production/app.py`)

```http
# GET /health
HTTP/1.1 200 OK
{"status":"ok","uptime_seconds":0.6,"version":"1.0.0","environment":"development","timestamp":"2026-11-26T07:42:01.536631+00:00"}

# GET /ready
HTTP/1.1 200 OK
{"ready":true}

# POST /ask (JSON body)
HTTP/1.1 200 OK
{"question":"Hello","answer":"Đây là câu trả lời từ AI agent (mock). Trong production, đây sẽ là response từ OpenAI/Anthropic.","model":"gpt-4o-mini"}
```

#### Bảng so sánh

| Feature | Develop (`develop/app.py`) | Production (`production/app.py` + `config.py`) | Tại sao quan trọng? |
| :--- | :--- | :--- | :--- |
| **Config & Secrets** | Hardcode `OPENAI_API_KEY`, `DATABASE_URL`, `DEBUG=True`, `MAX_TOKENS=500` (L17–22) | Đọc từ biến môi trường qua `Settings` dataclass (`config.py` L14–50), có `.validate()` fail-fast khi `environment == "production"` thiếu `AGENT_API_KEY` | Tuân thủ 12-Factor App: tách biệt config khỏi code, đổi được giữa dev/staging/prod và không lộ secret lên Git |
| **Network binding & Port** | `host="localhost"`, `port=8000`, `reload=True` (L51–53) | `host=settings.host` (`0.0.0.0`), `port=settings.port` (đọc `PORT`), `reload=settings.debug` (`false` mặc định) (L194–198) | `0.0.0.0` cho phép nhận traffic từ ngoài container/Nginx; đọc `PORT` bắt buộc trên Railway/Render; tắt `reload` để ổn định hiệu năng |
| **Health & Readiness** | Không có `/health`, `/ready` (L42–43) | Có `GET /health` (liveness + uptime) và `GET /ready` (trả `503` nếu `is_ready == False`) (L135–162) | Platform dùng `/health` để phát hiện treo và restart container; Load Balancer dùng `/ready` để không đẩy traffic vào instance đang khởi động hoặc đang tắt |
| **Logging** | `print()` plain text, log cả `OPENAI_API_KEY` (L33–38) | `logging` format JSON (`{"time":...,"level":...,"msg":...}`) + log `json.dumps({"event":...})` không chứa secret (L28–32, L111–122) | Log aggregator (Loki, Datadog, ELK) parse và alert trực tiếp theo trường JSON; không rò rỉ thông tin nhạy cảm |
| **Shutdown** | Thoát đột ngột khi bị dừng | `lifespan` đặt `is_ready = False` khi shutdown và chờ xử lý nốt request + đăng ký `signal.signal(signal.SIGTERM, handle_sigterm)` (L39–68, L180–189) | Tránh rớt kết nối giữa chừng (502/504) và mất dữ liệu khi redeploy / scale down |
| **API Contract & CORS** | Nhận `question` qua query string, không có CORS middleware (L30–31) | Nhận JSON body, validate thiếu `question` → `422`, cấu hình `CORSMiddleware` (L77–82, L102–108) | Chuẩn REST JSON, kiểm soát nguồn gọi hợp lệ và trả lỗi rõ ràng cho client |

---

## Part 2: Docker Containerization (CP2)

### Exercise 2.1: Trả lời 4 câu hỏi về `02-docker/develop/Dockerfile`

1. **Base image là gì?**
   - `FROM python:3.11` (dòng 8) — bản Python đầy đủ dựa trên Debian (chứa nhiều công cụ hệ thống, dung lượng rất lớn ~1 GB).
2. **Working directory là gì?**
   - `WORKDIR /app` (dòng 11) — mọi lệnh `COPY`, `RUN`, `CMD` sau đó thực thi tương đối trong `/app` bên trong container.
3. **Tại sao `COPY requirements.txt` trước `COPY .` / `app.py`?**
   - Để tận dụng **Docker layer cache**. `requirements.txt` ít thay đổi hơn mã nguồn `app.py`; khi chỉ sửa code mà không đổi thư viện, Docker tái sử dụng lại layer `pip install` đã cache, giúp build nhanh hơn nhiều.
4. **`CMD` vs `ENTRYPOINT` khác nhau thế nào?**
   - `CMD` (ví dụ `CMD ["python", "app.py"]`) đặt lệnh/tham số mặc định và **dễ bị ghi đè** khi truyền tham số sau `docker run <image> <cmd>`. `ENTRYPOINT` định nghĩa executable cố định luôn chạy khi container khởi động (tham số truyền thêm vào `docker run` sẽ được nối làm argument cho `ENTRYPOINT` trừ khi dùng `--entrypoint`).

---

### Exercise 2.2: Build và chạy container `my-agent:develop`

Lệnh chạy từ thư mục gốc repo:

```bash
docker build -f 02-docker/develop/Dockerfile -t my-agent:develop .
docker run -d --rm --name test-p2-dev -p 8000:8000 my-agent:develop
curl -sS -i -X POST "http://localhost:8000/ask?question=What%20is%20Docker%3F"
```

Kết quả thực tế:

```http
HTTP/1.1 200 OK
date: Thu, 26 Nov 2026 07:45:10 GMT
server: uvicorn
content-length: 103
content-type: application/json

{"answer":"Container là cách đóng gói app để chạy ở mọi nơi. Build once, run anywhere!"}
```

---

### Exercise 2.3: Multi-stage build (`02-docker/production/Dockerfile`)

- **Stage 1 (`builder` — `FROM python:3.11-slim AS builder`):** Cài build tools (`gcc`, `libpq-dev`) để biên dịch các package Python nếu cần, rồi cài dependencies vào `/root/.local` bằng `pip install --no-cache-dir --user -r requirements.txt`.
- **Stage 2 (`runtime` — `FROM python:3.11-slim AS runtime`):** Tạo user không có quyền root (`appuser`), chỉ `COPY --from=builder /root/.local /home/appuser/.local`, copy `main.py` + `utils/mock_llm.py`, cấu hình `ENV PATH`, `HEALTHCHECK` và `CMD ["uvicorn", ...]`.
- **Tại sao image nhỏ hơn và an toàn hơn?** Toàn bộ `gcc`, header files (`libpq-dev`), cache của `apt` không có mặt trong stage `runtime`, đồng thời container chạy dưới quyền non-root `appuser`.

#### Kết quả đo thực tế (`docker images`)

| Image | Tag | Kích thước đo được |
| :--- | :--- | ---: |
| `my-agent` | `develop` | **1.67 GB** (1,670 MB) |
| `my-agent` | `advanced` | **240 MB** |
| **Mức giảm** | | **Giảm ~1,430 MB (~85.6%)** |

---

### Exercise 2.4: Docker Compose stack (`02-docker/production/docker-compose.yml`)

#### Sơ đồ kiến trúc

```text
                    HTTP :80 / HTTPS :443
┌────────┐         ┌──────────────────────┐
│ Client │ ──────► │   Nginx (alpine)     │
└────────┘         │  - Rate limit 10r/s  │
                   │  - Security headers  │
                   └──────────┬───────────┘
                              │ proxy_pass http://agent_backend (port 8000)
                              ▼
                   ┌──────────────────────┐
                   │   Agent (FastAPI)    │   (network: internal bridge)
                   │   (runtime target)   │
                   └──┬────────────────┬──┘
          REDIS_URL   │                │  QDRANT_URL
        (port 6379)   ▼                ▼  (port 6333)
             ┌──────────────┐    ┌──────────────┐
             │ Redis 7      │    │ Qdrant v1.9  │
             │ (redis_data) │    │ (qdrant_data)│
             └──────────────┘    └──────────────┘
```

- Các service chạy trong cùng bridge network `internal`: chỉ `nginx` mở port `80`/`443` ra host; `agent` không mở port trực tiếp, `depends_on` `redis` và `qdrant` với điều kiện `service_healthy`.

#### Kết quả `docker compose ps` và test qua Nginx

```text
NAME                       IMAGE                   SERVICE   STATUS                            PORTS
k5-day14-docker-agent-1    k5-day14-docker-agent   agent     Up 3 seconds (health: starting)   8000/tcp
k5-day14-docker-nginx-1    nginx:alpine            nginx     Up 2 seconds                      0.0.0.0:80->80/tcp, 0.0.0.0:443->443/tcp
k5-day14-docker-qdrant-1   qdrant/qdrant:v1.9.0    qdrant    Up 14 seconds (healthy)           6333-6334/tcp
k5-day14-docker-redis-1    redis:7-alpine          redis     Up 14 seconds (healthy)           6379/tcp
```

```http
# GET http://localhost/health
HTTP/1.1 200 OK
Server: nginx
X-Frame-Options: DENY
X-Content-Type-Options: nosniff
X-XSS-Protection: 1; mode=block

{"status":"ok","uptime_seconds":1.3,"version":"2.0.0","timestamp":"2026-11-26T07:57:44.409166"}

# POST http://localhost/ask
HTTP/1.1 200 OK
Server: nginx
X-Frame-Options: DENY
X-Content-Type-Options: nosniff
X-XSS-Protection: 1; mode=block

{"answer":"Tôi là AI agent được deploy lên cloud. Câu hỏi của bạn đã được nhận."}
```

---

## Part 3: Cloud Deployment (CP6)

### Exercise 3.1: Deploy Agent Part 6 lên Railway

- **Public URL:** `https://agent-production-f8d277fb.up.railway.app`
- **Kiến trúc triển khai:** Deploy trực tiếp thư mục `06-lab-complete/` lên Railway với 2 service:
  1. `agent`: build từ multi-stage `06-lab-complete/Dockerfile` theo `06-lab-complete/railway.toml` (`builder = "DOCKERFILE"`, `healthcheckPath = "/health"`).
  2. `Redis`: managed Redis trên Railway, nối sang `agent` qua reference variable `REDIS_URL=${{Redis.REDIS_URL}}` cùng `AGENT_API_KEY`, `ENVIRONMENT=production`, `PORT=8000`, `RATE_LIMIT_PER_MINUTE=10`, `DAILY_BUDGET_USD=1.0`, `MONTHLY_BUDGET_USD=10.0`.
- **Kết quả chạy 4 lệnh tự kiểm CP6 (đã che `AGENT_API_KEY`):**

```bash
curl -sS -o /dev/null -w '%{http_code}\n' "$BASE/health"
# 200  -> {"status":"ok","environment":"production","uptime_seconds":272.1}

curl -sS -o /dev/null -w '%{http_code}\n' "$BASE/ready"
# 200  -> {"status":"ready"}

curl -sS -o /dev/null -w '%{http_code}\n' -X POST "$BASE/ask" -H 'Content-Type: application/json' -d '{"question":"Hello"}'
# 401  -> {"detail":"Missing or invalid API key"}

curl -sS -o /dev/null -w '%{http_code}\n' -X POST "$BASE/ask" -H 'Content-Type: application/json' -H "X-API-Key: $AGENT_API_KEY" -d '{"question":"Hello"}'
# 200  -> {"question":"Hello","answer":"Agent đang hoạt động tốt! (mock response) Hỏi thêm câu hỏi đi nhé.","cost_usd":1.59e-05}
```

- **Bằng chứng & tài liệu:** Xem [DEPLOYMENT.md](DEPLOYMENT.md) và ảnh trong `screenshots/` (`dashboard.png`, `running.png`, `test.png`).

---

### Exercise 3.2: So sánh `railway.toml` vs `render.yaml`

| Tiêu chí | `railway.toml` | `render.yaml` |
| :--- | :--- | :--- |
| **Định dạng & phạm vi** | TOML ngắn gọn, cấu hình **cho 1 service** (`[build]`, `[deploy]`) | YAML Blueprint (IaC), khai báo **nhiều service/database cùng lúc** (`services:` gồm cả `web` và `redis`) |
| **Cách build & runtime** | `builder = "DOCKERFILE"` (hoặc `"NIXPACKS"` / `"RAILPACK"`), `dockerfilePath = "Dockerfile"` | `runtime: docker` (hoặc `python` với `buildCommand`/`startCommand`), chọn `region`, `plan: free` |
| **Health check & Restart** | `healthcheckPath = "/health"`, `healthcheckTimeout = 30`, `restartPolicyType = "ON_FAILURE"` | `healthCheckPath: /health`, hỗ trợ `autoDeploy: true` khi push GitHub |
| **Quản lý biến môi trường & secret** | Thường không khai báo env/secret trong `railway.toml` mà set qua Railway Dashboard hoặc `railway variable set` | Khai báo trực tiếp danh sách `envVars` trong file nhưng bảo vệ secret bằng `generateValue: true` (tự sinh random) hoặc `sync: false` (nhập tay trên dashboard) |

*Vì sao khác nhau?* Railway ưu tiên thao tác nhanh per-service (CLI/Dashboard kết nối service qua reference variable `${{Redis.REDIS_URL}}`), trong khi Render dùng Blueprint YAML hướng Infrastructure-as-Code để dựng đồng thời toàn bộ stack (web + Redis + env) từ một lần kết nối Git repo.

---

### Exercise 3.3: Phân tích CI/CD Pipeline GCP Cloud Run (`03-cloud-deployment/production-cloud-run/`)

- **`cloudbuild.yaml`** định nghĩa pipeline CI/CD tự động gồm 4 bước nối tiếp (`waitFor`):
  1. **`test`:** dùng image `python:3.11-slim` cài dependencies và chạy `pytest tests/ -v --tb=short` (fail thì dừng pipeline).
  2. **`build`:** build Docker image gắn 2 tag `gcr.io/$PROJECT_ID/ai-agent:$COMMIT_SHA` và `:latest`, tận dụng layer cache (`--cache-from`).
  3. **`push`:** đẩy toàn bộ tag lên Google Container Registry (`gcr.io/$PROJECT_ID/ai-agent`).
  4. **`deploy`:** chạy `gcloud run deploy ai-agent` lên region `asia-southeast1`, cấu hình public (`--allow-unauthenticated`), scale `min-instances=1` (tránh cold start) đến `max-instances=10`, `512Mi` RAM / `1` CPU, và gắn secret từ GCP Secret Manager (`--set-secrets`).
- **`service.yaml`** là bản khai báo Knative/Cloud Run dạng IaC: quy định `containerConcurrency: 80`, resource requests/limits, lấy secrets qua `secretKeyRef`, và cấu hình 2 probe riêng cho Cloud Run là `livenessProbe` (`/health`) và `startupProbe` (`/ready`).

---

## Part 4: API Security (CP3)

### Exercise 4.1: API Key Authentication (`04-api-gateway/develop/app.py`)

- **Kiểm tra ở đâu:** Hàm dependency `verify_api_key` dùng `APIKeyHeader(name="X-API-Key", auto_error=False)` (dòng 36–54) và gắn vào `/ask` qua `Depends(verify_api_key)` (dòng 70).
- **Khi thiếu / sai key:** Thiếu header → trả **401** (`Missing API key...`); sai key → trả **403** (`Invalid API key.`).
- **Cách rotate key an toàn:** Đọc từ biến môi trường (`AGENT_API_KEY`) thay vì hardcode; trong production hỗ trợ đồng thời danh sách key (key cũ + key mới) trong giai đoạn chuyển tiếp, cập nhật client sang key mới rồi mới gỡ key cũ khỏi env/secret manager.

Kết quả `curl -i` thực tế:

```http
# 1) Không có key -> 401
HTTP/1.1 401 Unauthorized
content-type: application/json

{"detail":"Missing API key. Include header: X-API-Key: <your-key>"}

# 2) Sai key -> 403
HTTP/1.1 403 Forbidden
content-type: application/json

{"detail":"Invalid API key."}

# 3) Đúng key (X-API-Key: secret-key-123) -> 200
HTTP/1.1 200 OK
content-type: application/json

{"question":"Hello","answer":"Tôi là AI agent được deploy lên cloud. Câu hỏi của bạn đã được nhận."}
```

---

### Exercise 4.2 & 4.3: JWT Authentication & Rate Limiting (`04-api-gateway/production/`)

- **JWT flow (`auth.py`):** Client gửi `username`/`password` tới `POST /auth/token` → server xác thực và ký JWT bằng `HS256` chứa `sub`, `role`, `iat`, `exp` (hết hạn sau 60 phút). Khi gọi `POST /ask` với `Authorization: Bearer <token>`, `verify_token` giải mã và kiểm tra chữ ký/hạn dùng mà không cần truy vấn DB mỗi request (stateless).
- **Rate Limiter (`rate_limiter.py`):**
  - **Algorithm:** **Sliding Window Counter** lưu timestamps trong `collections.deque` (xóa timestamps cũ hơn `now - 60s`, nếu `len(window) >= max_requests` thì trả `429`).
  - **Giới hạn:** Tài khoản role `"user"` (`student`) dùng `rate_limiter_user` = **10 requests/phút**; tài khoản role `"admin"` (`teacher`) dùng `rate_limiter_admin` = **100 requests/phút** (chọn theo `role` trong `app.py` L141).

Kết quả `curl -i` thực tế (token đã được che):

```http
# 1) Gọi /ask không có token -> 401
HTTP/1.1 401 Unauthorized
www-authenticate: Bearer
x-content-type-options: nosniff
x-frame-options: DENY

{"detail":"Authentication required. Include: Authorization: Bearer <token>"}

# 2) Lấy token qua POST /auth/token (student / demo123) -> <REDACTED_JWT_TOKEN>
#    Gọi request #1 có token -> 200
HTTP/1.1 200 OK
x-content-type-options: nosniff
x-frame-options: DENY

{"question":"Explain JWT","answer":"Đây là câu trả lời từ AI agent (mock). Trong production, đây sẽ là response từ OpenAI/Anthropic.","usage":{"requests_remaining":9,"budget_remaining_usd":2.1e-05}}

# 3) Vòng lặp gọi liên tục (#2..#12):
#    Request #2..#10 -> HTTP 200
#    Request #11 -> HTTP 429
HTTP/1.1 429 Too Many Requests
x-ratelimit-limit: 10
x-ratelimit-remaining: 0
x-ratelimit-reset: 1795679244
retry-after: 59
content-type: application/json
x-content-type-options: nosniff
x-frame-options: DENY

{"detail":{"error":"Rate limit exceeded","limit":10,"window_seconds":60,"retry_after_seconds":59}}
```

- **Vì sao cần cả Rate Limit lẫn Cost Guard?** Rate limit chỉ giới hạn **tốc độ gọi** (số request/phút để chống spam/DoS), nhưng một người dùng có thể gửi các prompt rất dài trong giới hạn tốc độ đó và tiêu tốn rất nhiều token/tiền. Cost guard kiểm soát **ngân sách (USD/token)** theo ngày/tháng và chặn bằng HTTP `402` khi vượt ngưỡng.

---

### Exercise 4.4: Cost Guard (`04-api-gateway/production/cost_guard.py` & thiết kế Redis)

- Trong bản mẫu `cost_guard.py`:
  - Theo dõi `input_tokens`, `output_tokens` và tính chi phí dựa trên đơn giá token (`PRICE_PER_1K_INPUT_TOKENS = 0.00015`, `PRICE_PER_1K_OUTPUT_TOKENS = 0.0006`).
  - Áp dụng 2 tầng: **per-user daily budget** (`$1.0`/ngày — vượt trả `402 Payment Required`), **global daily budget** (`$10.0`/ngày — vượt trả `503`), và ghi cảnh báo khi đạt `80%` (`warn_at_pct = 0.8`).
- **Cách triển khai chuẩn production (stateless với Redis):**
  - Không lưu dict trong RAM mà lưu chi phí vào Redis theo khóa `budget:{user_id}:{YYYY-MM}` (hoặc theo ngày `YYYY-MM-DD`).
  - Trước khi gọi LLM (`check_budget`): `GET` giá trị hiện tại từ Redis; nếu `current + estimated_cost > budget_limit` thì trả `False` / raise `HTTPException(402)`.
  - Sau khi gọi LLM (`record_cost`): dùng `INCRBYFLOAT` để cộng dồn chi phí nguyên tử (atomic) và đặt `EXPIRE` (ví dụ 32 ngày cho key theo tháng) để tự dọn key cũ và reset khi sang chu kỳ mới.

---

## Part 5: Scaling & Reliability (CP4)

### Exercise 5.1 & 5.2: Health Check, Readiness Check & Graceful Shutdown (`05-scaling-reliability/develop/app.py`)

- **Phân biệt `/health` (Liveness) vs `/ready` (Readiness):**
  - `GET /health` kiểm tra process còn sống hay không (uptime, tài nguyên cơ bản). Nếu fail, orchestrator sẽ **restart container**.
  - `GET /ready` kiểm tra ứng dụng đã sẵn sàng nhận traffic chưa (`_is_ready`, kết nối Redis/DB). Khi mới khởi động hoặc đang shutdown (`_is_ready = False`) hoặc mất kết nối dependency, trả **503** để Load Balancer ngừng gửi request mới tới instance đó (nhưng không restart nhầm).
- **Graceful Shutdown:** Khi nhận `SIGTERM`, `lifespan` đặt `_is_ready = False`, đợi các `_in_flight_requests` hoàn thành (tối đa `timeout_graceful_shutdown=30`) rồi mới thoát.

Kết quả test thực tế trên `05-scaling-reliability/develop/app.py`:

```http
# GET /health
HTTP/1.1 200 OK
{"status":"ok","uptime_seconds":0.6,"version":"1.0.0","environment":"development","timestamp":"2026-11-26T07:46:25.680065+00:00","checks":{"memory":{"status":"ok","used_percent":16.8}}}

# GET /ready
HTTP/1.1 200 OK
{"ready":true,"in_flight_requests":1}
```

Log khi gửi `kill -TERM $PID`:

```text
INFO:     127.0.0.1:48088 - "GET /health HTTP/1.1" 200 OK
INFO:     127.0.0.1:48100 - "GET /ready HTTP/1.1" 200 OK
INFO:     Shutting down
INFO:     Waiting for application shutdown.
2026-11-26 14:46:25,815 INFO 🔄 Graceful shutdown initiated...
2026-11-26 14:46:25,815 INFO ✅ Shutdown complete
INFO:     Application shutdown complete.
INFO:     Finished server process [1181]
2026-11-26 14:46:25,815 INFO Received signal 15 — uvicorn will handle graceful shutdown
```

---

### Exercise 5.3 – 5.5: Stateless Design & Load Balancing 3 Instances (`05-scaling-reliability/production/`)

- **Vì sao state trong RAM bị hỏng khi scale?** Khi Nginx chia tải round-robin qua 3 container `agent`, mỗi container có vùng nhớ RAM riêng. Nếu lưu `conversation_history` trong dict Python trên Instance 1, request tiếp theo rơi vào Instance 2 sẽ không thấy lịch sử hội thoại cũ.
- **Cách khắc phục:** Lưu toàn bộ session (`session:{session_id}`) vào **Redis** dùng chung (`setex` với TTL 3600s, `get` khi load lại), giúp mọi instance đều đọc/ghi cùng một trạng thái.

#### Kết quả chạy `docker compose -p k5-day14-scaling up -d --build --scale agent=3` và `python test_stateless.py`

```text
NAME                       IMAGE                    SERVICE   STATUS                    PORTS
k5-day14-scaling-agent-1   k5-day14-scaling-agent   agent     Up 11 seconds (healthy)   8000/tcp
k5-day14-scaling-agent-2   k5-day14-scaling-agent   agent     Up 11 seconds (healthy)   8000/tcp
k5-day14-scaling-agent-3   k5-day14-scaling-agent   agent     Up 11 seconds (healthy)   8000/tcp
k5-day14-scaling-nginx-1   nginx:alpine             nginx     Up 11 seconds             0.0.0.0:8080->80/tcp
k5-day14-scaling-redis-1   redis:7-alpine           redis     Up 23 seconds (healthy)   6379/tcp
```

```text
============================================================
Stateless Scaling Demo
============================================================

Session ID: 379ed835-64b5-4074-bf5f-2c4182c7644a

Request 1: [instance-a1137f]
  Q: What is Docker?
  A: Container là cách đóng gói app để chạy ở mọi nơi. Build once, run anywhere!...

Request 2: [instance-ae6ad4]
  Q: Why do we need containers?
  A: Tôi là AI agent được deploy lên cloud. Câu hỏi của bạn đã được nhận....

Request 3: [instance-a1137f]
  Q: What is Kubernetes?
  A: Đây là câu trả lời từ AI agent (mock). Trong production, đây sẽ là response từ O...

Request 4: [instance-acbad8]
  Q: How does load balancing work?
  A: Tôi là AI agent được deploy lên cloud. Câu hỏi của bạn đã được nhận....

Request 5: [instance-ae6ad4]
  Q: What is Redis used for?
  A: Tôi là AI agent được deploy lên cloud. Câu hỏi của bạn đã được nhận....

------------------------------------------------------------
Total requests: 5
Instances used: {'instance-ae6ad4', 'instance-acbad8', 'instance-a1137f'}
✅ All requests served despite different instances!

--- Conversation History ---
Total messages: 10
  [user]: What is Docker?...
  [assistant]: Container là cách đóng gói app để chạy ở mọi nơi. Build once...
  [user]: Why do we need containers?...
  [assistant]: Tôi là AI agent được deploy lên cloud. Câu hỏi của bạn đã đư...
  [user]: What is Kubernetes?...
  [assistant]: Đây là câu trả lời từ AI agent (mock). Trong production, đây...
  [user]: How does load balancing work?...
  [assistant]: Tôi là AI agent được deploy lên cloud. Câu hỏi của bạn đã đư...
  [user]: What is Redis used for?...
  [assistant]: Tôi là AI agent được deploy lên cloud. Câu hỏi của bạn đã đư...

✅ Session history preserved across all instances via Redis!
```

**Giải thích kết quả:** 5 request trong cùng một `session_id` được Nginx điều phối ngẫu nhiên/round-robin qua cả 3 container khác nhau (`instance-a1137f`, `instance-ae6ad4`, `instance-acbad8`), nhưng khi truy vấn `/chat/{session_id}/history` vẫn nhận đủ **10 messages** (5 lượt hỏi + 5 lượt trả lời) vì toàn bộ state được lưu tập trung trong Redis.

---

## Part 6: Final Project — `check_production_ready.py` (CP5)

Chạy `python check_production_ready.py` tại `06-lab-complete/` trong Ubuntu-24.04 WSL2 (chế độ đầy đủ có Docker):

```text
================================================================
  📋 Checklist Deliverable
     ✅ Dockerfile (multi-stage, < 500 MB)
     ✅ docker-compose.yml (agent + redis)
     ✅ .dockerignore
     ✅ Health check endpoint (GET /health)
     ✅ Readiness endpoint (GET /ready)
     ✅ API Key authentication
     ✅ Rate limiting
     ✅ Cost guard
     ✅ Config từ environment variables
     ✅ Structured logging
     ✅ Graceful shutdown
     ✅ Public URL ready (Railway / Render config)
----------------------------------------------------------------
  Result: 12/12 tiêu chí đạt · 43/43 checks passed
  🎉 PASS 12/12 — PRODUCTION READY! Deploy nào!
================================================================
```

---

## AI Log

1. **CP0 (Setup môi trường):**
   - *Hỏi gì:* Cách cài đặt môi trường thực hành Day 14 trên Windows để chạy được `SIGTERM` test và Docker Compose.
   - *Nhận gì:* Hướng dẫn cài `Ubuntu-24.04` WSL2 vào ổ `G:\WSL\Ubuntu-24.04`, tạo Python 3.12 venv `/root/day14-venv`, cài dependencies và bật WSL Integration trong Docker Desktop.
   - *Tự kiểm tra:* Kiểm tra `os.name == posix`, `docker run --rm hello-world` chạy thành công bên trong WSL2.
2. **CP1 – CP4 (Part 1, 2, 4, 5):**
   - *Hỏi gì:* Hỗ trợ chạy các script kiểm thử từng Part trong WSL2 và tổng hợp cấu trúc trả lời vào `MISSION_ANSWERS.md`.
   - *Nhận gì:* Các lệnh chạy `develop` / `production`, đo kích thước image (`1.67 GB` vs `240 MB`), vòng lặp test JWT rate limit (`401` / `200` / `429`), và test stateless 3 replicas với Redis (`test_stateless.py`).
   - *Tự sửa & tự kiểm tra:* Đối chiếu toàn bộ số liệu, header HTTP và log trong `MISSION_ANSWERS.md` với output thực tế vừa chạy; kiểm tra đã che JWT token và không tồn tại file `.env` / `.env.local` trong repo.
3. **CP5 (Part 6 — `06-lab-complete/`):**
   - *Hỏi gì:* Triển khai hoàn chỉnh các `TODO` trong `06-lab-complete/` (config env, Redis client, API key auth 401, sliding-window rate limiter 429, cost guard 402, JSON logging, lifespan graceful shutdown, multi-stage Dockerfile, docker-compose, `.dockerignore`, `railway.toml`, `render.yaml`).
   - *Nhận gì:* Mã nguồn các module trong `06-lab-complete/app/` và các file cấu hình Docker/cloud đúng hợp đồng chấm bài.
   - *Tự sửa & tự kiểm tra:* Chạy `python check_production_ready.py` bản đầy đủ trong WSL2 đạt `PASS 12/12` (`43/43 checks passed`, không sửa `check_production_ready.py` hay `utils/mock_llm.py`) và chạy thử `docker compose up -d --build`.
4. **CP6 (Part 3 — Cloud Deployment trên Railway):**
   - *Hỏi gì:* Hướng dẫn cài Railway CLI, tạo project + Redis, gắn `REDIS_URL=${{Redis.REDIS_URL}}` và `AGENT_API_KEY`, deploy `06-lab-complete/`, và phân tích so sánh `railway.toml` vs `render.yaml` + pipeline Cloud Run.
   - *Nhận gì:* Các lệnh CLI Railway (`init`, `add`, `variable set`, `domain`, `up`), bảng so sánh config và tóm tắt pipeline `cloudbuild.yaml`/`service.yaml`.
   - *Tự sửa & tự kiểm tra:* Tự đăng nhập Railway trên máy, kiểm tra public URL `https://agent-production-f8d277fb.up.railway.app` trả đúng `200` (`/health`), `200` (`/ready`), `401` (`/ask` thiếu key), `200` (`/ask` đúng key); kiểm tra `DEPLOYMENT.md` và `MISSION_ANSWERS.md` không chứa secret thật.
5. **CP7 (Part 7 Bước 1 — Benchmark & Eval local):**
   - *Hỏi gì:* Hướng dẫn thêm metric `agent_question_length_chars`, chạy `load_test.py` (4 mức concurrency + 3 mức `MOCK_SLOW_RATE`), sửa `KNOWLEDGE_BASE` để `run_eval.py` đạt 23/23 không regression, và thiết lập CI quality gate.
   - *Nhận gì:* Code Histogram metric trong `develop/app.py`, 2 entry `KNOWLEDGE_BASE` (`jwt`, `hpa`) trong `mock_llm.py`, workflow `.github/workflows/eval.yml`, và cấu trúc `BENCHMARK_REPORT.md`.
   - *Tự sửa & tự kiểm tra:* Chạy trực tiếp toàn bộ 7 file `load_v2_*.json` và 3 file `eval_*.json`, kiểm tra `eval_v2_fixed.json` đạt `23/23 (100.0%, 0 regressions)`, đối chiếu mọi số liệu trong `BENCHMARK_REPORT.md` khớp 100% với JSON trong `reports/`.
6. **CP8 (Part 7 Bước 2 — Observability Stack, Trace Debug, Chaos Alerts & Scaling Benchmark):**
   - *Hỏi gì:* Hướng dẫn chạy `promtool test rules`, build/chạy full stack Prometheus + Grafana + Jaeger + Nginx + Locust + multi-replica `agent`, chạy benchmark scaling 1 vs 3 instances, trích `trace_id` log + debug trên Jaeger, và chạy thí nghiệm fault injection kích alert Prometheus.
   - *Nhận gì:* Quy trình `--no-deps` khi scale với Locust, query PromQL và cấu trúc trích xuất `trace_id` JSON log, và cách phối hợp `MOCK_ERROR_RATE` / `MOCK_SLOW_RATE` / `docker pause` để kiểm thử SLO alerts.
   - *Tự sửa & tự kiểm tra:* Phát hiện lỗi `production/Dockerfile` thiếu `ENV PYTHONUSERBASE=/home/agent/.local` khi dùng `useradd -d /app` làm không tìm thấy `uvicorn`, tự sửa và kiểm chứng Nginx `/ask` trả `200 OK` kèm `X-Trace-ID` còn `/metrics` trả `404`; tự trích log tìm trace chậm `9e2408ffb480fc2385a58b1102eb2cbd` (`1699.0 ms`) và trace lỗi `da2597055fde7d054b8d4a7de0a473bf` (HTTP `503`), kiểm chứng 3 alert firing đồng thời trên `/alerts`, hoàn thành `BENCHMARK_REPORT.md` khớp CSV/log thực, và dọn sạch container Docker.
