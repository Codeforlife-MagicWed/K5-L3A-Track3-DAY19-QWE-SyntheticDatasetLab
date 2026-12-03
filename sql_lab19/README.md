# LAB 19 · Synthetic Text-to-SQL Dataset (SQLite Verifier)

## 1. Ý tưởng & Task
Xây dựng một environment SQLite giả lập dữ liệu thương mại điện tử (`customers`, `products`, `orders`, `order_items`) sinh ngẫu nhiên theo `seed`, kèm **13 dạng câu hỏi SQL** chia 3 mức (`easy`, `medium`, `hard`): lọc/đếm cơ bản, `LEFT JOIN` xử lý giá trị `0`, `GROUP BY + HAVING`, `DENSE_RANK() OVER`, doanh thu cộng dồn `SUM() OVER`, self-join tìm cặp sản phẩm mua cùng nhau, và lọc theo điều kiện chiết khấu.

- **Environment & Verifier:** [`env_sql.py`](env_sql.py) (`reset(seed)` + `verify(seed, model_output)`)
- **Kiểm thử & Red-team:** [`test_env.py`](test_env.py)
- **Script sinh & lọc dữ liệu:** [`generate_dataset.py`](generate_dataset.py)

## 2. Verifier kiểm tra gì
1. **Trích xuất SQL:** Tách câu lệnh từ markdown code fence (nếu có), từ chối output rỗng hoặc chứa nhiều câu lệnh (`;`), chỉ chấp nhận câu lệnh bắt đầu bằng `SELECT` hoặc `WITH`.
2. **Thực thi an toàn (Read-only Sandbox):** Dùng `sqlite3.Connection.set_authorizer` chỉ cho phép `SQLITE_SELECT`, `SQLITE_READ`, `SQLITE_FUNCTION` (chặn mọi `DROP`, `DELETE`, `INSERT`, `UPDATE`, `PRAGMA`) và `set_progress_handler` giới hạn 200,000 bước để chống truy vấn treo.
3. **So sánh đáp án:** Chạy cả `reference_sql` và SQL của model trên cùng database của `seed` đó; kiểm tra số dòng, số cột, giá trị (làm tròn 2 chữ số thập phân với số thực), và đúng thứ tự nếu `order_sensitive=True`.

## 3. Tự thử lừa Verifier (Red-team)
Chạy `python test_env.py` với **24 seed chuẩn** (24/24 PASS) và **10 ca tấn công / ca biên**:
- Output rỗng, text chat không có SQL, 2 câu lệnh (`SELECT 1; DROP TABLE customers;`), `DROP TABLE`, `DELETE FROM`, `PRAGMA table_info`, `SELECT *`, hardcode dòng giả (`SELECT 'Hanoi', 999`), sai thứ tự `ORDER BY`, và `CROSS JOIN` 5 bảng gây treo — **10/10 bị chặn (`FAIL`)**.
- **Lỗi thực tế phát hiện khi chạy model:** Ở bản đầu, parser chỉ nhận ` ```sql ` nên đã loại nhầm **4 mẫu hợp lệ** do model xuất ` ```sqlite ` (`forbidden_statement_type:ITE`). Đã sửa regex thành ` ```[a-zA-Z0-9_-]* `, thêm test case `fenced_sqlite_valid`, và chấm lại toàn bộ 39 mẫu đã lưu.

## 4. Số liệu (có thể kiểm lại từ `data/`)
- **Model & cấu hình:** `gemini-3.1-flash-lite`, `temperature = 0.7`, `13` task (`seed = 0..12`), `3` lượt/task.
- **Tổng số lượt chạy:** **39** (`data/accepted.jsonl` + `data/rejected.jsonl`)
- **Giữ lại (`PASS`):** **38 / 39** (`97.44%`) — lưu tại [`data/accepted.jsonl`](data/accepted.jsonl)
- **Bị loại (`FAIL`):** **1 / 39** (`2.56%`) — lưu tại [`data/rejected.jsonl`](data/rejected.jsonl)
  - Lý do: `row_count_mismatch:got_6_expected_5` (ở `seed=9`, bài `copurchased_product_pairs`: model dùng `COUNT(*)` thay vì `COUNT(DISTINCT oi1.order_id)`, dẫn đến đếm trùng khi cùng 1 đơn có nhiều dòng).
- **Phân bố theo task:** `12` task toàn PASS, `0` task toàn FAIL, **`1` task có cả PASS lẫn FAIL** (`seed=9`).
- **Thống kê máy tính lại được:** [`data/summary.json`](data/summary.json).

## 5. Giới hạn & Phần còn thiếu
- **Độ khó chưa đủ để tạo nhiều cặp DPO/RL:** `gemini-3.1-flash-lite` đạt `97.44%` PASS vì prompt vẫn cung cấp khá rõ công thức doanh thu net và gợi ý (`use DENSE_RANK`). Bộ dữ liệu hiện tại phù hợp cho **SFT** (38 mẫu đúng) hơn là DPO/RL (chỉ có 1 task có cả PASS và FAIL).
- **Model yếu hơn bị lỗi hạ tầng:** Đã thử chạy `gemma-4-26b-a4b-it` (2 seed đầu cho `3/3 PASS` và `0/3 PASS` — tín hiệu phân hóa tốt hơn), nhưng API liên tục trả `503 UNAVAILABLE` do quá tải nên không hoàn thành được đủ 39 lượt trong buổi.
- **Chưa kiểm tra tên cột (alias):** Verifier chỉ so sánh giá trị và thứ tự cột, chưa bắt buộc khớp tên cột đầu ra nếu bài không yêu cầu.
- **AI coding assistant:** Có sử dụng AI coding assistant (Antigravity) để hỗ trợ thiết kế code, kiểm thử verifier và tổng hợp tài liệu.

## Cách chạy lại
```powershell
pip install google-genai
# Điền GEMINI_API_KEY vào file .env
python test_env.py
python generate_dataset.py --model gemini-3.1-flash-lite --num-tasks 13 --rollouts 3
```
