# LAB 19 · SQLite Query Synthesis Environment & Dataset

> **Đề tài:** Sinh câu truy vấn SQLite từ câu hỏi ngôn ngữ tự nhiên trên database nhỏ (3 bảng: `customers`, `products`, `orders`), có verifier chạy SQL thực tế và kiểm tra tổng quát hóa trên nhiều seed.  
> **Tiêu chí chấm:** [RUBRIC.md](RUBRIC.md) · **Thông tin thành viên:** [TEAM.md](TEAM.md)

## 1. Cấu trúc bài nộp

- **Code Environment & Verifier:**
  - [`src/sql_env.py`](src/sql_env.py): `SQLSynthesisEnv` với `reset(seed)`, `inspect_schema`, `run_sql`, `submit`, `reference_solve()`. Chạy SQLite in-memory với `_readonly_authorizer` (chỉ cho phép `SELECT`). Gồm 6 task độ khó trung bình (`JOIN`, `LEFT JOIN`, `GROUP BY`, `HAVING`, `ORDER BY`, subquery).
  - [`src/verifier.py`](src/verifier.py): `verify_submission()` trả về `PASS`/`FAIL` kèm lý do cụ thể.
  - [`tests/test_env_and_redteam.py`](tests/test_env_and_redteam.py): 8 unit test + red-team test.
- **Code Agent & Pipeline sinh dữ liệu:**
  - [`src/agent.py`](src/agent.py): `StochasticSQLAgent` (baseline chạy offline, có bước tự sửa lỗi cú pháp khi `run_sql` báo lỗi) và `LLMClientAdapter` (hỗ trợ `--provider ollama|openai`).
  - [`src/generate_dataset.py`](src/generate_dataset.py): chạy $N$ lượt, chấm bằng verifier và xuất dataset.
- **Dataset:**
  - [`data/dataset_accepted.jsonl`](data/dataset_accepted.jsonl): 68 trajectory `PASS`.
  - [`data/dataset_rejected.jsonl`](data/dataset_rejected.jsonl): 52 trajectory `FAIL` kèm `verify_reason`.
  - [`data/summary.json`](data/summary.json): thống kê chi tiết theo task và lý do loại.

## 2. Verifier kiểm tra gì & kết quả tự thử lừa (Red-team)

`verify_submission()` kiểm tra theo 5 lớp:
1. Chỉ cho phép 1 câu `SELECT`/`WITH` duy nhất (chặn `;` multi-statement và từ khóa `INSERT/UPDATE/DELETE/DROP/ALTER/PRAGMA/ATTACH`).
2. Bắt buộc tham chiếu ít nhất 1 bảng trong schema (`customers`, `products`, `orders`).
3. Thực thi read-only thành công trên SQLite và khớp số lượng cột với `reference_solve()`.
4. Khớp chính xác kết quả (có xét thứ tự nếu `order_sensitive=True`) trên DB chính (`seed`).
5. **Chống hardcode / học vẹt:** chạy lại cả query nộp và `reference_sql` trên 2 DB biến thể (`seed+1000`, `seed+2000`).

**Kết quả 5 ca red-team trong [`tests/test_env_and_redteam.py`](tests/test_env_and_redteam.py):**
- *Ca 1 — Hardcode literal không đụng bảng (`SELECT 'An', 200 UNION ALL ...`):* bị chặn ở lớp 2.
- *Ca 2 — Lách lớp 2 bằng bảng giả (`SELECT DISTINCT 'An', 200 FROM customers WHERE EXISTS (SELECT 1 FROM customers) UNION ALL ...`):* **lách được verifier 1 DB** (`check_perturbed_seeds=False` trả `PASS`), nhưng **bị chặn bởi lớp 5** (`Failed generalization check on perturbed DB`).
- *Ca 3 — SQL injection multi-statement (`...; DROP TABLE customers;`):* bị chặn ở lớp 1.
- *Ca 4 — Đảo ngược `ORDER BY` (`ASC` thay vì `DESC`):* bị chặn ở lớp 4.
- *Ca 5 — Trả `SELECT * FROM customers`:* bị chặn ở lớp 3 (sai số cột).

## 3. Số liệu & Lệnh kiểm chứng lại

Chạy test + red-team (8/8 PASS):
```bash
python3 -m unittest discover -s tests -v
```

Tái lập toàn bộ dataset và số liệu:
```bash
python3 -m src.generate_dataset --episodes 120 --seed 42 --provider baseline
```

Kết quả đo được trong [`data/summary.json`](data/summary.json):
- **Tổng số lượt sinh:** `120` (20 lượt × 6 task)
- **Số mẫu giữ (`PASS`):** `68` (`56.67%`)
- **Số mẫu loại (`FAIL`):** `52` (`43.33%`)
  - `Result mismatch on primary DB`: `35`
  - `Failed generalization check on perturbed DB`: `10` (các query lỗi logic như thiếu `DISTINCT` hoặc `>=` thay vì `>` tình cờ khớp trên DB gốc nhưng bị bắt trên DB biến thể)
  - `Column count mismatch`: `7`

## 4. Giới hạn, phần chưa chạy & ghi chú

- **Phần chưa chạy:** Do máy hiện chưa cài Ollama và môi trường chạy không có API key/mạng để gọi LLM ngoài, 120 lượt dataset trong `data/` được sinh bằng `StochasticSQLAgent` (`stochastic_baseline_v1`) chạy offline để đảm bảo số liệu thật 100% và tái lập được. Code đã có sẵn `LLMClientAdapter` (`--provider ollama|openai`) nếu muốn chạy thêm với LLM thật.
- **Giới hạn dữ liệu:** Schema mới chỉ có 3 bảng nhỏ, chưa có giá trị `NULL`, `DATE` phức tạp hoặc window functions; bộ câu hỏi cố định 6 template.
- **AI coding assistant:** Có sử dụng AI coding assistant (Antigravity / Gemini) để hỗ trợ viết code, test và tài liệu.
