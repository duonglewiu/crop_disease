import base64
import io
import os
import sqlite3
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
import onnxruntime as ort
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from PIL import Image

from app.core.auth import get_optional_current_user
from app.core.class_labels import load_class_list
from app.core.config import settings
from app.schemas.auth import UserProfile
from app.rag.chain import (
    generate_offline_treatment_plan,
    generate_treatment_plan,
    is_ollama_available,
)
from app.schemas.diagnose import (
    BlurAnalysisResult,
    ClassificationResult,
    DiagnoseE2EResponse,
    OfflineSQLiteTreatment,
    SegmentationResult,
    TopPrediction,
)
from app.schemas.rag import TreatmentRequest

router = APIRouter()

_swin_session: Optional[ort.InferenceSession] = None
_unet_session: Optional[ort.InferenceSession] = None
_swin_mtime: float = 0.0
_unet_mtime: float = 0.0


def _resolve_model_dir() -> Path:
    repo_root = Path(__file__).resolve().parents[4].parent
    candidates = [
        Path("/app/test"),
        repo_root / "test",
        repo_root / "ai_core" / "weights",
        Path.cwd() / "test",
        Path.cwd().parent / "test",
        Path.cwd() / "ai_core" / "weights",
        Path.cwd().parent / "ai_core" / "weights",
    ]
    for path in candidates:
        if (path / "swinv2_plantdisease.onnx").exists():
            return path
    return candidates[1]


def _resolve_sqlite_path() -> Path:
    import tempfile

    env_path = os.getenv("SQLITE_DB_PATH")
    if env_path and Path(env_path).exists():
        return Path(env_path)
    candidates = [
        Path("/app/data/sqlite/disease_treatments.db"),
        Path(__file__).resolve().parents[4].parent / "data" / "sqlite" / "disease_treatments.db",
        Path.cwd() / "data" / "sqlite" / "disease_treatments.db",
        Path.cwd().parent / "data" / "sqlite" / "disease_treatments.db",
        Path(tempfile.gettempdir()) / "disease_treatments.db",
    ]
    for path in candidates:
        if path.exists():
            return path

    # Tự động khởi tạo bản SQLite runtime từ default_treatments.sql nếu thành viên mới clone repo chưa chạy init_sqlite.py
    sql_candidates = [
        Path("/app/data/sqlite/default_treatments.sql"),
        Path(__file__).resolve().parents[4].parent / "data" / "sqlite" / "default_treatments.sql",
        Path.cwd() / "data" / "sqlite" / "default_treatments.sql",
        Path.cwd().parent / "data" / "sqlite" / "default_treatments.sql",
    ]
    for sql_path in sql_candidates:
        if sql_path.exists():
            runtime_db = Path(tempfile.gettempdir()) / "disease_treatments.db"
            conn = sqlite3.connect(str(runtime_db))
            try:
                conn.executescript(sql_path.read_text(encoding="utf-8"))
                conn.commit()
            finally:
                conn.close()
            return runtime_db

    return candidates[0]


def get_onnx_sessions() -> Tuple[ort.InferenceSession, ort.InferenceSession, Path]:
    """Nạp (và tự động reload nếu file ONNX mới được chép đè) 2 mô hình SwinV2 & U-Net."""
    global _swin_session, _unet_session, _swin_mtime, _unet_mtime
    model_dir = _resolve_model_dir()

    swin_path = model_dir / "swinv2_plantdisease.onnx"
    swin_data = model_dir / "swinv2_plantdisease.onnx.data"
    if not swin_path.exists() or not swin_data.exists():
        raise HTTPException(
            status_code=503,
            detail=(
                f"Chưa tìm thấy trọng số ONNX tại {model_dir}. "
                "Vui lòng tải swinv2_plantdisease.onnx(.data) và unet_plantdisease.onnx(.data) "
                "vào thư mục test/ theo hướng dẫn README."
            ),
        )
    sess_opts = ort.SessionOptions()
    sess_opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
    sess_opts.intra_op_num_threads = max(1, (os.cpu_count() or 4) // 2)

    cur_swin_mtime = swin_path.stat().st_mtime
    if _swin_session is None or cur_swin_mtime != _swin_mtime:
        _swin_session = ort.InferenceSession(
            str(swin_path), sess_options=sess_opts, providers=["CPUExecutionProvider"]
        )
        _swin_mtime = cur_swin_mtime

    unet_path = model_dir / "unet_plantdisease.onnx"
    unet_data = model_dir / "unet_plantdisease.onnx.data"
    if not unet_path.exists() or not unet_data.exists():
        raise HTTPException(
            status_code=503,
            detail=(
                f"Chưa tìm thấy trọng số U-Net ONNX tại {model_dir}. "
                "Vui lòng tải bộ model ONNX vào thư mục test/."
            ),
        )
    cur_unet_mtime = unet_path.stat().st_mtime
    if _unet_session is None or cur_unet_mtime != _unet_mtime:
        _unet_session = ort.InferenceSession(
            str(unet_path), sess_options=sess_opts, providers=["CPUExecutionProvider"]
        )
        _unet_mtime = cur_unet_mtime

    return _swin_session, _unet_session, model_dir


def compute_laplacian_variance(rgb_image: np.ndarray, threshold: float = 100.0) -> BlurAnalysisResult:
    """
    Tính phương sai toán tử Laplacian 3x3 trên ảnh xám.
    Kernel: [[0, 1, 0], [1, -4, 1], [0, 1, 0]]
    """
    gray = (
        0.299 * rgb_image[:, :, 0].astype(np.float32)
        + 0.587 * rgb_image[:, :, 1].astype(np.float32)
        + 0.114 * rgb_image[:, :, 2].astype(np.float32)
    )
    if gray.shape[0] < 3 or gray.shape[1] < 3:
        return BlurAnalysisResult(
            is_blurry=True,
            laplacian_variance=0.0,
            threshold=threshold,
            message="Kích thước ảnh quá nhỏ để phân tích độ nét.",
        )

    laplacian = (
        gray[:-2, 1:-1]
        + gray[2:, 1:-1]
        + gray[1:-1, :-2]
        + gray[1:-1, 2:]
        - 4.0 * gray[1:-1, 1:-1]
    )
    variance = float(np.var(laplacian))
    is_blurry = variance < threshold
    message = (
        f"Ảnh bị mờ hoặc rung tay (Phương sai Laplacian = {variance:.2f} < {threshold:.1f}). Vui lòng chụp lại rõ nét hơn!"
        if is_blurry
        else f"Độ sắc nét đạt chuẩn (Phương sai Laplacian = {variance:.2f} >= {threshold:.1f}). Đủ điều kiện suy luận AI."
    )
    return BlurAnalysisResult(
        is_blurry=is_blurry,
        laplacian_variance=round(variance, 2),
        threshold=threshold,
        message=message,
    )


def _preprocess_tensor(rgb_256: np.ndarray) -> np.ndarray:
    """Chuẩn hóa ImageNet (mean=[0.485, 0.456, 0.406], std=[0.229, 0.224, 0.225]) -> [1, 3, 256, 256] cho SwinV2."""
    img = rgb_256.astype(np.float32) / 255.0
    mean = np.array([0.485, 0.456, 0.406], dtype=np.float32)
    std = np.array([0.229, 0.224, 0.225], dtype=np.float32)
    img = (img - mean) / std
    chw = np.transpose(img, (2, 0, 1))
    return np.expand_dims(chw, axis=0).astype(np.float32)


def _preprocess_unet_tensor(rgb_256: np.ndarray) -> np.ndarray:
    """Chuẩn hóa [0, 1] -> [1, 3, 256, 256] khớp với lúc huấn luyện U-Net trong week1.ipynb."""
    img = rgb_256.astype(np.float32) / 255.0
    chw = np.transpose(img, (2, 0, 1))
    return np.expand_dims(chw, axis=0).astype(np.float32)


def _softmax(x: np.ndarray) -> np.ndarray:
    shifted = x - np.max(x)
    exp_x = np.exp(shifted)
    return exp_x / np.sum(exp_x)


def run_swin_classification_with_tta(
    swin_session: ort.InferenceSession,
    rgb_256: np.ndarray,
    model_dir: Path,
    crop_filter: Optional[str] = None,
) -> ClassificationResult:
    """
    Chạy Swin Transformer V2 với Test-Time Augmentation (Gốc + Lật ngang),
    tự động đọc danh sách lớp (classes.json / 38 lớp / 15 lớp) + User-Guided Crop Filtering.
    """
    t_orig = _preprocess_tensor(rgb_256)
    t_flip = _preprocess_tensor(np.fliplr(rgb_256).copy())
    batch_input = np.concatenate([t_orig, t_flip], axis=0)
    batch_logits = swin_session.run(None, {"input": batch_input})[0]
    avg_logits = (batch_logits[0] + batch_logits[1]) / 2.0

    onnx_classes = load_class_list(model_dir, num_outputs=len(avg_logits))

    normalized_filter = (crop_filter or "").strip()
    adjusted_logits = avg_logits.copy()

    if normalized_filter:
        matching_indices = [
            i for i, c in enumerate(onnx_classes)
            if c["crop"].lower() == normalized_filter.lower()
        ]
        if matching_indices:
            mask = np.full_like(adjusted_logits, -1e9)
            for idx in matching_indices:
                mask[idx] = adjusted_logits[idx]
            adjusted_logits = mask

    probs = _softmax(adjusted_logits)
    ranked = np.argsort(probs)[::-1]
    top_preds: List[TopPrediction] = []
    for idx in ranked[:3]:
        cls_info = onnx_classes[int(idx)]
        top_preds.append(
            TopPrediction(
                label=cls_info["label"],
                crop_name=cls_info["crop"],
                disease_name=cls_info["disease"],
                disease_vi=cls_info["vi"],
                confidence=round(float(probs[int(idx)]), 4),
            )
        )

    best = top_preds[0]
    return ClassificationResult(
        raw_label=best.label,
        crop_name=best.crop_name,
        disease_name=best.disease_name,
        disease_vi=best.disease_vi,
        confidence=best.confidence,
        tta_applied=True,
        user_crop_filter=normalized_filter or None,
        top_predictions=top_preds,
    )


def _rgb_to_opencv_hsv(rgb: np.ndarray) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Chuyển RGB [H, W, 3] sang hệ HSV chuẩn OpenCV (H: 0..179, S: 0..255, V: 0..255) bằng NumPy thuần."""
    arr = rgb.astype(np.float32) / 255.0
    r, g, b = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2]
    cmax = np.maximum(np.maximum(r, g), b)
    cmin = np.minimum(np.minimum(r, g), b)
    delta = cmax - cmin

    h = np.zeros_like(cmax, dtype=np.float32)
    nonzero = delta > 1e-6
    safe_delta = np.where(nonzero, delta, 1.0)

    r_max = nonzero & (cmax == r)
    g_max = nonzero & (cmax == g) & (~r_max)
    b_max = nonzero & (~r_max) & (~g_max)

    h[r_max] = (60.0 * ((g[r_max] - b[r_max]) / safe_delta[r_max])) % 360.0
    h[g_max] = 60.0 * ((b[g_max] - r[g_max]) / safe_delta[g_max] + 2.0)
    h[b_max] = 60.0 * ((r[b_max] - g[b_max]) / safe_delta[b_max] + 4.0)

    h_cv = np.round(h / 2.0).astype(np.uint8) % 180
    safe_cmax = np.where(cmax > 1e-6, cmax, 1.0)
    s_cv = np.where(cmax > 1e-6, np.round((delta / safe_cmax) * 255.0), 0.0).astype(np.uint8)
    v_cv = np.round(cmax * 255.0).astype(np.uint8)
    return h_cv, s_cv, v_cv


def _otsu_threshold(channel: np.ndarray) -> int:
    """Tính ngưỡng nhị phân Otsu tương đương cv2.threshold(..., THRESH_BINARY + THRESH_OTSU)."""
    hist = np.bincount(channel.ravel(), minlength=256).astype(np.float64)
    total = hist.sum()
    if total == 0:
        return 0
    bins = np.arange(256, dtype=np.float64)
    w0 = np.cumsum(hist)
    w1 = total - w0
    sum0 = np.cumsum(hist * bins)
    sum_total = sum0[-1]

    valid = (w0 > 0) & (w1 > 0)
    var_between = np.zeros(256, dtype=np.float64)
    m0 = np.where(valid, sum0 / np.where(valid, w0, 1.0), 0.0)
    m1 = np.where(valid, (sum_total - sum0) / np.where(valid, w1, 1.0), 0.0)
    var_between[valid] = w0[valid] * w1[valid] * ((m0[valid] - m1[valid]) ** 2)
    return int(np.argmax(var_between))


def _binary_dilate(mask: np.ndarray, ksize: int = 5) -> np.ndarray:
    pad = ksize // 2
    padded = np.pad(mask, pad, mode="constant", constant_values=False)
    windows = np.lib.stride_tricks.sliding_window_view(padded, (ksize, ksize))
    return windows.any(axis=(-2, -1))


def _binary_erode(mask: np.ndarray, ksize: int = 5) -> np.ndarray:
    pad = ksize // 2
    padded = np.pad(mask, pad, mode="constant", constant_values=True)
    windows = np.lib.stride_tricks.sliding_window_view(padded, (ksize, ksize))
    return windows.all(axis=(-2, -1))


def _extract_leaf_mask_hsv_otsu(rgb_256: np.ndarray) -> np.ndarray:
    """
    Thuật toán tách nền lá bằng HSV + Otsu + Morphology (CLOSE 7x7 -> OPEN 5x5):
    Giữ trọn cả mép vết bệnh nâu đỏ/xám ô-liu (H: 0..105, S >= 22) và loại sạch nền xám/trắng phòng chụp.
    """
    h, s, v = _rgb_to_opencv_hsv(rgb_256)
    otsu_t = _otsu_threshold(s)
    s_cut = max(22, min(otsu_t, 42))
    s_mask = s > s_cut
    h_mask = (h <= 105) & (s >= 22) & (v >= 18)
    leaf_mask = s_mask & h_mask

    leaf_mask = _binary_erode(_binary_dilate(leaf_mask, 7), 7)
    leaf_mask = _binary_dilate(_binary_erode(leaf_mask, 5), 5)
    return leaf_mask


def _box_blur_2d(arr: np.ndarray, ksize: int = 19) -> np.ndarray:
    """Làm mờ trung bình cục bộ (ksize x ksize) bằng NumPy sliding_window_view."""
    pad = ksize // 2
    padded = np.pad(arr.astype(np.float32), pad, mode="reflect")
    win = np.lib.stride_tricks.sliding_window_view(padded, (ksize, ksize))
    return win.mean(axis=(-2, -1))


def _segment_lesions_glare_safe(
    rgb_256: np.ndarray,
    leaf_mask: np.ndarray,
    unet_prob: np.ndarray,
) -> np.ndarray:
    """
    Bộ tách đốm bệnh chống lóa sáng trắng (Specular Glare Rejection + Local Black-Hat Spot Detector).
    """
    if int(np.sum(leaf_mask)) < 200:
        return np.zeros((256, 256), dtype=bool)

    _, s, v = _rgb_to_opencv_hsv(rgb_256)
    r = rgb_256[:, :, 0].astype(np.float32)
    g = rgb_256[:, :, 1].astype(np.float32)
    b = rgb_256[:, :, 2].astype(np.float32)
    v_f = v.astype(np.float32)
    s_f = s.astype(np.float32)

    med_v = float(np.median(v_f[leaf_mask]))
    med_b = float(np.median(b[leaf_mask]))

    is_glare = (
        (v_f > med_v * 1.04)
        & (b > med_b * 1.08)
        & ((s_f < 65.0) | (b >= g * 0.82))
    )

    leaf_interior = _binary_erode(leaf_mask, 5)
    local_v = _box_blur_2d(v_f, ksize=19)
    dark_contrast = local_v - v_f

    local_dark_spots = leaf_interior & (~is_glare) & (dark_contrast > 11.5) & (v_f < med_v * 0.95)
    necrotic_yellow_brown = (
        leaf_mask
        & (~is_glare)
        & (r > g * 0.95)
        & (r > b * 1.32)
        & (s_f >= 42.0)
    )
    unet_soft = leaf_mask & (~is_glare) & (unet_prob > 0.22) & ((dark_contrast > 6.0) | (r > g * 0.92))

    combined = local_dark_spots | necrotic_yellow_brown | unet_soft
    combined = _binary_dilate(_binary_erode(combined, 3), 3)
    return combined


def run_unet_segmentation(
    unet_session: ort.InferenceSession,
    rgb_256: np.ndarray,
    is_healthy_leaf: bool = False,
) -> SegmentationResult:
    """
    Chạy mô hình U-Net (`unet_plantdisease.onnx`) kết hợp tách nền HSV + Otsu + Morphology:
    - Lá khỏe mạnh: bỏ qua U-Net, trả về Severity = 0%.
    - Tự động tương thích cả U-Net EfficientNet-B0 mới (logits -> disease mask) lẫn U-Net pseudo-mask cũ.
    """
    if is_healthy_leaf:
        pil_orig = Image.fromarray(rgb_256)
        buf = io.BytesIO()
        pil_orig.save(buf, format="PNG")
        mask_b64 = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("utf-8")
        return SegmentationResult(
            severity_percentage=0.0,
            severity_level="Khỏe mạnh (0%)",
            lesion_pixels=0,
            total_pixels=256 * 256,
            mask_overlay_base64=mask_b64,
        )

    tensor = _preprocess_unet_tensor(rgb_256)
    raw_mask = unet_session.run(None, {"input": tensor})[0][0, 0]  # [256, 256]

    is_logits = float(np.min(raw_mask)) < 0.0 or float(np.max(raw_mask)) > 1.0
    if is_logits:
        unet_prob = 1.0 / (1.0 + np.exp(-np.clip(raw_mask, -10.0, 10.0)))
    else:
        unet_prob = np.clip(raw_mask, 0.0, 1.0)

    leaf_full_mask = _extract_leaf_mask_hsv_otsu(rgb_256)

    mask_mode = (settings.UNET_MASK_MODE or "auto").lower().strip()
    thresh = settings.UNET_THRESHOLD
    if mask_mode == "disease" or (mask_mode == "auto" and is_logits):
        unet_lesion = (leaf_full_mask & (unet_prob > thresh)) | (unet_prob > 0.70)
        leaf_full_mask = leaf_full_mask | unet_lesion
        if int(np.sum(unet_lesion)) >= 0.004 * max(int(np.sum(leaf_full_mask)), 1):
            actual_disease_mask = unet_lesion
        else:
            actual_disease_mask = unet_lesion | _segment_lesions_glare_safe(
                rgb_256, leaf_full_mask, unet_prob
            )
    else:
        healthy_mask = unet_prob > thresh
        actual_disease_mask = leaf_full_mask & (~healthy_mask)

    total_leaf_pixels = int(np.sum(leaf_full_mask))
    lesion_pixels = int(np.sum(actual_disease_mask))
    severity_pct = round((lesion_pixels / total_leaf_pixels) * 100.0, 2) if total_leaf_pixels > 0 else 0.0

    if severity_pct == 0.0:
        severity_level = "Khỏe mạnh (0%)"
    elif severity_pct < 15.0:
        severity_level = "Nhẹ (<15%)"
    elif severity_pct <= 40.0:
        severity_level = "Trung bình (15% - 40%)"
    else:
        severity_level = "Nghiêm trọng (>40%)"

    overlay = rgb_256.copy()
    if lesion_pixels > 0:
        overlay[actual_disease_mask, 0] = np.clip(
            0.3 * overlay[actual_disease_mask, 0] + 0.7 * 255, 0, 255
        ).astype(np.uint8)
        overlay[actual_disease_mask, 1] = np.clip(
            0.3 * overlay[actual_disease_mask, 1], 0, 255
        ).astype(np.uint8)
        overlay[actual_disease_mask, 2] = np.clip(
            0.3 * overlay[actual_disease_mask, 2], 0, 255
        ).astype(np.uint8)

    pil_overlay = Image.fromarray(overlay)
    buf = io.BytesIO()
    pil_overlay.save(buf, format="PNG")
    mask_b64 = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("utf-8")

    return SegmentationResult(
        severity_percentage=severity_pct,
        severity_level=severity_level,
        lesion_pixels=lesion_pixels,
        total_pixels=max(total_leaf_pixels, 1),
        mask_overlay_base64=mask_b64,
    )


def query_offline_sqlite(crop_name: str, disease_name: str, raw_label: str = "") -> OfflineSQLiteTreatment:
    """Truy vấn CSDL SQLite cục bộ (`disease_treatments.db`) 42 bản ghi cho chế độ Offline / Hybrid."""
    db_path = _resolve_sqlite_path()
    if not db_path.exists():
        return OfflineSQLiteTreatment(found=False)

    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    try:
        cur = conn.cursor()
        row = None
        # 1. Khớp trực tiếp theo raw_label (VD: Tomato___Tomato_Yellow_Leaf_Curl_Virus)
        if raw_label:
            cur.execute(
                "SELECT * FROM DiseaseTreatments WHERE LOWER(disease_name) = LOWER(?) LIMIT 1",
                (raw_label,),
            )
            row = cur.fetchone()
        # 2. Tìm kiếm linh hoạt theo crop_name và disease_name (hỗ trợ nhãn có ngoặc như Esca (Black Measles))
        if not row:
            base_disease = disease_name.split("(")[0].strip()
            first_two = "_".join(base_disease.replace("-", " ").split()[:2])
            search_pattern = f"%{first_two}%"
            cur.execute(
                """
                SELECT * FROM DiseaseTreatments
                WHERE LOWER(crop_name) = LOWER(?)
                  AND (LOWER(disease_name) = LOWER(?) OR disease_name LIKE ?)
                LIMIT 1
                """,
                (crop_name, disease_name, search_pattern),
            )
            row = cur.fetchone()
        # 3. Fallback bản ghi Healthy chung nếu là lá khỏe mạnh
        if not row and disease_name.lower() == "healthy":
            cur.execute("SELECT * FROM DiseaseTreatments WHERE LOWER(disease_name) = 'healthy' LIMIT 1")
            row = cur.fetchone()
        if not row:
            return OfflineSQLiteTreatment(found=False)

        row_keys = set(row.keys())
        return OfflineSQLiteTreatment(
            found=True,
            crop_name=row["crop_name"],
            disease_name=row["disease_name"],
            disease_vi=row["vietnamese_name"],
            severity_threshold=row["severity_threshold"] if "severity_threshold" in row_keys else 15.0,
            chemical_treatment=row["chemical_treatment"] if "chemical_treatment" in row_keys else None,
            biological_treatment=row["biological_treatment"] if "biological_treatment" in row_keys else None,
            preventive_measures=row["preventive_measures"] if "preventive_measures" in row_keys else None,
            pre_harvest_interval_days=row["pre_harvest_interval_days"] if "pre_harvest_interval_days" in row_keys else None,
        )
    finally:
        conn.close()


@router.post("/diagnose", response_model=DiagnoseE2EResponse, tags=["Edge AI End-to-End"])
def diagnose_leaf_image(
    file: UploadFile = File(..., description="Ảnh chụp lá cây (.jpg, .png, .webp)"),
    crop_filter: str = Form("", description="Loài cây do người dùng chọn (User-Guided Filtering), ví dụ: Potato, Tomato, Apple, Corn, Grape"),
    network_mode: str = Form("hybrid", description="Chế độ định tuyến: hybrid | online | offline"),
    blur_threshold: float = Form(100.0, description="Ngưỡng phương sai Laplacian tối thiểu để chấp nhận ảnh"),
    user_notes: str = Form("", description="Ghi chú điều kiện canh tác/thời tiết cho hệ thống RAG"),
    force_analyze: bool = Form(False, description="Bỏ qua chặn ảnh mờ nếu người dùng vẫn muốn ép suy luận"),
    skip_rag: bool = Form(False, description="True = chỉ chạy Vision ONNX + SQLite Offline (~2s) để Frontend hiển thị 2 pha và tự tải RAG nền"),
    current_user: Optional[UserProfile] = Depends(get_optional_current_user),
):
    """
    Endpoint End-to-End (10 bước) nhận ảnh lá cây từ người dùng:
    1. Đọc & giải mã ảnh RGB
    2. Kiểm tra độ mờ bằng phương sai Laplacian (từ chối nếu < blur_threshold)
    3. Áp dụng bộ lọc loài cây (User-Guided Filtering)
    4. Suy luận Swin Transformer V2 38 lớp (ONNX + TTA)
    5. Suy luận U-Net EfficientNet-B0 tính % mức độ bệnh (Severity %) & sinh ảnh Mask Overlay
    6. Định tuyến 3 tầng: Online Dual-Collection RAG (theo Workspace ID) -> Offline Ollama SLM -> SQLite 42 bản ghi
    """
    t0 = time.perf_counter()
    raw_bytes = file.file.read()
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="File ảnh tải lên rỗng.")

    try:
        pil_img = Image.open(io.BytesIO(raw_bytes)).convert("RGB")
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Không thể đọc định dạng ảnh: {exc}")

    rgb_full = np.array(pil_img, dtype=np.uint8)

    # Bước 2: Kiểm tra độ mờ Laplacian Variance
    is_force = force_analyze if isinstance(force_analyze, bool) else bool(getattr(force_analyze, "default", False))
    blur_result = compute_laplacian_variance(rgb_full, threshold=blur_threshold)
    if blur_result.is_blurry and not is_force:
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        return DiagnoseE2EResponse(
            status="rejected_blurry",
            workflow_steps_completed=2,
            inference_time_ms=elapsed_ms,
            network_mode_requested=network_mode,
            active_treatment_source="Rejected at Step 2 (Laplacian Blur Filter)",
            blur_check=blur_result,
        )

    # Bước 3-5: Resize 256x256 & chạy 2 mô hình ONNX (SwinV2 38 lớp + U-Net EfficientNet-B0)
    rgb_256 = np.array(pil_img.resize((256, 256), Image.Resampling.BILINEAR), dtype=np.uint8)
    swin_sess, unet_sess, model_dir = get_onnx_sessions()

    classification = run_swin_classification_with_tta(
        swin_session=swin_sess,
        rgb_256=rgb_256,
        model_dir=model_dir,
        crop_filter=crop_filter,
    )
    is_healthy = classification.disease_name.lower() == "healthy"
    segmentation = run_unet_segmentation(
        unet_session=unet_sess,
        rgb_256=rgb_256,
        is_healthy_leaf=is_healthy,
    )

    # Bước 6-9: Bộ định tuyến 3 tầng thích ứng:
    #   Tầng 1: Cloud OpenRouter Dual-Collection RAG (Core + Workspace User Docs)
    #   Tầng 2: Local Edge SLM Ollama (qwen2.5:1.5b) neo trên SQLite 42 bản ghi (Offline / Fallback)
    #   Tầng 3: Static SQLite Database thuần (khi không có mạng lẫn chưa bật Ollama)
    mode = (network_mode or "hybrid").lower().strip()
    offline_data = query_offline_sqlite(
        classification.crop_name,
        classification.disease_name,
        raw_label=classification.raw_label,
    )
    online_rag_data = None
    active_source = "Offline SQLite Database (disease_treatments.db)"

    rag_req = TreatmentRequest(
        crop_name=classification.crop_name,
        disease_name=classification.disease_name,
        severity_percentage=segmentation.severity_percentage,
        user_notes=user_notes or "Chẩn đoán trực tiếp từ ảnh lá cây qua luồng End-to-End",
    )

    is_skip_rag = skip_rag if isinstance(skip_rag, bool) else bool(getattr(skip_rag, "default", False))

    if not is_skip_rag and mode in ("hybrid", "online"):
        try:
            owner_id = current_user.id if current_user else None
            online_rag_data = generate_treatment_plan(
                rag_req, workspace_id=owner_id
            )
            active_source = "Online FastAPI RAG + ChromaDB Vectorstore"
        except Exception as exc:
            print(f"[Diagnose RAG Fallback] Lỗi gọi RAG Online, chuyển sang tầng dự phòng: {exc}", flush=True)
            if mode == "online":
                active_source = "Fallback Offline (Online RAG Error)"

    # Tầng 2: Khi chọn chế độ Offline hoặc Cloud RAG mất kết nối -> Local Ollama SLM + SQLite
    if not is_skip_rag and online_rag_data is None and offline_data.found and is_ollama_available():
        try:
            sqlite_dict = {
                "crop_name": offline_data.crop_name,
                "disease_name": offline_data.disease_name,
                "vietnamese_name": offline_data.disease_vi,
                "pathogen_type": "Healthy" if is_healthy else "Pathogen",
                "pre_harvest_interval_days": offline_data.pre_harvest_interval_days or 0,
                "immediate_actions": (
                    f"Xử lý theo mức độ tổn thương {segmentation.severity_percentage:.1f}% "
                    f"({segmentation.severity_level})."
                ),
                "chemical_treatment": offline_data.chemical_treatment or "",
                "biological_treatment": offline_data.biological_treatment or "",
                "preventive_measures": offline_data.preventive_measures or "",
            }
            online_rag_data = generate_offline_treatment_plan(rag_req, sqlite_dict)
            active_source = f"Offline Local SLM (Ollama {settings.OLLAMA_MODEL} + SQLite)"
        except Exception as exc:
            print(f"[Offline Ollama Warning] Fallback về SQLite tĩnh: {exc}", flush=True)

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return DiagnoseE2EResponse(
        status="success",
        workflow_steps_completed=10,
        inference_time_ms=elapsed_ms,
        network_mode_requested=mode,
        active_treatment_source=active_source,
        blur_check=blur_result,
        classification=classification,
        segmentation=segmentation,
        offline_treatment=offline_data,
        online_rag_treatment=online_rag_data,
    )
