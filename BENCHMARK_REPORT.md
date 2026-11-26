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

- [ ] Dashboard Grafana khi đang có tải (thấy rõ Golden Signals) — `screenshots/grafana-dashboard.png`
- [ ] Một trace chậm trong Jaeger (thấy span nào chiếm thời gian) — `screenshots/jaeger-slow-trace.png`
- [ ] Một trace lỗi trong Jaeger (có event `exception`) — `screenshots/jaeger-error-trace.png`
- [ ] Trang Alerts của Prometheus với ít nhất 2 alert đang **firing** — `screenshots/prometheus-alert-firing.png`

### 4.2 Thí nghiệm "phá hệ thống"

| # | Thay đổi | Alert nào firing | Thời gian từ lúc đổi → firing | Panel nào phản ánh rõ nhất |
| :--- | :--- | :--- | :--- | :--- |
| A | `MOCK_ERROR_RATE=0.2` | | | |
| B | `MOCK_SLOW_RATE=0.3` | | | |
| C | `LLM_MODEL=mock-llm-large` | | | |
| D | `docker pause` 1 instance | | | |
| E | `AGENT_VERSION=v1` | | | |

**Thí nghiệm E không làm alert nào firing. Bạn sẽ phát hiện loại sự cố này trong production bằng cách nào?**

*(Cập nhật ở CP8)*

### 4.3 Debug bằng trace

*(Cập nhật ở CP8)*

---

## 5. Benchmark scaling (production, Locust headless, 100 users, 2 phút — cập nhật ở CP8)

| Số instance | RPS | p50 (ms) | p95 (ms) | p99 (ms) | Failures |
| :---: | ---: | ---: | ---: | ---: | ---: |
| 1 | | | | | |
| 3 | | | | | |

---

## 6. Kết luận

*(Cập nhật ở CP8)*
