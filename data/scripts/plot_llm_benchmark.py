"""
Vẽ biểu đồ PNG độ phân giải cao (300 DPI) từ dữ liệu thực nghiệm `docs/llm_benchmark_raw.csv`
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
        json_rate = 100.0 * sum(int(r["json_pass"]) for r in treat_rows) / max(len(treat_rows), 1)
        safe_rate = 100.0 * sum(int(r["safety_pass"]) for r in m_rows) / len(m_rows)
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
                "json_rate": json_rate,
                "safe_rate": safe_rate,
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
    plt.rcParams["font.family"] = ["Segoe UI", "DejaVu Sans", "Arial"]
    plt.rcParams["axes.edgecolor"] = "#CBD5E1"
    plt.rcParams["axes.linewidth"] = 0.9

    fig, (ax1, ax2) = plt.subplots(
        1, 2, figsize=(15.5, 6.4), gridspec_kw={"width_ratios": [1.18, 1.0]}
    )
    fig.patch.set_facecolor("#FFFFFF")

    # =========================================================================
    # PANEL A: Grouped Horizontal Bar Chart (Chất lượng định lượng 1-5)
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
    ax1.set_xlim(3.4, 5.42)
    ax1.set_xlabel("Điểm chấm độc lập bởi DeepSeek V3 (thang 1.0 – 5.0)", fontsize=10, color="#334155")
    ax1.set_title("A. So sánh Chất lượng & Tuân thủ Cấu trúc JSON", fontsize=12, fontweight="bold", color="#0F172A", pad=26)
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
                fontsize=8.5,
                fontweight="semibold",
                color="#1E293B",
            )

    # Nhãn JSON Pass % bên phải mỗi nhóm
    for idx, s in enumerate(stats):
        badge_color = "#065F46" if s["json_rate"] >= 100.0 else "#B91C1C"
        bg_color = "#ECFDF5" if s["json_rate"] >= 100.0 else "#FEF2F2"
        ax1.text(
            5.39,
            y[idx],
            f"JSON {s['json_rate']:.0f}%",
            va="center",
            ha="right",
            fontsize=8.2,
            fontweight="bold",
            color=badge_color,
            bbox=dict(boxstyle="round,pad=0.25", facecolor=bg_color, edgecolor=badge_color, lw=0.7),
        )

    ax1.legend(
        loc="upper center",
        bbox_to_anchor=(0.5, 1.08),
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
        "google/gemini-3.8-flash": (-15, 16),
        "openai/gpt-4.1-mini": (-25, -36),
        "openai/gpt-4o-mini": (12, -8),
        "meta-llama/llama-3.3-70b-instruct": (12, 8),
    }

    # Tô vùng lý tưởng (Nhanh + Chất lượng cao)
    ax2.axvspan(2.5, 5.5, ymin=0.62, ymax=1.0, color="#ECFDF5", alpha=0.55, zorder=0)
    ax2.text(2.62, 4.96, "Vùng tối ưu (Nhanh & Chất lượng cao)", fontsize=8.5, color="#065F46", fontweight="semibold")

    for s in cloud_stats:
        c = colors.get(s["id"], "#475569")
        # Kích thước bong bóng tỷ lệ với chi phí/1.000 lượt
        bubble_size = 180 + s["cost_1k"] * 170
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
            fontsize=8.5,
            fontweight="semibold",
            color="#0F172A",
            bbox=dict(boxstyle="round,pad=0.3", facecolor="#FFFFFF", edgecolor=c, lw=1.0, alpha=0.95),
            arrowprops=dict(arrowstyle="-", color=c, lw=0.9),
            zorder=5,
        )

    # Callout box cho tầng Offline Edge SLM (Ollama)
    if offline_stat:
        ax2.text(
            0.03,
            0.05,
            (
                f"Tầng Dự phòng Ngoại tuyến (0% Internet):\n"
                f"• Qwen 2.5 1.5B (Ollama, 940 MB RAM): {offline_stat['quality_avg']:.2f}/5 • "
                f"JSON {offline_stat['json_rate']:.0f}% • $0.00\n"
                f"• Độ trễ CPU {offline_stat['med_lat']:.1f}s (chạy nền ở Pha 2, UI hiện ảnh sau ~2s)"
            ),
            transform=ax2.transAxes,
            fontsize=8.3,
            color="#1E293B",
            bbox=dict(boxstyle="round,pad=0.45", facecolor="#F5F3FF", edgecolor="#7C3AED", lw=1.0),
            zorder=6,
        )

    ax2.set_xlim(2.5, 6.8)
    ax2.set_ylim(4.28, 5.02)
    ax2.set_xlabel("Độ trễ trung vị mỗi lượt (giây — thấp hơn là tốt hơn)", fontsize=10, color="#334155")
    ax2.set_ylabel("Điểm chất lượng trung bình (F + R + V) / 3", fontsize=10, color="#334155")
    ax2.set_title("B. Đánh đổi Chất lượng vs Độ trễ & Chi phí (Cloud LLMs)", fontsize=12, fontweight="bold", color="#0F172A", pad=12)
    ax2.grid(True, linestyle="--", alpha=0.45, color="#94A3B8")
    ax2.set_axisbelow(True)
    ax2.spines["top"].set_visible(False)
    ax2.spines["right"].set_visible(False)

    fig.suptitle(
        "Thực nghiệm Định lượng Đa Mô Hình LLM cho Hệ thống AgroScan AI (ChromaDB 3.672 chunks + SQLite 42 bản ghi)",
        fontsize=13.5,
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
