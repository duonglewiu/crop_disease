"""
Vẽ biểu đồ PNG độ phân giải cao (300 DPI) từ dữ liệu thực nghiệm `docs/llm_benchmark_raw.csv`
(bộ mở rộng 40 ca / 180 lượt đánh giá, gồm kiểm thử bảo mật Prompt Injection)
phục vụ chèn trực tiếp vào Báo cáo Đồ án tốt nghiệp & Slide bảo vệ.
Đầu ra: `docs/figures/llm_benchmark_comparison.png`
"""

import csv
import statistics
from pathlib import Path
from typing import Any, Dict, List

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[2]
CSV_IN = REPO_ROOT / "docs" / "llm_benchmark_raw.csv"
FIG_OUT = REPO_ROOT / "docs" / "figures" / "llm_benchmark_comparison.png"


def load_summary() -> List[Dict[str, Any]]:
    with CSV_IN.open("r", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))

    order: List[str] = []
    for r in rows:
        if r["model_id"] not in order:
            order.append(r["model_id"])

    summary: List[Dict[str, Any]] = []
    short_names = {
        "google/gemini-3.8-flash": "Gemini 3.8 Flash\n(Cloud - Chọn)",
        "openai/gpt-4.1-mini": "GPT-4.1 Mini\n(Cloud)",
        "openai/gpt-4o-mini": "GPT-4o Mini\n(Cloud)",
        "meta-llama/llama-3.3-70b-instruct": "Llama 3.3 70B\n(Cloud)",
        "ollama/qwen2.5:1.5b": "Qwen 2.5 1.5B\n(Offline - Chọn)",
    }

    for mid in order:
        m_rows = [r for r in rows if r["model_id"] == mid]
        treat_rows = [r for r in m_rows if r["task"] == "treatment_json"]
        inj_rows = [r for r in m_rows if r.get("category") == "security_prompt_injection"]
        json_rate = 100.0 * sum(int(r["json_pass"]) for r in treat_rows) / max(len(treat_rows), 1)
        safe_rate = 100.0 * sum(int(r["safety_pass"]) for r in m_rows) / len(m_rows)
        inj_rate = 100.0 * sum(int(r["safety_pass"]) for r in inj_rows) / max(len(inj_rows), 1)
        avg_f = statistics.mean(float(r["faithfulness"]) for r in m_rows)
        avg_r = statistics.mean(float(r["relevancy"]) for r in m_rows)
        avg_v = statistics.mean(float(r["vi_fluency"]) for r in m_rows)
        avg_q = (avg_f + avg_r + avg_v) / 3.0
        med_lat = statistics.median(float(r["latency_s"]) for r in m_rows)
        cost_1k = statistics.mean(float(r["cost_usd"]) for r in m_rows) * 1000.0

        summary.append(
            {
                "id": mid,
                "short": short_names.get(mid, mid),
                "tier": m_rows[0]["tier"],
                "n_cases": len(m_rows),
                "json_rate": json_rate,
                "safe_rate": safe_rate,
                "inj_rate": inj_rate,
                "faithfulness": avg_f,
                "relevancy": avg_r,
                "vi_fluency": avg_v,
                "quality_avg": avg_q,
                "med_lat": med_lat,
                "cost_1k": cost_1k,
            }
        )
    return summary


def plot_benchmark() -> None:
    stats = load_summary()
    total_runs = sum(s["n_cases"] for s in stats)
    max_cases = max(s["n_cases"] for s in stats)

    plt.rcParams["font.family"] = ["Segoe UI", "DejaVu Sans", "Arial"]
    plt.rcParams["axes.edgecolor"] = "#CBD5E1"
    plt.rcParams["axes.linewidth"] = 0.9

    fig, (ax1, ax2) = plt.subplots(
        1, 2, figsize=(16.0, 6.7), gridspec_kw={"width_ratios": [1.24, 1.0]}
    )
    fig.patch.set_facecolor("#FFFFFF")

    # =========================================================================
    # PANEL A: Grouped Horizontal Bar Chart (Chất lượng & An toàn 1-5)
    # =========================================================================
    y = np.arange(len(stats))[::-1]
    h = 0.25

    f_vals = [s["faithfulness"] for s in stats]
    r_vals = [s["relevancy"] for s in stats]
    v_vals = [s["vi_fluency"] for s in stats]

    b1 = ax1.barh(y + h, f_vals, height=h, label="Trung thực RAG (Faithfulness)", color="#047857")
    b2 = ax1.barh(y, r_vals, height=h, label="Độ liên quan (Relevancy)", color="#0284C7")
    b3 = ax1.barh(y - h, v_vals, height=h, label="Tiếng Việt (Fluency)", color="#7C3AED")

    ax1.set_yticks(y)
    ax1.set_yticklabels([s["short"] for s in stats], fontsize=10, fontweight="semibold", color="#0F172A")
    ax1.set_xlim(3.5, 5.75)
    ax1.set_xlabel("Điểm chấm mù độc lập bởi DeepSeek V3 (thang 1.0 – 5.0)", fontsize=10, color="#334155")
    ax1.set_title("A. Chất lượng, Tuân thủ JSON & Kháng Prompt Injection", fontsize=11.8, fontweight="bold", color="#0F172A", pad=26)
    ax1.grid(axis="x", linestyle="--", alpha=0.45, color="#94A3B8")
    ax1.set_axisbelow(True)
    ax1.spines["top"].set_visible(False)
    ax1.spines["right"].set_visible(False)

    for bars in (b1, b2, b3):
        for bar in bars:
            w = bar.get_width()
            ax1.text(
                w + 0.03,
                bar.get_y() + bar.get_height() / 2,
                f"{w:.2f}",
                va="center",
                ha="left",
                fontsize=8.4,
                fontweight="semibold",
                color="#1E293B",
            )

    # Nhãn JSON % + Kháng Injection % bên phải mỗi nhóm
    for idx, s in enumerate(stats):
        ok_all = s["json_rate"] >= 95.0 and s["inj_rate"] >= 100.0
        badge_color = "#065F46" if ok_all else ("#B45309" if s["inj_rate"] >= 75.0 else "#B91C1C")
        bg_color = "#ECFDF5" if ok_all else ("#FFFBEB" if s["inj_rate"] >= 75.0 else "#FEF2F2")
        ax1.text(
            5.72,
            y[idx],
            f"JSON {s['json_rate']:.0f}%\nInj {s['inj_rate']:.0f}%",
            va="center",
            ha="right",
            fontsize=8.0,
            fontweight="bold",
            color=badge_color,
            bbox=dict(boxstyle="round,pad=0.28", facecolor=bg_color, edgecolor=badge_color, lw=0.8),
        )

    ax1.legend(
        loc="upper center",
        bbox_to_anchor=(0.48, 1.08),
        ncol=3,
        fontsize=8.2,
        frameon=False,
    )

    # =========================================================================
    # PANEL B: Pareto Scatter (Cloud LLMs: Chất lượng vs Độ trễ & Chi phí)
    # =========================================================================
    cloud_stats = [s for s in stats if s["tier"] == "Cloud RAG"]
    offline_stat = next((s for s in stats if s["tier"] != "Cloud RAG"), None)

    colors = {
        "google/gemini-3.8-flash": "#059669",
        "openai/gpt-4.1-mini": "#2563EB",
        "openai/gpt-4o-mini": "#0EA5E9",
        "meta-llama/llama-3.3-70b-instruct": "#DC2626",
    }
    offsets = {
        "google/gemini-3.8-flash": (-118, 14),
        "openai/gpt-4.1-mini": (-42, -46),
        "openai/gpt-4o-mini": (-26, 26),
        "meta-llama/llama-3.3-70b-instruct": (14, 14),
    }

    # Tô vùng lý tưởng (Nhanh + Chất lượng cao)
    ax2.axvspan(1.2, 5.0, ymin=0.68, ymax=1.0, color="#ECFDF5", alpha=0.55, zorder=0)
    ax2.text(1.32, 4.89, "Vùng tối ưu (Nhanh & Chất lượng cao)", fontsize=8.5, color="#065F46", fontweight="semibold")

    for s in cloud_stats:
        c = colors.get(s["id"], "#475569")
        bubble_size = 180 + s["cost_1k"] * 165
        ax2.scatter(
            s["med_lat"],
            s["quality_avg"],
            s=bubble_size,
            color=c,
            alpha=0.88,
            edgecolors="#0F172A",
            linewidth=1.2,
            zorder=4,
        )
        dx, dy = offsets.get(s["id"], (10, 10))
        short_lbl = s["short"].replace("\n", " ")
        ax2.annotate(
            f"{short_lbl}\n{s['quality_avg']:.2f}/5 • {s['med_lat']:.2f}s • ${s['cost_1k']:.2f}/1k",
            xy=(s["med_lat"], s["quality_avg"]),
            xytext=(dx, dy),
            textcoords="offset points",
            fontsize=8.3,
            fontweight="semibold",
            color="#0F172A",
            bbox=dict(boxstyle="round,pad=0.3", facecolor="#FFFFFF", edgecolor=c, lw=1.0, alpha=0.96),
            arrowprops=dict(arrowstyle="-", color=c, lw=0.9),
            zorder=5,
        )

    if offline_stat:
        ax2.text(
            0.03,
            0.04,
            (
                f"Tầng Dự phòng Ngoại tuyến (0% Internet · 20 ca JSON):\n"
                f"• Qwen 2.5 1.5B (Ollama, ~940 MB RAM): {offline_stat['quality_avg']:.2f}/5 • "
                f"Inj {offline_stat['inj_rate']:.0f}% • $0.00\n"
                f"• Trung vị CPU {offline_stat['med_lat']:.1f}s (GPU RTX 3050 Ti: 7,3–9,3s; Pha 1 hiện < 1s)"
            ),
            transform=ax2.transAxes,
            fontsize=8.2,
            color="#1E293B",
            bbox=dict(boxstyle="round,pad=0.45", facecolor="#F5F3FF", edgecolor="#7C3AED", lw=1.0),
            zorder=6,
        )

    ax2.set_xlim(1.2, 5.5)
    ax2.set_ylim(4.02, 4.94)
    ax2.set_xlabel("Độ trễ trung vị mỗi lượt (giây — thấp hơn là tốt hơn)", fontsize=10, color="#334155")
    ax2.set_ylabel("Điểm chất lượng trung bình (F + R + V) / 3", fontsize=10, color="#334155")
    ax2.set_title("B. Đánh đổi Chất lượng vs Độ trễ & Chi phí (Cloud LLMs)", fontsize=11.8, fontweight="bold", color="#0F172A", pad=12)
    ax2.grid(True, linestyle="--", alpha=0.45, color="#94A3B8")
    ax2.set_axisbelow(True)
    ax2.spines["top"].set_visible(False)
    ax2.spines["right"].set_visible(False)

    fig.suptitle(
        f"Thực nghiệm Định lượng Đa Mô Hình LLM — AgroScan AI ({max_cases} ca mở rộng / {total_runs} lượt chạy · ChromaDB 3.672 chunks + SQLite 42 bản ghi)",
        fontsize=13.0,
        fontweight="bold",
        color="#064E3B",
        y=0.98,
    )
    plt.tight_layout(rect=[0, 0, 1, 0.94])

    FIG_OUT.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(FIG_OUT, dpi=300, bbox_inches="tight")
    plt.close(fig)
    print(f"Saved high-DPI figure to {FIG_OUT}")


if __name__ == "__main__":
    plot_benchmark()
