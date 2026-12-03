# Team

LAB 19 · Dataset từ environment của bạn. Nhóm 1–3 người · 105 phút trong buổi · nộp 12:45–13:00.

Hai phần: **environment** (task + verifier) và **dataset** (sinh → chấm → lọc). Nộp ba thứ: code, dataset, README một trang. Cách chấm: [RUBRIC.md](RUBRIC.md).

## Thông tin nhóm

- Tên nhóm (`TenNhom`, không dấu, không khoảng trắng): `VuDinhHuy`
- Lớp: `L3B`
- Nơi nộp (repo, notebook hoặc thư mục; hình thức tự do, miễn người khác mở ra và hiểu được): `K5-L3B-Track3-DAY19-VuDinhHuy-2A202603985-SyntheticDatasetLab`
- Task nhóm chọn: **SQLite Query Synthesis** — sinh câu truy vấn SQL trên database SQLite 3 bảng (`customers`, `products`, `orders`) gồm 6 dạng bài tập trung bình (`JOIN`, `LEFT JOIN`, `GROUP BY`, `HAVING`, `ORDER BY`, subquery).

## Thành viên

| STT | Họ và tên | MSSV | Vai |
| --: | --------- | ---- | --- |
|   1 | Vu Dinh Huy | 2A202603985 | Environment, Verifier, Red-team, Dataset & README |
|   2 |           |      |     |
|   3 |           |      |     |

## Cá nhân

## VuDinhHuy-2A202603985

### Phần việc phụ trách

- Phần 1 (Environment & Verifier): [`src/sql_env.py`](src/sql_env.py), [`src/verifier.py`](src/verifier.py), [`tests/test_env_and_redteam.py`](tests/test_env_and_redteam.py).
- Phần 2 (Agent, sinh & lọc dataset, báo cáo): [`src/agent.py`](src/agent.py), [`src/generate_dataset.py`](src/generate_dataset.py), [`data/`](data/), [`README.md`](README.md).

### Đóng góp cụ thể

- **Environment:** Dựng `SQLSynthesisEnv` với `reset(seed)`, `inspect_schema`, `run_sql`, `submit`, `reference_solve()` chạy trong SQLite in-memory chế độ read-only (`_readonly_authorizer`).
- **Verifier & Red-team:** Dựng `verify_submission()` kiểm tra single-statement `SELECT`, chặn từ khóa phá hoại, kiểm tra tham chiếu bảng thật, khớp số cột/dữ liệu/thứ tự, và chạy kiểm tra tổng quát hóa trên 2 DB biến thể (`seed+1000`, `seed+2000`). Đã thử 5 ca tấn công red-team (hardcode literal, hardcode kèm `WHERE EXISTS` để lách kiểm tra bảng, SQL injection multi-statement, sai `ORDER BY`, `SELECT *`). Phát hiện verifier 1 DB bị lách bởi ca #2 và đã vá bằng perturbed-DB check.
- **Dataset:** Sinh 120 lượt (`seed=42..161`), giữ 68 mẫu `PASS` (`56.67%`) và loại 52 mẫu `FAIL` kèm lý do (`Column count mismatch`: 7, `Result mismatch on primary DB`: 35, `Failed generalization check on perturbed DB`: 10).
- **AI coding assistant:** Có sử dụng AI coding assistant (Antigravity / Gemini) hỗ trợ viết code, test và tài liệu.

### Bằng chứng

- Chạy kiểm thử và red-team (8/8 PASS):
  `python3 -m unittest discover -s tests -v`
- Chạy lại sinh và lọc dataset để tái lập đúng số liệu (`68 PASS / 52 FAIL`):
  `python3 -m src.generate_dataset --episodes 120 --seed 42 --provider baseline`
- Phần chưa chạy: Do máy chưa cài Ollama và môi trường không có API key/mạng để gọi LLM ngoài, dataset hiện tại được sinh bằng `StochasticSQLAgent` (`stochastic_baseline_v1`) chạy offline; đã tích hợp sẵn `LLMClientAdapter` (`--provider ollama|openai`) trong [`src/agent.py`](src/agent.py) và ghi rõ tình trạng trong [`README.md`](README.md).
