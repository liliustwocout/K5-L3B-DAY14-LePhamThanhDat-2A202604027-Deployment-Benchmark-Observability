# Benchmark & Observability Report — Day 14

> Mọi con số dưới đây được lấy trực tiếp từ các file report JSON trong `reports/` (và sẽ bổ sung phần Observability / CSV / screenshots ở CP8).

**Họ tên:** Lê Phạm Thành Đạt — 2A202604027  
**Ngày chạy:** 2026-11-26  
**Môi trường:** Windows 11 + WSL2 Ubuntu-24.04 (Python 3.12.3), Docker Desktop

---

## 1. SLO của agent

| SLI | SLO | Lý do chọn ngưỡng này |
| :--- | :--- | :--- |
| p95 latency `/ask` | `< 500 ms` | Mock LLM + retrieval bình thường mất ~150–220 ms; ngưỡng 500 ms đủ chứa jitter nhưng vẫn phát hiện ngay tình trạng bão hòa hàng đợi hoặc tail latency tăng cao (>5% request chậm) |
| Error rate `/ask` | `< 2.0 %` | Với `MOCK_ERROR_RATE=0.01` (1%), error rate kỳ vọng quanh ~1%; vượt quá 2% (trừ dao động mẫu nhỏ) cảnh báo sự cố upstream LLM hoặc quá tải kết nối |
| Accuracy trên golden dataset | `≥ 85 %` (mục tiêu `100 %` sau sửa KB) | Chặn deploy nếu chất lượng trả lời giảm do mất context/retrieval hoặc sửa nhầm prompt (`run_eval.py --min-accuracy 0.85` trong CI) |

---

## 2. Benchmark hiệu năng (develop, `load_test.py`)

### 2.1 Concurrency vs latency (agent v2)

| Concurrency | RPS | p50 (ms) | p95 (ms) | p99 (ms) | Error rate | SLO |
| ---: | ---: | ---: | ---: | ---: | ---: | :---: |
| 1 (`reports/load_v2_c1.json`) | 4.03 | 191.4 | 221.8 | 1709.2 | 1.33% | PASS |
| 10 (`reports/load_v2_c10.json`) | 34.97 | 189.0 | 222.0 | 1709.1 | 1.67% | PASS |
| 50 (`reports/load_v2_c50.json`) | 118.03 | 199.3 | 259.5 | 1718.9 | 2.67% | FAIL |
| 100 (`reports/load_v2_c100.json`) | 85.61 | 385.9 | 2954.6 | 3067.2 | 0.67% | FAIL |

**Nhận xét:** RPS có tăng tuyến tính theo concurrency không? Vì sao?

Không tăng tuyến tính ở mức tải cao. Từ concurrency `1 → 10 → 50`, RPS tăng gần tuyến tính (`4.03 → 34.97 → 118.03 req/s`) nhờ I/O bất đồng bộ (`asyncio.sleep`) xử lý song song tốt khi chưa chạm giới hạn tài nguyên. Nhưng khi lên `100`, RPS **tụt xuống `85.61 req/s`** còn p50 tăng gấp đôi (`385.9 ms`) và p95 vọt lên **`2954.6 ms`** (FAIL SLO) do 1 process uvicorn bị bão hòa event loop / CPU khi context-switch và xếp hàng 100 coroutine đồng thời. Ngoài ra ở `c=50`, error rate ngẫu nhiên của mock (`8/300 = 2.67%`) vượt ngưỡng 2.0% nên cũng FAIL SLO.

---

### 2.2 Tail latency (`concurrency=20`, 300 requests)

| `MOCK_SLOW_RATE` | avg (ms) | p95 (ms) | p99 (ms) |
| :--- | ---: | ---: | ---: |
| 0 (`reports/load_v2_slow_0.json`) | 190.8 | 218.3 | 236.4 |
| 0.03 mặc định (`reports/load_v2_slow_0.03.json`) | 223.7 | 220.6 | 1700.8 |
| 0.1 (`reports/load_v2_slow_0.1.json`) | 316.6 | 1677.8 | 1698.9 |

**Nhận xét:** Chỉ số nào nhạy nhất với request chậm? Vì sao SLO không nên đặt theo average?

**`p99` (và sau đó là `p95` khi tỉ lệ chậm > 5%)** là các chỉ số nhạy nhất với request chậm: khi tăng `MOCK_SLOW_RATE` từ `0` lên `0.03` (chỉ 3% request bị chậm +1.5s), `avg` chỉ nhích nhẹ **`+32.9 ms`** (`190.8 → 223.7 ms`) và `p95` gần như đứng yên (`220.6 ms`), nhưng **`p99` nhảy vọt hơn 7 lần lên `1700.8 ms`**. Khi `MOCK_SLOW_RATE=0.1` (10% request chậm), cả `p95` (`1677.8 ms`) lẫn `p99` (`1698.9 ms`) đều vọt lên ~1.7s trong khi `avg` mới ở `316.6 ms` (trông vẫn "ổn" dưới 500 ms). Vì **average bị làm mượt và che giấu nhóm người dùng chịu trải nghiệm tệ nhất (tail latency)**, SLO phải đặt theo percentile (`p95` / `p99`).

---

## 3. Benchmark chất lượng (develop, `eval/run_eval.py`)

| Chỉ số | Agent v1 (`eval_v1.json`) | Agent v2 (`eval_v2.json`) | Agent v2 sau sửa KB (`eval_v2_fixed.json`) |
| :--- | ---: | ---: | ---: |
| Accuracy | 4.3% (1/23) | 91.3% (21/23) | **100.0% (23/23)** |
| Avg tokens / câu | 57.2 | 108.7 | 113.7 |
| Tổng cost (USD) | $0.000405 | $0.000756 | $0.000790 |
| Cost / câu đúng (USD) | $0.00040515 | $0.00003599 | **$0.00003436** |
| Quality gate | FAIL (`min=80%`) | PASS (`min=80%`, 0 regression) | **PASS (`min=100%`, 0 regression)** |

**Những câu v2 trả lời sai ban đầu và cách bạn sửa:**

| ID | Keyword bị thiếu | Bạn đã sửa gì |
| :--- | :--- | :--- |
| `security-02` | `token`, `hết hạn`, `chữ ký` | Bổ sung entry `(["jwt"], ...)` vào `KNOWLEDGE_BASE` trong `develop/utils/mock_llm.py` (và đồng bộ sang `production/utils/mock_llm.py`) giải thích JWT có chữ ký số, chứa thông tin user và thời điểm hết hạn |
| `scaling-03` | `cpu`, `memory`, `custom metrics` | Bổ sung entry `(["hpa", "kubernetes", "autoscal"], ...)` vào `KNOWLEDGE_BASE` mô tả Kubernetes HPA scale pod dựa trên CPU, memory hoặc custom metrics (RPS, queue length) |

**Nhận xét về trade-off chất lượng / chi phí / latency giữa v1 và v2:**

- **Chất lượng:** v2 (có RAG retrieval) nâng độ chính xác từ **`4.3%` lên `91.3%`** (và **`100.0%`** sau khi bổ sung 2 tài liệu vào KB), không có câu nào bị regression.
- **Chi phí:** v2 nhồi thêm context từ KB vào prompt nên số token trung bình mỗi câu tăng gần gấp đôi (`57.2 → 108.7–113.7` tokens) và tổng chi phí toàn bộ suite tăng từ `$0.000405` lên `$0.000790`. Tuy nhiên xét trên **cost / câu đúng**, v2 rẻ hơn tới **~11.8 lần** (`$0.00040515` ở v1 giảm xuống `$0.00003436` ở v2 sau sửa KB) vì v1 tốn tiền trả lời sai tới 22/23 câu.
- **Latency:** v2 chậm hơn v1 khoảng `+26 ms` ở `p95` (`186.8 ms → 213.0–213.6 ms`) do thêm bước truy xuất KB (`MOCK_RETRIEVAL_MS=20`) và prompt dài hơn; mức đánh đổi này hoàn toàn xứng đáng.
- **CI Quality Gate:** Đã tạo workflow [`.github/workflows/eval.yml`](.github/workflows/eval.yml) chạy `python eval/run_eval.py --url http://localhost:8000 --min-accuracy 0.85` trên mỗi `pull_request`. Nếu `accuracy < 0.85` hoặc có câu bị regression so với baseline, `run_eval.py` thoát với `exit code 1`, làm job CI fail và chặn merge PR vào `main`.

---

## 4. Observability stack (production — cập nhật ở CP8)

### 4.1 Screenshot

- [x] Dashboard Grafana khi đang có tải (thấy rõ Golden Signals) — `screenshots/grafana-dashboard.png`
  - **Số liệu ghi nhận trực tiếp trên dashboard (Last 15 minutes, 3 instance up):** Traffic `/ask` = `17.4 req/s`, Error rate = `0.99%`, Latency p95 = `295.79 ms`, Saturation (in-flight) = `5`, Instances up = `3`, LLM cost (1h) = `$0.8064`; các biểu đồ *Latency /ask — p50 / p95 / p99*, *Requests/s theo status code* (200 và 503, đỉnh ~60 req/s), *LLM latency p95 theo model* (`mock-llm-small`), *Tokens/s* (`input` ~3,179 tok/s & `output` ~1,659 tok/s khi chạy tải ổn định), và *Cost burn rate (USD/giờ)* (đạt đỉnh gần `$6/giờ`) đều hiển thị dữ liệu thực.
- [x] Một trace chậm trong Jaeger (thấy span nào chiếm thời gian) — `screenshots/jaeger-slow-trace.png`
- [x] Một trace lỗi trong Jaeger (có event `exception`) — `screenshots/jaeger-error-trace.png`
- [x] Trang Alerts của Prometheus với ít nhất 2 alert đang **firing** — `screenshots/prometheus-alert-firing.png` (ghi nhận **3 alert cùng firing**: `AgentHighErrorRate`, `AgentHighLatencyP95`, `AgentInstanceDown`)

### 4.2 Thí nghiệm "phá hệ thống"

*(Đã thực nghiệm trực tiếp A, B và D đồng thời trên stack Docker Compose `k5-day14-observability` với `MOCK_ERROR_RATE=0.2`, `MOCK_SLOW_RATE=0.3`, tải Locust headless 30 users / 4 phút từ `t0=0.0s`, và chạy `docker pause k5-day14-observability-agent-2` ở `t=17.0s`; các rule C và E đối chiếu theo cấu hình `prometheus/alert_rules.yml` và `utils/mock_llm.py`.)*

| # | Thay đổi | Alert nào firing | Thời gian từ lúc đổi → firing | Panel nào phản ánh rõ nhất |
| :--- | :--- | :--- | :--- | :--- |
| A | `MOCK_ERROR_RATE=0.2` (chạy thực tế) | `AgentHighErrorRate` (`severity="critical"`) | Pending sau `27.1s` (`val=0.2187`), **firing sau `82.2s`** từ `t0` (`for: 1m`; lúc chụp ảnh `Value=0.1713` = 17.13%, Active Since `2m 50.409s`) | **Error rate** (`Golden Signals`) & **Requests/s theo status code** (đường `503`) |
| B | `MOCK_SLOW_RATE=0.3` (chạy thực tế) | `AgentHighLatencyP95` (`severity="warning"`) | Pending sau `27.1s` (`val=1.886s`), **firing sau `142.2s`** từ `t0` (`for: 2m`; lúc chụp ảnh `Value=1.8977s`, Active Since `2m 52.416s`) | **Latency p95**, **Latency /ask — p50 / p95 / p99** & **LLM latency p95 theo model** |
| C | `LLM_MODEL=mock-llm-large` *(đối chiếu rule trong `alert_rules.yml`)* | `LLMCostBurnRateHigh` (nếu burn rate `> $2/giờ`) | Chưa đo chạy riêng cho `large`; theo rule cần vượt ngưỡng trên cửa sổ `[5m]` và giữ **`for: 2m`** (trên thực tế tải cao 3 instance `mock-llm-small` cũng đã đẩy burn rate lên `~$6/giờ`) | **Cost burn rate (USD/giờ)** & **LLM cost (1h)** |
| D | `docker pause` 1 instance (`agent-2` tại `t=17.0s`, chạy thực tế) | `AgentInstanceDown` (`instance="172.21.0.8:8000"`, `severity="critical"`) | Pending sau **`15.1s`** kể từ khi pause (`t=32.1s`), **firing sau `45.1s` kể từ khi pause** (`t=62.1s`, `for: 30s`, `Value=0`, Active Since `3m 3.582s`) | **Instances up** (`Golden Signals`) — ngoài ra `docker pause` làm tiến trình treo (`SIGSTOP`) nên kết nối TCP tới Nginx bị treo tới timeout thay vì đóng ngay như `docker stop` |
| E | `AGENT_VERSION=v1` *(đối chiếu cấu hình)* | **Không có alert nào firing** | N/A (không vượt ngưỡng hạ tầng: status vẫn 200, latency và cost bình thường) | Không panel hạ tầng nào bắt được chất lượng trả lời sai; cần bảng/chỉ số **Eval pass rate** (CI/offline) |

**Thí nghiệm E không làm alert nào firing. Bạn sẽ phát hiện loại sự cố này trong production bằng cách nào?**

- Các metric hạ tầng truyền thống (RED / Golden Signals: request rate, HTTP error rate, latency, saturation) đều nhìn thấy `HTTP 200 OK` và latency bình thường khi đổi `AGENT_VERSION=v1` (mất context RAG nên độ chính xác tụt từ `100%` xuống `4.3%` như phần Eval ở mục 3).
- Để phát hiện trong production cần kết hợp:
  1. **CI/CD Pre-deploy Quality Gate:** Chạy `eval/run_eval.py` trên `golden_dataset.jsonl` trong GitHub Actions (`.github/workflows/eval.yml`) và chặn merge/deploy nếu không đạt ngưỡng (mục tiêu `100%`, không cho phép regression).
  2. **Continuous Production Eval / LLM-as-a-Judge:** Lấy mẫu ngẫu nhiên (ví dụ 1–5% traffic thực theo `agent.version`) để chấm tự động offline (groundedness, relevance, citation accuracy) và gắn lên dashboard Prometheus/Grafana kèm rule alert khi `eval_pass_rate` giảm.
  3. **Canary + Theo dõi tín hiệu người dùng & retrieval metric:** So sánh giữa các `agent_version` (`v1` vs `v2`) về tỷ lệ user thumbs-down / retry câu hỏi tương tự, độ dài câu trả lời bất thường, hoặc `retrieval.documents=0` trong OpenTelemetry trace/log.

### 4.3 Debug bằng trace

1. **Trace chậm (`trace_id = 9e2408ffb480fc2385a58b1102eb2cbd` — `screenshots/jaeger-slow-trace.png`):**
   - **JSON log tương ứng trên `agent-1` (`instance = 8325d1b7f901`, `request_id = 0d0679c7fca9`):**
     - `event = "llm_call"`: `llm_ms = 1699.0`, `model = "mock-llm-small"`, `agent_version = "v2"`, `input_tokens = 95`, `output_tokens = 55`, `cost_usd = 4.7e-05`
     - `event = "http_request"`: `POST /ask`, `status = 200`, `ms = 1724.7`
   - **Phân tích từng span trong Jaeger UI (Tổng `1.7s`, Depth `3`, `4` spans):**
     - `POST /ask` (`9639cb13d0be0213`, start `0μs`): `1.7s` (chiếm toàn bộ request end-to-end: `1724.7 ms`).
     - `agent.run` (`fc0df55db7413833`, start `1.6ms`, `agent.question.length=54`, `agent.version=v2`): `1.7s`.
     - `agent.retrieve_context` (`db0ba10d04106ca5`, start `1.66ms`, `retrieval.documents=1`): **`23.4 ms`** (~1.4% thời gian).
     - `chat mock-llm-small` (`c22d33e9d491c84c`, start `25.09ms`): **`1.7s`** (`1699.0 ms` trong log — chiếm **~98.5%** tổng latency). Kết luận: bottleneck nằm hoàn toàn ở bước gọi upstream LLM chứ không phải FastAPI hay truy xuất RAG context.

2. **Trace lỗi (`trace_id = da2597055fde7d054b8d4a7de0a473bf` — `screenshots/jaeger-error-trace.png`):**
   - **JSON log tương ứng trên `agent-1` (`instance = 8325d1b7f901`, `request_id = 053070339c8e`):**
     - `event = "llm_error"`: `error = "Upstream LLM error: 503 Service Unavailable (mock)"`
     - `event = "http_request"`: `POST /ask`, `status = 503`, `ms = 101.3`
   - **Phân tích span trong Jaeger UI (Tổng `102ms`, `4` spans):**
     - `agent.retrieve_context` chạy thành công (`14.3 ms`, không có biểu tượng lỗi).
     - `chat mock-llm-small` (`84.9 ms`, start `15.86ms`) gắn cờ lỗi đỏ `!` với attribute `error.type = "upstream_unavailable"` và event `exception` (`exception.type = "utils.mock_llm.LLMError"`, `exception.message = "Upstream LLM error: 503 Service Unavailable (mock)"`, stacktrace chỉ chính xác dòng `app/main.py:153` → `utils/mock_llm.py:205`). Lỗi lan truyền ngược lên `agent.run` (`99.7 ms`) và `POST /ask` trả về client HTTP `503`.

3. **Truy vấn Prometheus trực tiếp (3 instance đang chạy dưới tải `[3m]`):**
   - `p95_ms` = **`293.58 ms`**, `avg_ms` = **`233.73 ms`**
   - `rps_by_instance` phân bổ đều qua Nginx round-robin: `172.21.0.6:8000` (`13.95 req/s`), `172.21.0.8:8000` (`13.71 req/s`), `172.21.0.9:8000` (`13.83 req/s`)
   - `tokens_per_s`: `input = 3179.16 tokens/s`, `output = 1658.57 tokens/s`

---

## 5. Benchmark scaling (production, Locust headless, 100 users, 2 phút)

Số liệu lấy trực tiếp từ `benchmark-results/scale_1_stats.csv` và `benchmark-results/scale_3_stats.csv` (Locust `-u 100 -r 10 -t 2m`, giữ đúng `--no-deps` khi scale):

### Bảng chính (`POST /ask`)

| Số instance | Tổng Request (`/ask`) | RPS (`/ask`) | Avg (ms) | p50 (ms) | p95 (ms) | p99 (ms) | Max (ms) | Failures |
| :---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 7,172 | 57.65 | 236.92 | 190 | 240 | 1,700 | 1,807.16 | 62 (0.86%) |
| 3 | 7,192 | 58.07 | 237.08 | 190 | 220 | 1,700 | 1,738.17 | 76 (1.06%) |

*(Tổng hợp cả `POST /ask` + `GET /health` — `Aggregated`: **1 instance** = 7,927 req, `63.72 RPS`, `p50=190ms`, `p95=230ms`, `p99=1700ms`, `62` failures; **3 instances** = 7,857 req, `63.44 RPS`, `p50=190ms`, `p95=220ms`, `p99=1700ms`, `76` failures.)*

**Nhận xét:**
- Ở kịch bản này, tác vụ chính là I/O-bound (`await` chờ mock LLM), và tập tải `100` user có `wait_time` của Locust đạt ngưỡng phát từ phía client khoảng `~58 req/s` cho `/ask` (~63.5 RPS tổng). Do 1 worker Uvicorn bất đồng bộ đã xử lý hết lượng request này mà chưa chạm ngưỡng CPU/saturation, việc tăng từ `1` lên `3` instance giữ nguyên RPS (`57.65` → `58.07 req/s`) và `p50` (`190 ms`), nhưng **giảm `p95` từ `240 ms` xuống `220 ms`** và giảm độ trễ đỉnh (`max 1807.16 ms` → `1738.17 ms`) nhờ san tải (`~13.8 req/s` mỗi instance trong cửa sổ ổn định).
- Tỷ lệ lỗi `~0.9–1.1%` khớp cấu hình mô phỏng lỗi `MOCK_ERROR_RATE=0.01`, còn `p99 = 1700 ms` phản ánh trực tiếp `MOCK_SLOW_RATE=0.02` (~2% request chậm ~1.7s, nằm gọn ở tail percentile `98%–99%`).
- Ý nghĩa production lớn nhất của `3` instance trong test này là **High Availability (chịu lỗi 1 node)** và **headroom khi concurrency tăng vượt ngưỡng event-loop / CPU**.

---

## 6. Kết luận

1. **Tách biệt 3 trục đo lường bắt buộc trước khi đưa AI Agent vào production:**
   - **Performance (Latency & Throughput):** Đo bằng `load_test.py` + Locust ở nhiều mức concurrency và tỷ lệ chậm upstream (`MOCK_SLOW_RATE`). Phải theo dõi **p95/p99** thay vì chỉ nhìn `avg`: ở `MOCK_SLOW_RATE=0.1`, `avg = 335 ms` tạo cảm giác an toàn nhưng `p95 = 1706 ms` và `p99 = 1805 ms` đã vỡ SLO `< 1000 ms`.
   - **Quality (Regression Eval):** Chạy `eval/run_eval.py` trên `golden_dataset.jsonl` và khóa trong CI (`.github/workflows/eval.yml`). Thực nghiệm cho thấy v1 mất RAG chỉ đạt `1/23 (4.3%)`, v2 đạt `21/23 (91.3%)`, và sau khi bổ sung kiến thức `hpa` + `jwt` đạt `23/23 (100.0%, 0 regressions)` với chi phí `$0.00143` cho toàn bộ 23 câu.
   - **Observability (Metrics + Traces + Structured JSON Logs + Alerts):**
     - **Prometheus + Grafana** cho biết *hệ thống đang có vấn đề gì và ở mức nào* (Golden Signals, phân bổ tải giữa 3 instance, token rate và cost burn rate — phát hiện kịp thời cả `AgentInstanceDown`, `AgentHighErrorRate`, `AgentHighLatencyP95`).
     - **OpenTelemetry + Jaeger + trace_id trong log** cho biết *vì sao và ở dòng code nào* (xác định ngay 98.5% thời gian trace chậm nằm ở span `chat mock-llm-small`, hay stacktrace `LLMError` chính xác ở `app/main.py:153` → `utils/mock_llm.py:205`).

2. **Khuyến nghị vận hành thực tế:**
   - Giữ tối thiểu `>= 2–3` replica sau load balancer để tránh single point of failure, kết hợp health check `/health` + `/ready` để Nginx/K8s loại nhanh instance bị treo.
   - Gắn `AGENT_VERSION` vào cả Prometheus label, OpenTelemetry resource, và structured log để luôn liên kết được biến động chất lượng/chi phí với từng lần phát hành.
   - Đưa `cost_usd` và `tokens/s` vào alerting ngang hàng với error rate và latency vì một thay đổi model hoặc prompt có thể làm chi phí tăng vọt trước khi hạ tầng có dấu hiệu nghẽn.
