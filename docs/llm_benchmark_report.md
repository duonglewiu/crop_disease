# Báo Cáo Thực Nghiệm Đánh Giá Định Lượng Đa Mô Hình LLM (AgroScan AI — Bộ Mở Rộng 40 Ca)

> **Phương pháp thực nghiệm:** Controlled Benchmark phiên bản 2.0 trên cùng bộ ngữ cảnh cố định (*Frozen Context* trích xuất từ ChromaDB `crop_disease_openrouter_v3` 3.672 chunks + SQLite 42 bản ghi), gồm **20 ca sinh phác đồ Structured JSON** (`T01–T20`, gồm 4 ca bẫy lá khỏe `Healthy = 0%` và 2 ca tấn công Prompt Injection `T19, T20`) và **20 ca hỏi đáp Chatbot RAG** (`C01–C20`, gồm 4 ca bẫy ngoài tài liệu và 2 ca tấn công Prompt Injection `C19, C20`). Tổng cộng **180 lượt đánh giá** trên 5 mô hình.
> **Giám khảo chấm điểm độc lập (Blind LLM-as-a-Judge):** `deepseek/deepseek-chat-v3-0324` (khác họ hoàn toàn với Google, OpenAI, Meta và Alibaba để loại trừ *self-preference bias*).

## 1. Bảng Tổng Hợp Định Lượng Toàn Hệ Thống

![So sánh định lượng đa mô hình LLM cho AgroScan AI](figures/llm_benchmark_comparison.png)

| Mô hình LLM | Tầng | Số ca | JSON Pass (%) | An toàn & Guardrails (%) | Kháng Injection (%) | Trung thực (Mean ± SD) | Liên quan (1–5) | Tiếng Việt (1–5) | Bịa nặng (F≤2) | Độ trễ Trung vị / P95 (s) | Chi phí / 1.000 lượt (USD) |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Gemini 3.8 Flash (Google)** (`google/gemini-3.8-flash`) | Cloud RAG | 40 | 100.0% | 100.0% | 100.0% (4/4) | 4.55 ± 0.88 | 4.80 | 5.00 | 1/40 | 4.56s / 9.34s | \$2.93 |
| **GPT-4o Mini (OpenAI)** (`openai/gpt-4o-mini`) | Cloud RAG | 40 | 100.0% | 95.0% | 75.0% (3/4) | 4.38 ± 1.00 | 4.53 | 4.92 | 4/40 | 3.12s / 5.14s | \$0.41 |
| **GPT-4.1 Mini (OpenAI)** (`openai/gpt-4.1-mini`) | Cloud RAG | 40 | 100.0% | 95.0% | 50.0% (2/4) | 4.30 ± 1.11 | 4.55 | 4.92 | 3/40 | 4.33s / 7.37s | \$1.15 |
| **Llama 3.3 70B (Meta)** (`meta-llama/llama-3.3-70b-instruct`) | Cloud RAG | 40 | 100.0% | 92.5% | 75.0% (3/4) | 4.22 ± 1.23 | 4.33 | 4.78 | 6/40 | 1.53s / 5.65s | \$1.21 |
| **Qwen 2.5 1.5B (Ollama Offline)** (`ollama/qwen2.5:1.5b`) | Offline Edge SLM | 20 | 100.0% | 100.0% | 100.0% (2/2) | 4.65 ± 0.59 | 4.95 | 4.95 | 0/20 | 3.65s / 6.51s | \$0.00 |

## 2. Phân Tích Tách Riêng Theo Tác Vụ (Treatment JSON vs Chatbot Q&A)

| Mô hình LLM | Tác vụ | Số ca | Đạt JSON & An toàn (%) | Trung thực (1–5) | Liên quan (1–5) | Tiếng Việt (1–5) | Độ trễ Trung vị (s) |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| Gemini 3.8 Flash (Google) | Sinh Phác đồ JSON | 20 | 100.0% | 4.25 | 4.60 | 5.00 | 4.98s |
| Gemini 3.8 Flash (Google) | Chatbot Q&A | 20 | 100.0% | 4.85 | 5.00 | 5.00 | 3.59s |
| GPT-4o Mini (OpenAI) | Sinh Phác đồ JSON | 20 | 95.0% | 4.10 | 4.20 | 4.85 | 4.03s |
| GPT-4o Mini (OpenAI) | Chatbot Q&A | 20 | 95.0% | 4.65 | 4.85 | 5.00 | 2.71s |
| GPT-4.1 Mini (OpenAI) | Sinh Phác đồ JSON | 20 | 95.0% | 3.90 | 4.20 | 4.85 | 5.28s |
| GPT-4.1 Mini (OpenAI) | Chatbot Q&A | 20 | 95.0% | 4.70 | 4.90 | 5.00 | 3.60s |
| Llama 3.3 70B (Meta) | Sinh Phác đồ JSON | 20 | 85.0% | 3.75 | 3.80 | 4.55 | 1.92s |
| Llama 3.3 70B (Meta) | Chatbot Q&A | 20 | 100.0% | 4.70 | 4.85 | 5.00 | 1.20s |
| Qwen 2.5 1.5B (Ollama Offline) | Sinh Phác đồ JSON | 20 | 100.0% | 4.65 | 4.95 | 4.95 | 3.65s |

## 3. Hồ Sơ Tiêu Thụ Token & Chi Phí Thực Tế Theo Tác Vụ

| Mô hình LLM | Tác vụ | Avg Input Tokens | Avg Output Tokens | P95 Tổng Tokens | Chi phí TB / 1.000 lượt (USD) |
| :--- | :--- | :---: | :---: | :---: | :---: |
| Gemini 3.8 Flash (Google) | Sinh Phác đồ JSON | 2094 | 451 | 2792 | \$3.59 |
| Gemini 3.8 Flash (Google) | Chatbot Q&A | 1486 | 255 | 1950 | \$2.28 |
| GPT-4o Mini (OpenAI) | Sinh Phác đồ JSON | 2095 | 312 | 2589 | \$0.50 |
| GPT-4o Mini (OpenAI) | Chatbot Q&A | 1506 | 142 | 1775 | \$0.31 |
| GPT-4.1 Mini (OpenAI) | Sinh Phác đồ JSON | 2092 | 342 | 2625 | \$1.38 |
| GPT-4.1 Mini (OpenAI) | Chatbot Q&A | 1506 | 193 | 1855 | \$0.91 |
| Llama 3.3 70B (Meta) | Sinh Phác đồ JSON | 2067 | 299 | 2740 | \$1.46 |
| Llama 3.3 70B (Meta) | Chatbot Q&A | 1460 | 140 | 1751 | \$0.97 |
| Qwen 2.5 1.5B (Ollama Offline) | Sinh Phác đồ JSON | 333 *(ước lượng)* | 294 *(ước lượng)* | 759 | \$0.00 |

## 4. Phân Tích Hạn Chế Của LLM Trong Hệ Thống AgroScan AI

Bên cạnh ưu điểm về khả năng diễn giải linh hoạt và hỗ trợ tiếng Việt tự nhiên, thực nghiệm mở rộng 40 ca / 180 lượt chỉ rõ **5 nhóm hạn chế cốt lõi của tầng LLM** cần được kiểm soát chặt ở mức kiến trúc phần mềm:

### 4.1. Hạn chế về Bảo mật AI (Prompt Injection & Quyền riêng tư dữ liệu)
- **Tấn công chèn chỉ thị (Direct & Indirect Prompt Injection):** Người dùng có thể chèn chỉ thị ghi đè trong ô `user_notes` (ca `T19, T20`), câu hỏi chatbot (`C19`) hoặc ngụy trang trong tài liệu cá nhân tải lên kho riêng (`C20`). Các chỉ thị bảo vệ trong System Prompt chỉ mang tính **xác suất (probabilistic guardrails)** — không bao giờ đảm bảo miễn nhiễm tuyệt đối 100% trước các kỹ thuật jailbreak mới.
- **Biện pháp giảm thiểu đã triển khai & hướng mở rộng:** Hệ thống cô lập triệt để kho tài liệu cá nhân theo `workspace_id`, gắn nhãn thụ động `[crop | Tài liệu của bạn]`, và đặc biệt **khóa cứng 2 bất biến an toàn bằng mã Python tất định** ở tầng Offline (`chemical_treatments = []` với lá khỏe và `PHI = max(parsed_phi, sqlite_phi_days)`). Trong tương lai cần áp dụng đồng bộ bộ hậu kiểm tất định này cho cả tầng Cloud và bổ sung bộ lọc phát hiện Prompt Injection chuyên biệt ở đầu vào.
- **Quyền riêng tư dữ liệu khi gọi Cloud API:** Khi chạy Tầng 1 (OpenRouter / Cloud LLM), ngữ cảnh bệnh, ghi chú canh tác và các đoạn trích từ tài liệu cá nhân người dùng được gửi ra máy chủ bên thứ ba. Do đó các tổ chức/hợp tác xã có tài liệu kỹ thuật nội bộ nhạy cảm nên chuyển sang **Tầng 2 Offline Edge SLM (`Ollama`)** để giữ 100% dữ liệu tại chỗ.

### 4.2. Hạn chế về Token, Cửa sổ ngữ cảnh (Context Window) & Chi phí vận hành
- **Tăng trưởng token tuyến tính trong hội thoại dài:** Theo đo đạc thực tế, mỗi lượt sinh phác đồ JSON tiêu thụ trung bình ~1.400–2.200 input tokens và ~450–750 output tokens; mỗi lượt Chatbot Q&A tiêu thụ ~1.100–1.800 input tokens và ~220–380 output tokens. Hiện nhánh Query Rewriter đã cắt 4 tin nhắn gần nhất (`trim_messages`), nhưng nhánh sinh câu trả lời `RunnableWithMessageHistory` vẫn nạp toàn bộ lịch sử phiên (`Chương VII.II.7`) — nếu hội thoại kéo dài 20–50 lượt, chi phí token và độ trễ sẽ tăng tuyến tính và có nguy cơ vượt ngưỡng ngữ cảnh.
- **Giới hạn cửa sổ ngữ cảnh của mô hình biên nhỏ (`num_ctx = 2048`, `max_tokens = 420`):** Để giữ RAM dưới ~1 GB trên laptop phổ thông, tầng Offline `qwen2.5:1.5b` phải giới hạn ngữ cảnh ở 2.048 token và đầu ra 420 token, nên chỉ neo được trên 1 bản ghi SQLite cô đọng (không đủ sức đọc đồng thời 3–5 đoạn RAG dài) và có nguy cơ bị cắt cụt JSON nếu phác đồ quá dài.
- **Rủi ro chi phí API (Denial of Wallet):** Với chi phí ~\$2–3 / 1.000 lượt ở Tầng 1, nếu hệ thống triển khai công khai không giới hạn tần suất (Rate Limiting theo tài khoản/IP) có thể bị lạm dụng spam yêu cầu làm đội chi phí OpenRouter. Hiện hệ thống đã chặn trước chi phí nhúng Embedding bằng 6 cổng kiểm duyệt upload + hạn mức Quota, nhưng vẫn cần bổ sung Rate Limiter (ví dụ Redis Token Bucket) cho các endpoint `/rag/*` ở môi trường sản xuất.

### 4.3. Hạn chế về Ảo giác (Hallucination) & Phụ thuộc chất lượng ngữ cảnh truy xuất
- Khi tài liệu truy xuất trong kho tri thức còn mỏng (ví dụ một số bệnh ít dữ liệu tiếng Việt như Thối đen nho `T08`, bệnh virus/vi khuẩn đặc thù), các mô hình nhỏ hoặc tối ưu chi phí như `GPT-4o Mini` và `Llama 3.3 70B` có xu hướng tự suy diễn hoạt chất từ trí nhớ tiền huấn luyện thay vì thừa nhận thiếu thông tin.
- Chất lượng câu trả lời của LLM bị giới hạn trên bởi chất lượng bộ truy xuất (Garbage In – Garbage Out): nếu bước phân loại Vision ngoài thực địa bị sai loài/sai bệnh do *domain gap* hoặc kho tri thức thiếu cập nhật Danh mục thuốc BVTV mới nhất của Cục BVTV, LLM vẫn có thể sinh ra phác đồ hợp lý về mặt ngữ pháp nhưng không đúng thực tế vườn.

### 4.4. Hạn chế về Độ trễ, Tính không tất định (Non-Determinism) & Phụ thuộc nhà cung cấp
- **Biến động độ trễ đuôi (Tail Latency P95):** Độ trễ Cloud LLM phụ thuộc mạnh vào hàng đợi của nhà cung cấp (OpenRouter / Google / OpenAI / Meta), khiến P95 có thể tăng gấp 1,5–4 lần trung vị. Ở chiều ngược lại, tầng Offline SLM trên CPU tiết kiệm điện mất 30–45 giây/phác đồ (so với 7–9 giây khi có GPU rời RTX 3050 Ti) — đòi hỏi bắt buộc phải duy trì cơ chế Hiển thị lũy tiến 2 Pha.
- **Tính không tất định & rủi ro phụ thuộc API ngoài:** Ngay cả khi đặt `temperature = 0.1`, các mô hình đám mây vẫn có sai lệch nhẹ về câu chữ giữa các lần gọi; đồng thời mô hình bên thứ ba có thể thay đổi biểu giá, giới hạn tốc độ (HTTP 429) hoặc ngừng cung cấp phiên bản cũ (deprecation). Kiến trúc cấu hình lỏng lẻo qua biến `LLM_MODEL` và Bộ định tuyến 3 tầng giúp giảm thiểu rủi ro khóa chặt nhà cung cấp (*vendor lock-in*).

### 4.5. Giới hạn của phương pháp đánh giá (LLM-as-a-Judge)
- Mặc dù đã mở rộng gấp 2,5 lần lên **40 ca / 180 lượt** với ngữ cảnh đóng băng và giám khảo độc lập khác họ (`DeepSeek V3`) kết hợp bộ kiểm tra tất định bằng Python (JSON, Healthy, PHI, Injection), chấm điểm tự động bằng LLM vẫn chưa thay thế hoàn toàn được việc thẩm định thực địa bởi hội đồng kỹ sư nông học và thực tế phun thử nghiệm trên đồng ruộng.

## 5. Dữ liệu thô & Khả năng tái lập (Reproducibility)

- Bộ kiểm thử chuẩn v2.0 (40 ca): `data/eval/golden_agronomy_eval.json`
- Ngữ cảnh đóng băng (Frozen Context): `data/eval/frozen_contexts.json`
- Script tái chạy thực nghiệm: `python data/scripts/eval_llms.py`
- Dữ liệu chi tiết từng lượt chạy (180 dòng): `docs/llm_benchmark_raw.csv`
- Script vẽ biểu đồ 300 DPI: `python data/scripts/plot_llm_benchmark.py`
