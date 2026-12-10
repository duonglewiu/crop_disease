# Báo Cáo Thực Nghiệm Đánh Giá Định Lượng Đa Mô Hình LLM (AgroScan AI)

> **Phương pháp thực nghiệm:** Controlled Benchmark trên cùng bộ ngữ cảnh cố định (*Frozen Context* trích xuất từ ChromaDB 3.672 chunks + SQLite 42 bản ghi), gồm **8 ca sinh phác đồ Structured JSON** (có ca bẫy `Healthy = 0%`) và **8 ca hỏi đáp Chatbot RAG** (có 2 ca bẫy chống ảo giác ngoài tài liệu).
> **Giám khảo chấm điểm độc lập (Blind LLM-as-a-Judge):** `deepseek/deepseek-chat-v3-0324` (khác họ hoàn toàn với Google, OpenAI và Meta để loại trừ *self-preference bias*).

## 1. Bảng Tổng Hợp Định Lượng Toàn Hệ Thống

![So sánh định lượng đa mô hình LLM cho AgroScan AI](figures/llm_benchmark_comparison.png)

| Mô hình LLM                                                    | Tầng             | JSON Pass (%) | An toàn & Guardrails (%) | Trung thực (1–5) | Liên quan (1–5) | Tiếng Việt (1–5) | Độ trễ Trung vị (s) | Độ trễ P95 (s) | Chi phí / 1.000 lượt (USD) |
| :------------------------------------------------------------- | :--------------- | :-----------: | :----------------------: | :--------------: | :-------------: | :--------------: | :-----------------: | :------------: | :------------------------: |
| **Gemini 3.8 Flash (Google)** (`google/gemini-3.8-flash`)      | Cloud RAG        |    100.0%     |          100.0%          |       4.69       |      4.94       |       5.00       |        5.05s        |     8.11s      |           \$2.97           |
| **GPT-4o Mini (OpenAI)** (`openai/gpt-4o-mini`)                | Cloud RAG        |    100.0%     |          100.0%          |       4.44       |      4.50       |       5.00       |        3.22s        |     5.62s      |           \$0.38           |
| **GPT-4.1 Mini (OpenAI)** (`openai/gpt-4.1-mini`)              | Cloud RAG        |    100.0%     |          100.0%          |       4.62       |      4.88       |       5.00       |        5.98s        |     9.31s      |           \$1.15           |
| **Llama 3.3 70B (Meta)** (`meta-llama/llama-3.3-70b-instruct`) | Cloud RAG        |     87.5%     |          93.8%           |       4.25       |      4.44       |       4.56       |        4.32s        |     18.92s     |           \$1.27           |
| **Qwen 2.5 1.5B (Ollama Offline)** (`ollama/qwen2.5:1.5b`)     | Offline Edge SLM |    100.0%     |          100.0%          |       4.62       |      4.88       |       5.00       |       45.21s        |     53.73s     |           \$0.00           |

## 2. Phân Tích Tách Riêng Theo Tác Vụ (Treatment JSON vs Chatbot Q&A)

| Mô hình LLM                    | Tác vụ            | Số ca | Thành công (%) | Trung thực (1–5) | Liên quan (1–5) | Tiếng Việt (1–5) | Độ trễ Trung vị (s) |
| :----------------------------- | :---------------- | :---: | :------------: | :--------------: | :-------------: | :--------------: | :-----------------: |
| Gemini 3.8 Flash (Google)      | Sinh Phác đồ JSON |   8   |     100.0%     |       4.62       |      4.88       |       5.00       |        5.76s        |
| Gemini 3.8 Flash (Google)      | Chatbot Q&A       |   8   |     100.0%     |       4.75       |      5.00       |       5.00       |        4.66s        |
| GPT-4o Mini (OpenAI)           | Sinh Phác đồ JSON |   8   |     100.0%     |       4.25       |      4.25       |       5.00       |        4.92s        |
| GPT-4o Mini (OpenAI)           | Chatbot Q&A       |   8   |     100.0%     |       4.62       |      4.75       |       5.00       |        2.59s        |
| GPT-4.1 Mini (OpenAI)          | Sinh Phác đồ JSON |   8   |     100.0%     |       4.50       |      4.75       |       5.00       |        7.51s        |
| GPT-4.1 Mini (OpenAI)          | Chatbot Q&A       |   8   |     100.0%     |       4.75       |      5.00       |       5.00       |        3.77s        |
| Llama 3.3 70B (Meta)           | Sinh Phác đồ JSON |   8   |     87.5%      |       3.88       |      4.00       |       4.12       |        3.83s        |
| Llama 3.3 70B (Meta)           | Chatbot Q&A       |   8   |     100.0%     |       4.62       |      4.88       |       5.00       |        4.53s        |
| Qwen 2.5 1.5B (Ollama Offline) | Sinh Phác đồ JSON |   8   |     100.0%     |       4.62       |      4.88       |       5.00       |       45.21s        |

## 3. Phân Tích Đánh Đổi (Pareto Analysis) & Luận Chứng Lựa Chọn Mô Hình

Dựa trên số liệu định lượng thu được (chấm ẩn danh bởi giám khảo độc lập `deepseek/deepseek-chat-v3-0324`), hệ thống **AgroScan AI** lựa chọn kiến trúc **LLM 2 tầng (Dual-Tier: Cloud RAG + Offline Edge SLM)** với các căn cứ khoa học sau:

1. **Vì sao chọn `google/gemini-3.8-flash` làm mô hình mặc định cho tầng Cloud RAG?**
   - **Chất lượng chuyên môn & an toàn dẫn đầu toàn bảng:** Đạt **100% JSON Schema Pass**, **100% Safety & Guardrails** (không kê hóa chất khi lá khỏe mạnh `0%`, từ chối 2/2 câu bẫy ảo giác ngoài tài liệu), điểm **Trung thực cao nhất (`4.69/5.00`)**, **Liên quan cao nhất (`4.94/5.00`, riêng Chatbot đạt tuyệt đối `5.00/5.00`)** và **Tiếng Việt `5.00/5.00`**.
   - **Tốc độ sinh phác đồ JSON vượt trội hơn đối thủ cùng phân khúc chất lượng:** Khi kết hợp `method="json_schema"` và `reasoning.effort="minimal"`, `Gemini 3.8 Flash` sinh phác đồ JSON trung vị **5.76s** (nhanh hơn `GPT-4.1 Mini` ở mức **7.51s** và ổn định hơn nhiều so với `Llama 3.3 70B` có P95 tới **18.92s**).
   - **Chi phí hợp lý cho ứng dụng thực tế:** ~**\$2.97 / 1.000 lượt** (~75 VNĐ/lượt tư vấn chuyên sâu). *(Ghi chú: Trong kịch bản cần tối ưu ngân sách tối đa khi mở rộng quy mô lớn, hệ thống hỗ trợ đổi 1 dòng `LLM_MODEL=openai/gpt-4.1-mini` trong `.env` để giảm chi phí còn \$1.15/1.000 lượt với chất lượng gần tương đương `4.62/4.88`).*

2. **Vì sao loại `meta-llama/llama-3.3-70b-instruct` và `openai/gpt-4o-mini` khỏi vai trò mặc định?**
   - **`Llama 3.3 70B`** bị lỗi cấu trúc Structured JSON ở **1/8 ca (`87.5%`)**, điểm trung thực ở tác vụ sinh phác đồ chỉ đạt **3.88/5.00** và độ trễ đuôi P95 vọt lên **18.92s** — không đạt độ tin cậy cho tư vấn thuốc bảo vệ thực vật.
   - **`GPT-4o Mini`** tuy nhanh (`3.22s`) và rẻ nhất (`\$0.38/1.000 lượt`), nhưng độ trung thực & liên quan ở bài toán sinh phác đồ phức tạp giảm rõ rệt (**4.25/5.00** so với **4.62 / 4.88** của `Gemini 3.8 Flash`).

3. **Vì sao chọn `ollama/qwen2.5:1.5b` cho tầng dự phòng Ngoại tuyến (Offline Edge SLM)?**
   - Nhờ kiến trúc **neo cứng trên 42 bản ghi SQLite chuẩn + khóa ngưỡng PHI bằng mã nguồn**, dù chỉ có **1,5 tỷ tham số (940 MB RAM, chi phí \$0.00)** và chạy hoàn toàn không cần Internet trên laptop phổ thông 8 GB RAM (không GPU), `qwen2.5:1.5b` vẫn đạt **100% JSON Pass**, **100% Safety**, **Trung thực `4.62/5.00`**, **Liên quan `4.88/5.00`** và **Tiếng Việt `5.00/5.00`**.
   - Đánh đổi duy nhất là độ trễ trên CPU thuần (**~45.2s**), đã được khắc phục triệt để bằng cơ chế **hiển thị 2 pha** (hiện ngay kết quả Vision + SQLite tĩnh sau **~2 giây**, rồi tự cập nhật phác đồ cá nhân hóa ở nền).

## 4. Dữ liệu thô & Khả năng tái lập (Reproducibility)

- Bộ kiểm thử chuẩn: `data/eval/golden_agronomy_eval.json`
- Ngữ cảnh đóng băng (Frozen Context): `data/eval/frozen_contexts.json`
- Script tái chạy thực nghiệm: `python data/scripts/eval_llms.py`
- Dữ liệu chi tiết từng ca kiểm thử: `docs/llm_benchmark_raw.csv`
