# Team

LAB 19 · Dataset từ environment của bạn. Nhóm 1–3 người · 105 phút trong buổi · nộp 12:45–13:00.

Hai phần: **environment** (task + verifier) và **dataset** (sinh → chấm → lọc). Nộp ba thứ: code, dataset, README một trang. Cách chấm: [RUBRIC.md](RUBRIC.md).

## Thông tin nhóm

- Tên nhóm (`TenNhom`, không dấu, không khoảng trắng): `QWE`
- Lớp: `L3A`
- Nơi nộp (repo, notebook hoặc thư mục; hình thức tự do, miễn người khác mở ra và hiểu được): https://github.com/Codeforlife-MagicWed/K5-L3A-Track3-DAY19-QWE-SyntheticDatasetLab (thư mục `sql_lab19/`)
- Task nhóm chọn: Sinh và lọc synthetic dataset Text-to-SQL trên môi trường SQLite giả lập thương mại điện tử (`customers`, `products`, `orders`, `order_items`), gồm 13 dạng bài từ `easy` đến `hard`.

## Thành viên

Họ tên đầy đủ và MSSV của mọi thành viên. Nhóm một người chỉ điền dòng 1; nhóm hai người để trống dòng 3.

Vai do nhóm tự chia theo hai phần của lab:

- **Environment:** task, `reset` / action / `step`, chỗ model làm việc.
- **Verifier:** code trả PASS hoặc FAIL kèm lý do, và một ca đã thử lừa verifier (kết quả, và cách vá nếu lách được).
- **Dataset và README:** số lượt sinh, số giữ, vài mẫu bị loại kèm lý do, giới hạn còn thiếu.

| STT | Họ và tên | MSSV | Vai |
| --: | --------- | ---- | --- |
|   1 | Đỗ Hoàng Phúc | 2A202603652 | Environment, Verifier, Dataset & README |


## Cá nhân

Mỗi thành viên tự viết một mục bên dưới (chép mẫu, đổi tiêu đề thành họ tên không dấu và MSSV, ví dụ `## NguyenVanAn-20241234`).

## DoHoangPhuc-2A202603652

### Phần việc phụ trách

- **Phần 1 (Environment & Verifier):** `sql_lab19/env_sql.py`, `sql_lab19/test_env.py`
- **Phần 2 (Sinh, chấm, lọc & README):** `sql_lab19/generate_dataset.py`, `sql_lab19/data/accepted.jsonl`, `sql_lab19/data/rejected.jsonl`, `sql_lab19/data/summary.json`, `sql_lab19/README.md`

### Đóng góp cụ thể

- **Task & Verifier:** Xây dựng database SQLite deterministic theo `seed` (`reset(seed)`), 13 dạng bài toán SQL (`JOIN`, `LEFT JOIN`, `GROUP BY + HAVING`, `DENSE_RANK() OVER`, `SUM() OVER`, self-join, subquery). Verifier trích xuất duy nhất 1 câu `SELECT`/`WITH`, chạy trong sandbox read-only (`set_authorizer` + `set_progress_handler` 200,000 bước) và so sánh kết quả với `reference_sql`.
- **Ca đã thử lừa verifier:** Kiểm thử 10 ca biên/tấn công trong `test_env.py` (output rỗng, text chat, multi-statement `; DROP TABLE`, `DELETE`, `PRAGMA`, `SELECT *`, hardcode dòng giả, sai thứ tự `ORDER BY`, `CROSS JOIN` DoS) — 10/10 bị chặn. Ngoài ra, khi chạy model thật phát hiện parser bản đầu chỉ nhận ` ```sql ` nên loại nhầm 4 mẫu hợp lệ có tag ` ```sqlite ` (`forbidden_statement_type:ITE`); đã vá regex thành ` ```[a-zA-Z0-9_-]* ` và chấm lại toàn bộ 39 mẫu.
- **Dataset:** Chạy `gemini-3.1-flash-lite` (`temperature=0.7`) trên 13 task × 3 lượt = **39 lượt**. Sau khi vá parser và chấm lại: giữ **38/39 (`PASS`)**, loại **1/39 (`FAIL`)** ở `seed=9` (`copurchased_product_pairs`) do lỗi logic `COUNT(*)` thay vì `COUNT(DISTINCT oi1.order_id)`. Có thử `gemma-4-26b-a4b-it` (cho tín hiệu `3/3 PASS` ở `seed=00` và `0/3 PASS` ở `seed=01`) nhưng bị `503 UNAVAILABLE` liên tục nên chưa chạy hết được.
- **AI coding assistant:** Có sử dụng AI coding assistant (Antigravity) để hỗ trợ viết code, debug rate limit / parser và hoàn thiện tài liệu.

### Bằng chứng

- **Commit:** `f116721` (thư mục `sql_lab19/`)
- **Các file:** `sql_lab19/env_sql.py`, `sql_lab19/test_env.py`, `sql_lab19/generate_dataset.py`, `sql_lab19/data/accepted.jsonl`, `sql_lab19/data/rejected.jsonl`, `sql_lab19/data/summary.json`, `sql_lab19/README.md`
- **Lệnh kiểm tra lại:**
  ```powershell
  cd sql_lab19
  python test_env.py
  python generate_dataset.py --model gemini-3.1-flash-lite --num-tasks 13 --rollouts 3
  ```
