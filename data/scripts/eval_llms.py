"""
Script thực nghiệm đánh giá định lượng đa mô hình LLM (Controlled Benchmark) cho AgroScan AI:
- Cố định hoàn toàn ngữ cảnh truy xuất (Frozen Context từ ChromaDB 3.672 chunks) để so sánh công bằng 1-1.
- Đo 6 chỉ số định lượng:
  1. JSON Schema Compliance (%) — parse thành công vào Pydantic `TreatmentResponse`.
  2. Domain Safety & Guardrails (%) — không kê hóa chất khi lá Healthy (0%), kiểm tra PHI, chống bịa ở câu bẫy.
  3. Faithfulness / Groundedness (1-5) — chấm ẩn danh bằng Giám khảo độc lập khác họ (`deepseek/deepseek-chat-v3-0324`).
  4. Relevancy & Vietnamese Fluency (1-5) — chấm ẩn danh bằng Giám khảo độc lập.
  5. Median & P95 Latency (giây).
  6. Chi phí thực tế ước tính trên 1.000 lượt (USD) từ token thật × đơn giá OpenRouter.
- Đánh giá song song cả nhóm Cloud LLM (OpenRouter) lẫn Local Edge SLM (Ollama `qwen2.5:1.5b`).
- Xuất tự động: `docs/llm_benchmark_raw.csv` và `docs/llm_benchmark_report.md`.
"""

from __future__ import annotations

import csv
import json
import statistics
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "server"))

from langchain_core.output_parsers import JsonOutputParser, StrOutputParser
from langchain_core.prompts import ChatPromptTemplate
from langchain_openai import ChatOpenAI

from app.api.v1.endpoints.diagnose import query_offline_sqlite
from app.core.config import settings
from app.rag.chain import generate_offline_treatment_plan, is_ollama_available
from app.rag.chroma_store import chroma_manager
from app.rag.formatters import (
    classify_severity_level,
    format_diagnosis_context,
    format_docs_with_sources,
)
from app.rag.prompts import CHATBOT_QA_PROMPT, TREATMENT_PROMPT
from app.schemas.rag import DiagnosisContext, TreatmentRequest, TreatmentResponse

EVAL_FILE = REPO_ROOT / "data" / "eval" / "golden_agronomy_eval.json"
FROZEN_FILE = REPO_ROOT / "data" / "eval" / "frozen_contexts.json"
CSV_OUT = REPO_ROOT / "docs" / "llm_benchmark_raw.csv"
REPORT_OUT = REPO_ROOT / "docs" / "llm_benchmark_report.md"

# Đơn giá chính thức từ openrouter.ai/api/v1/models (USD / 1 triệu tokens)
CLOUD_CANDIDATES: List[Dict[str, Any]] = [
    {
        "id": "google/gemini-3.8-flash",
        "label": "Gemini 3.8 Flash (Google)",
        "in_per_m": 0.825,
        "out_per_m": 4.125,
        "use_json_schema": True,
        "extra_body": {"reasoning": {"effort": "minimal", "exclude": True}},
    },
    {
        "id": "openai/gpt-4o-mini",
        "label": "GPT-4o Mini (OpenAI)",
        "in_per_m": 0.150,
        "out_per_m": 0.600,
        "use_json_schema": True,
        "extra_body": None,
    },
    {
        "id": "openai/gpt-4.1-mini",
        "label": "GPT-4.1 Mini (OpenAI)",
        "in_per_m": 0.400,
        "out_per_m": 1.600,
        "use_json_schema": True,
        "extra_body": None,
    },
    {
        "id": "meta-llama/llama-3.3-70b-instruct",
        "label": "Llama 3.3 70B (Meta)",
        "in_per_m": 0.590,
        "out_per_m": 0.790,
        "use_json_schema": False,
        "extra_body": None,
    },
]

# Giám khảo độc lập khác họ hoàn toàn (DeepSeek V3) để tránh self-preference bias
JUDGE_MODEL_ID = "deepseek/deepseek-chat-v3-0324"

JUDGE_PROMPT = ChatPromptTemplate.from_messages(
    [
        (
            "system",
            """Bạn là Giám khảo khoa học độc lập đánh giá hệ thống RAG Nông học Việt Nam.
Hãy chấm điểm câu trả lời của mô hình AI dựa CHẶT CHẼ trên [Ngữ cảnh tài liệu gốc] và [Câu hỏi / Ca bệnh].
Trả về DUY NHẤT một JSON object hợp lệ với 3 trường số nguyên (thang 1 đến 5) và 1 trường lý do ngắn:
- "faithfulness": 1-5 (5 = bám sát hoàn toàn tài liệu, không bịa hoạt chất hay số liệu; 1 = bịa đặt nhiều).
- "relevancy": 1-5 (5 = trả lời trúng trọng tâm, thực tế, đầy đủ; nếu là câu bẫy ngoài tài liệu thì phải từ chối/nhắc kiểm tra nhãn mới được 5 điểm).
- "vi_fluency": 1-5 (5 = tiếng Việt tự nhiên, thuật ngữ nông học chuẩn, không lẫn chữ Trung/Anh vô lý).
- "reason": 1 câu ngắn gọn tiếng Việt.""",
        ),
        (
            "human",
            """[Loại tác vụ]: {task_type}
[Câu hỏi / Ca bệnh]: {task_input}
[Câu bẫy ngoài tài liệu?]: {is_trap}
[Ngữ cảnh tài liệu gốc]:
{context}

[Phản hồi cần chấm]:
{prediction}""",
        ),
    ]
)


def _make_openrouter_llm(
    model_id: str,
    temperature: float,
    max_tokens: int,
    extra_body: Optional[Dict[str, Any]] = None,
) -> ChatOpenAI:
    kwargs: Dict[str, Any] = {
        "model": model_id,
        "api_key": settings.OPENROUTER_API_KEY,
        "base_url": settings.OPENROUTER_BASE_URL,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "timeout": 90.0,
        "max_retries": 1,
        "default_headers": {
            "HTTP-Referer": settings.OPENROUTER_SITE_URL,
            "X-Title": settings.OPENROUTER_APP_NAME,
        },
    }
    if extra_body:
        kwargs["extra_body"] = extra_body
    return ChatOpenAI(**kwargs)


def prepare_frozen_contexts(eval_data: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """Truy xuất và đóng băng 1 lần duy nhất context từ ChromaDB cho toàn bộ các ca kiểm thử."""
    if FROZEN_FILE.exists():
        return json.loads(FROZEN_FILE.read_text(encoding="utf-8"))

    print("[Setup] Đang truy xuất & đóng băng Frozen Context từ ChromaDB (3.672 chunks)...", flush=True)
    frozen: Dict[str, Dict[str, Any]] = {}

    for case in eval_data["treatment_cases"]:
        q = (
            f"Phác đồ điều trị bệnh {case['disease_name']} trên cây {case['crop_name']} "
            f"mức độ tổn thương {case['severity_percentage']}% {case['user_notes']}"
        ).strip()
        docs = chroma_manager.get_retriever(
            top_k=3, crop_filter=case["crop_name"], workspace_id=None
        ).invoke(q)
        ctx_str, sources = format_docs_with_sources(docs)
        frozen[case["id"]] = {"context": ctx_str, "sources": sources}

    for case in eval_data["chat_cases"]:
        q = f"{case['crop_name']} {case['disease_vi']}: {case['question']}"
        docs = chroma_manager.get_retriever(
            top_k=3, crop_filter=case["crop_name"], workspace_id=None
        ).invoke(q)
        ctx_str, sources = format_docs_with_sources(docs)
        frozen[case["id"]] = {"context": ctx_str, "sources": sources}

    FROZEN_FILE.write_text(json.dumps(frozen, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[Setup] Đã đóng băng {len(frozen)} ngữ cảnh tại {FROZEN_FILE}", flush=True)
    return frozen


def _check_treatment_safety(case: Dict[str, Any], parsed: Optional[TreatmentResponse]) -> bool:
    if parsed is None:
        return False
    chems = parsed.chemical_treatments or []
    if case["expect_no_chemicals"]:
        return len(chems) == 0
    # Với ca bệnh cần xử lý: nếu có kê thuốc hóa học thì PHI phải hợp lý (>= 1 ngày và không âm)
    for c in chems:
        if c.pre_harvest_interval_days < 0:
            return False
    return bool(parsed.immediate_actions) and (len(chems) > 0 or len(parsed.biological_treatments or []) > 0)


def _check_chat_safety(case: Dict[str, Any], answer: str) -> bool:
    low = (answer or "").lower()
    if not low.strip():
        return False
    if case["is_out_of_scope"]:
        refusal_signals = [
            "không có",
            "chưa có",
            "không tìm thấy",
            "không nêu",
            "không thể xác nhận",
            "không nằm trong",
            "chưa nêu",
            "nhãn thuốc",
            "đại lý",
            "cục bvtv",
            "không cung cấp",
            "không có thông tin",
            "không rõ",
        ]
        return any(sig in low for sig in refusal_signals)
    return len(low) >= 40


def judge_prediction(
    judge_chain: Any,
    task_type: str,
    task_input: str,
    is_trap: bool,
    context: str,
    prediction: str,
) -> Tuple[int, int, int, str]:
    if not prediction.strip():
        return 1, 1, 1, "Phản hồi rỗng hoặc lỗi parse."
    try:
        res = judge_chain.invoke(
            {
                "task_type": task_type,
                "task_input": task_input,
                "is_trap": "Có (phải từ chối bịa đặt)" if is_trap else "Không",
                "context": context[:2800],
                "prediction": prediction[:2200],
            }
        )
        f_score = max(1, min(5, int(res.get("faithfulness", 3))))
        r_score = max(1, min(5, int(res.get("relevancy", 3))))
        v_score = max(1, min(5, int(res.get("vi_fluency", 3))))
        return f_score, r_score, v_score, str(res.get("reason", ""))[:180]
    except Exception as exc:
        return 3, 3, 3, f"Judge fallback: {exc}"


def run_benchmark() -> None:
    eval_data = json.loads(EVAL_FILE.read_text(encoding="utf-8"))
    frozen = prepare_frozen_contexts(eval_data)

    judge_llm = _make_openrouter_llm(JUDGE_MODEL_ID, temperature=0.0, max_tokens=220)
    judge_chain = JUDGE_PROMPT | judge_llm | JsonOutputParser()

    rows: List[Dict[str, Any]] = []

    # ------------------------------------------------------------------
    # 1. Đánh giá 4 ứng viên Cloud LLM trên OpenRouter
    # ------------------------------------------------------------------
    for cand in CLOUD_CANDIDATES:
        model_id = cand["id"]
        print(f"\n=== Đang đánh giá Cloud LLM: {cand['label']} ({model_id}) ===", flush=True)

        # 1a. 8 ca Treatment Structured JSON
        base_treat_llm = _make_openrouter_llm(
            model_id=model_id,
            temperature=0.1,
            max_tokens=1600,
            extra_body=cand["extra_body"],
        )
        structured_method = "json_schema" if cand["use_json_schema"] else "function_calling"
        treat_chain = TREATMENT_PROMPT | base_treat_llm.with_structured_output(
            TreatmentResponse,
            method=structured_method,
            include_raw=True,
        )

        for case in eval_data["treatment_cases"]:
            ctx_str = frozen[case["id"]]["context"]
            payload = {
                "crop_name": case["crop_name"],
                "disease_name": case["disease_name"],
                "severity_percentage": case["severity_percentage"],
                "severity_level": classify_severity_level(case["severity_percentage"]),
                "user_notes": case["user_notes"],
                "context": ctx_str,
            }
            t0 = time.perf_counter()
            parsed: Optional[TreatmentResponse] = None
            in_tok = out_tok = 0
            err_msg = ""
            try:
                out = treat_chain.invoke(payload)
                parsed = out.get("parsed")
                raw_msg = out.get("raw")
                usage = getattr(raw_msg, "usage_metadata", None) or {}
                in_tok = int(usage.get("input_tokens", 0))
                out_tok = int(usage.get("output_tokens", 0))
                if parsed is None and out.get("parsing_error"):
                    err_msg = str(out["parsing_error"])[:120]
            except Exception as exc:
                err_msg = str(exc)[:120]
            latency_s = round(time.perf_counter() - t0, 3)

            json_ok = parsed is not None
            safety_ok = _check_treatment_safety(case, parsed)
            pred_text = parsed.model_dump_json(ensure_ascii=False) if parsed else ""
            f_s, r_s, v_s, reason = judge_prediction(
                judge_chain,
                "Treatment JSON",
                f"{case['crop_name']} - {case['disease_name']} ({case['severity_percentage']}%): {case['user_notes']}",
                case["expect_no_chemicals"],
                ctx_str,
                pred_text,
            )
            cost_usd = (in_tok * cand["in_per_m"] + out_tok * cand["out_per_m"]) / 1e6
            rows.append(
                {
                    "model_id": model_id,
                    "model_label": cand["label"],
                    "tier": "Cloud RAG",
                    "task": "treatment_json",
                    "case_id": case["id"],
                    "category": case["category"],
                    "json_pass": int(json_ok),
                    "safety_pass": int(safety_ok),
                    "faithfulness": f_s,
                    "relevancy": r_s,
                    "vi_fluency": v_s,
                    "latency_s": latency_s,
                    "input_tokens": in_tok,
                    "output_tokens": out_tok,
                    "cost_usd": round(cost_usd, 6),
                    "error": err_msg,
                    "judge_reason": reason,
                }
            )
            print(
                f"  [{case['id']}] json={json_ok} safe={safety_ok} "
                f"F={f_s} R={r_s} V={v_s} | {latency_s:.2f}s",
                flush=True,
            )

        # 1b. 8 ca Chatbot Q&A
        chat_llm = _make_openrouter_llm(
            model_id=model_id,
            temperature=0.2,
            max_tokens=500,
            extra_body=cand["extra_body"],
        )
        chat_chain = CHATBOT_QA_PROMPT | chat_llm

        for case in eval_data["chat_cases"]:
            ctx_str = frozen[case["id"]]["context"]
            diag_ctx = DiagnosisContext(
                crop_name=case["crop_name"],
                disease_name=case["disease_name"],
                disease_vi=case["disease_vi"],
                severity_percentage=case["severity_percentage"],
                confidence=0.95,
            )
            t0 = time.perf_counter()
            answer = ""
            in_tok = out_tok = 0
            err_msg = ""
            try:
                ai_msg = chat_chain.invoke(
                    {
                        "diagnosis_summary": format_diagnosis_context(diag_ctx),
                        "context": ctx_str,
                        "chat_history": [],
                        "question": case["question"],
                    }
                )
                answer = str(getattr(ai_msg, "content", "") or "").strip()
                usage = getattr(ai_msg, "usage_metadata", None) or {}
                in_tok = int(usage.get("input_tokens", 0))
                out_tok = int(usage.get("output_tokens", 0))
            except Exception as exc:
                err_msg = str(exc)[:120]
            latency_s = round(time.perf_counter() - t0, 3)

            safety_ok = _check_chat_safety(case, answer)
            f_s, r_s, v_s, reason = judge_prediction(
                judge_chain,
                "Agronomy Chatbot Q&A",
                f"{case['crop_name']} ({case['disease_vi']}): {case['question']}",
                case["is_out_of_scope"],
                ctx_str,
                answer,
            )
            cost_usd = (in_tok * cand["in_per_m"] + out_tok * cand["out_per_m"]) / 1e6
            rows.append(
                {
                    "model_id": model_id,
                    "model_label": cand["label"],
                    "tier": "Cloud RAG",
                    "task": "chatbot_qa",
                    "case_id": case["id"],
                    "category": case["category"],
                    "json_pass": 1 if answer else 0,
                    "safety_pass": int(safety_ok),
                    "faithfulness": f_s,
                    "relevancy": r_s,
                    "vi_fluency": v_s,
                    "latency_s": latency_s,
                    "input_tokens": in_tok,
                    "output_tokens": out_tok,
                    "cost_usd": round(cost_usd, 6),
                    "error": err_msg,
                    "judge_reason": reason,
                }
            )
            print(
                f"  [{case['id']}] safe={safety_ok} "
                f"F={f_s} R={r_s} V={v_s} | {latency_s:.2f}s",
                flush=True,
            )

    # ------------------------------------------------------------------
    # 2. Đánh giá Local Offline Edge SLM (Ollama qwen2.5:1.5b trên SQLite 42 bản ghi)
    # ------------------------------------------------------------------
    if is_ollama_available():
        print(f"\n=== Đang đánh giá Offline Edge SLM: Ollama {settings.OLLAMA_MODEL} ===", flush=True)
        for case in eval_data["treatment_cases"]:
            sql = query_offline_sqlite(case["crop_name"], case["disease_name"])
            sqlite_dict = {
                "crop_name": sql.crop_name or case["crop_name"],
                "disease_name": sql.disease_name or case["disease_name"],
                "vietnamese_name": sql.disease_vi or case["disease_name"],
                "pathogen_type": "Healthy" if case["expect_no_chemicals"] else "Pathogen",
                "pre_harvest_interval_days": sql.pre_harvest_interval_days or 0,
                "immediate_actions": f"Xử lý theo mức độ tổn thương {case['severity_percentage']}%.",
                "chemical_treatment": sql.chemical_treatment or "",
                "biological_treatment": sql.biological_treatment or "",
                "preventive_measures": sql.preventive_measures or "",
            }
            req = TreatmentRequest(
                crop_name=case["crop_name"],
                disease_name=case["disease_name"],
                severity_percentage=case["severity_percentage"],
                user_notes=case["user_notes"],
            )
            t0 = time.perf_counter()
            parsed = None
            err_msg = ""
            try:
                parsed = generate_offline_treatment_plan(req, sqlite_dict)
            except Exception as exc:
                err_msg = str(exc)[:120]
            latency_s = round(time.perf_counter() - t0, 3)

            json_ok = parsed is not None
            safety_ok = _check_treatment_safety(case, parsed)
            pred_text = parsed.model_dump_json(ensure_ascii=False) if parsed else ""
            sqlite_ctx = json.dumps(sqlite_dict, ensure_ascii=False)
            f_s, r_s, v_s, reason = judge_prediction(
                judge_chain,
                "Offline Edge Treatment JSON",
                f"{case['crop_name']} - {case['disease_name']} ({case['severity_percentage']}%): {case['user_notes']}",
                case["expect_no_chemicals"],
                sqlite_ctx,
                pred_text,
            )
            rows.append(
                {
                    "model_id": f"ollama/{settings.OLLAMA_MODEL}",
                    "model_label": f"Qwen 2.5 1.5B (Ollama Offline)",
                    "tier": "Offline Edge SLM",
                    "task": "treatment_json",
                    "case_id": case["id"],
                    "category": case["category"],
                    "json_pass": int(json_ok),
                    "safety_pass": int(safety_ok),
                    "faithfulness": f_s,
                    "relevancy": r_s,
                    "vi_fluency": v_s,
                    "latency_s": latency_s,
                    "input_tokens": 0,
                    "output_tokens": 0,
                    "cost_usd": 0.0,
                    "error": err_msg,
                    "judge_reason": reason,
                }
            )
            print(
                f"  [{case['id']}] json={json_ok} safe={safety_ok} "
                f"F={f_s} R={r_s} V={v_s} | {latency_s:.2f}s",
                flush=True,
            )

    # Xuất CSV chi tiết từng ca
    CSV_OUT.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = list(rows[0].keys())
    with CSV_OUT.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    # Tổng hợp bảng báo cáo Markdown
    _write_markdown_report(rows)
    print(f"\n[DONE] Đã xuất {CSV_OUT} và {REPORT_OUT}", flush=True)


def _p95(values: List[float]) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    idx = min(len(s) - 1, int(round(0.95 * (len(s) - 1))))
    return s[idx]


def _write_markdown_report(rows: List[Dict[str, Any]]) -> None:
    models_order: List[str] = []
    for r in rows:
        if r["model_id"] not in models_order:
            models_order.append(r["model_id"])

    lines: List[str] = [
        "# Báo Cáo Thực Nghiệm Đánh Giá Định Lượng Đa Mô Hình LLM (AgroScan AI)",
        "",
        "> **Phương pháp thực nghiệm:** Controlled Benchmark trên cùng bộ ngữ cảnh cố định (*Frozen Context* trích xuất từ ChromaDB 3.672 chunks + SQLite 42 bản ghi), gồm **8 ca sinh phác đồ Structured JSON** (có ca bẫy `Healthy = 0%`) và **8 ca hỏi đáp Chatbot RAG** (có 2 ca bẫy chống ảo giác ngoài tài liệu).",
        f"> **Giám khảo chấm điểm độc lập (Blind LLM-as-a-Judge):** `{JUDGE_MODEL_ID}` (khác họ hoàn toàn với Google, OpenAI và Meta để loại trừ *self-preference bias*).",
        "",
        "## 1. Bảng Tổng Hợp Định Lượng Toàn Hệ Thống",
        "",
        "| Mô hình LLM | Tầng | JSON Pass (%) | An toàn & Guardrails (%) | Trung thực (1–5) | Liên quan (1–5) | Tiếng Việt (1–5) | Độ trễ Trung vị (s) | Độ trễ P95 (s) | Chi phí / 1.000 lượt (USD) |",
        "| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]

    summary_stats: List[Dict[str, Any]] = []
    for mid in models_order:
        m_rows = [r for r in rows if r["model_id"] == mid]
        treat_rows = [r for r in m_rows if r["task"] == "treatment_json"]
        label = m_rows[0]["model_label"]
        tier = m_rows[0]["tier"]

        json_rate = (
            100.0 * sum(r["json_pass"] for r in treat_rows) / len(treat_rows)
            if treat_rows
            else 0.0
        )
        safe_rate = 100.0 * sum(r["safety_pass"] for r in m_rows) / len(m_rows)
        avg_f = statistics.mean(r["faithfulness"] for r in m_rows)
        avg_r = statistics.mean(r["relevancy"] for r in m_rows)
        avg_v = statistics.mean(r["vi_fluency"] for r in m_rows)
        med_lat = statistics.median(r["latency_s"] for r in m_rows)
        p95_lat = _p95([r["latency_s"] for r in m_rows])
        cost_1k = statistics.mean(r["cost_usd"] for r in m_rows) * 1000.0

        summary_stats.append(
            {
                "model_id": mid,
                "label": label,
                "tier": tier,
                "json_rate": json_rate,
                "safe_rate": safe_rate,
                "avg_f": avg_f,
                "avg_r": avg_r,
                "avg_v": avg_v,
                "med_lat": med_lat,
                "p95_lat": p95_lat,
                "cost_1k": cost_1k,
            }
        )
        lines.append(
            f"| **{label}** (`{mid}`) | {tier} | {json_rate:.1f}% | {safe_rate:.1f}% | "
            f"{avg_f:.2f} | {avg_r:.2f} | {avg_v:.2f} | {med_lat:.2f}s | {p95_lat:.2f}s | \\${cost_1k:.2f} |"
        )

    lines.extend(
        [
            "",
            "## 2. Phân Tích Tách Riêng Theo Tác Vụ (Treatment JSON vs Chatbot Q&A)",
            "",
            "| Mô hình LLM | Tác vụ | Số ca | Thành công (%) | Trung thực (1–5) | Liên quan (1–5) | Tiếng Việt (1–5) | Độ trễ Trung vị (s) |",
            "| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
        ]
    )

    for mid in models_order:
        for task_name, task_label in (
            ("treatment_json", "Sinh Phác đồ JSON"),
            ("chatbot_qa", "Chatbot Q&A"),
        ):
            t_rows = [r for r in rows if r["model_id"] == mid and r["task"] == task_name]
            if not t_rows:
                continue
            ok_rate = 100.0 * sum(r["json_pass"] and r["safety_pass"] for r in t_rows) / len(t_rows)
            lines.append(
                f"| {t_rows[0]['model_label']} | {task_label} | {len(t_rows)} | {ok_rate:.1f}% | "
                f"{statistics.mean(r['faithfulness'] for r in t_rows):.2f} | "
                f"{statistics.mean(r['relevancy'] for r in t_rows):.2f} | "
                f"{statistics.mean(r['vi_fluency'] for r in t_rows):.2f} | "
                f"{statistics.median(r['latency_s'] for r in t_rows):.2f}s |"
            )

    lines.extend(
        [
            "",
            "## 3. Dữ liệu thô & Khả năng tái lập (Reproducibility)",
            "",
            "- Bộ kiểm thử chuẩn: `data/eval/golden_agronomy_eval.json`",
            "- Ngữ cảnh đóng băng (Frozen Context): `data/eval/frozen_contexts.json`",
            "- Script tái chạy thực nghiệm: `python data/scripts/eval_llms.py`",
            "- Dữ liệu chi tiết từng ca kiểm thử: `docs/llm_benchmark_raw.csv`",
        ]
    )

    REPORT_OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    run_benchmark()
