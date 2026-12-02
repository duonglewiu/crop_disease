"""
Danh sách nhãn lớp của mô hình SwinV2.

- Ưu tiên đọc file `classes.json` (xuất ra từ notebook huấn luyện) nằm cạnh file ONNX
  -> thay model mới (15 lớp, 38 lớp, ...) chỉ cần chép đè ONNX + classes.json, KHÔNG cần sửa code.
- Nếu không có classes.json -> dùng danh sách 15 lớp mặc định (bộ emmarex/plantdisease).
"""

import json
import re
from pathlib import Path
from typing import Dict, List, Optional

# 15 lớp mặc định (đúng thứ tự ImageFolder của bộ emmarex/plantdisease)
DEFAULT_15_CLASS_NAMES: List[str] = [
    "Pepper__bell___Bacterial_spot",
    "Pepper__bell___healthy",
    "Potato___Early_blight",
    "Potato___Late_blight",
    "Potato___healthy",
    "Tomato_Bacterial_spot",
    "Tomato_Early_blight",
    "Tomato_Late_blight",
    "Tomato_Leaf_Mold",
    "Tomato_Septoria_leaf_spot",
    "Tomato_Spider_mites_Two_spotted_spider_mite",
    "Tomato__Target_Spot",
    "Tomato__Tomato_YellowLeaf__Curl_Virus",
    "Tomato__Tomato_mosaic_virus",
    "Tomato_healthy",
]

# 38 lớp chuẩn (đúng thứ tự alphabet ImageFolder của bộ abdallahalidev/plantvillage-dataset)
DEFAULT_38_CLASS_NAMES: List[str] = [
    "Apple___Apple_scab",
    "Apple___Black_rot",
    "Apple___Cedar_apple_rust",
    "Apple___healthy",
    "Blueberry___healthy",
    "Cherry_(including_sour)___Powdery_mildew",
    "Cherry_(including_sour)___healthy",
    "Corn_(maize)___Cercospora_leaf_spot Gray_leaf_spot",
    "Corn_(maize)___Common_rust_",
    "Corn_(maize)___Northern_Leaf_Blight",
    "Corn_(maize)___healthy",
    "Grape___Black_rot",
    "Grape___Esca_(Black_Measles)",
    "Grape___Leaf_blight_(Isariopsis_Leaf_Spot)",
    "Grape___healthy",
    "Orange___Haunglongbing_(Citrus_greening)",
    "Peach___Bacterial_spot",
    "Peach___healthy",
    "Pepper,_bell___Bacterial_spot",
    "Pepper,_bell___healthy",
    "Potato___Early_blight",
    "Potato___Late_blight",
    "Potato___healthy",
    "Raspberry___healthy",
    "Soybean___healthy",
    "Squash___Powdery_mildew",
    "Strawberry___Leaf_scorch",
    "Strawberry___healthy",
    "Tomato___Bacterial_spot",
    "Tomato___Early_blight",
    "Tomato___Late_blight",
    "Tomato___Leaf_Mold",
    "Tomato___Septoria_leaf_spot",
    "Tomato___Spider_mites Two-spotted_spider_mite",
    "Tomato___Target_Spot",
    "Tomato___Tomato_Yellow_Leaf_Curl_Virus",
    "Tomato___Tomato_mosaic_virus",
    "Tomato___healthy",
]

# Tên cây chuẩn hóa (khớp CropFilter trên giao diện + crop_scope trong RAG)
KNOWN_CROPS = [
    "Apple", "Blueberry", "Cherry", "Corn", "Grape", "Orange", "Peach",
    "Pepper", "Potato", "Raspberry", "Soybean", "Squash", "Strawberry", "Tomato",
]

CROP_VI: Dict[str, str] = {
    "Apple": "táo", "Blueberry": "việt quất", "Cherry": "anh đào", "Corn": "ngô",
    "Grape": "nho", "Orange": "cam", "Peach": "đào", "Pepper": "ớt chuông",
    "Potato": "khoai tây", "Raspberry": "mâm xôi", "Soybean": "đậu nành",
    "Squash": "bí", "Strawberry": "dâu tây", "Tomato": "cà chua",
}

# Tên bệnh tiếng Việt, key = tên bệnh đã chuẩn hóa (chỉ giữ chữ + số, viết thường)
DISEASE_VI: Dict[str, str] = {
    "applescab": "Bệnh ghẻ táo (Apple Scab)",
    "blackrot": "Bệnh thối đen (Black Rot)",
    "cedarapplerust": "Bệnh gỉ sắt táo - tùng (Cedar Apple Rust)",
    "powderymildew": "Bệnh phấn trắng (Powdery Mildew)",
    "cercosporaleafspotgrayleafspot": "Bệnh đốm lá xám (Gray Leaf Spot)",
    "cercosporaleafspot": "Bệnh đốm lá xám (Gray Leaf Spot)",
    "commonrust": "Bệnh gỉ sắt (Common Rust)",
    "northernleafblight": "Bệnh cháy lá lớn (Northern Leaf Blight)",
    "escablackmeasles": "Bệnh sởi đen nho (Esca)",
    "esca": "Bệnh sởi đen nho (Esca)",
    "leafblightisariopsisleafspot": "Bệnh cháy lá nho (Isariopsis Leaf Spot)",
    "leafblight": "Bệnh cháy lá (Leaf Blight)",
    "haunglongbingcitrusgreening": "Bệnh vàng lá gân xanh (Citrus Greening / HLB)",
    "bacterialspot": "Bệnh đốm vi khuẩn (Bacterial Spot)",
    "earlyblight": "Bệnh đốm vòng (Early Blight)",
    "lateblight": "Bệnh mốc sương (Late Blight)",
    "leafscorch": "Bệnh cháy mép lá (Leaf Scorch)",
    "leafmold": "Bệnh mốc lá (Leaf Mold)",
    "septorialeafspot": "Bệnh đốm lá Septoria (Septoria Leaf Spot)",
    "spidermitestwospottedspidermite": "Nhện đỏ hai chấm (Two-spotted Spider Mite)",
    "targetspot": "Bệnh đốm đích (Target Spot)",
    "tomatoyellowleafcurlvirus": "Bệnh xoăn vàng lá (TYLCV)",
    "tomatomosaicvirus": "Bệnh khảm lá virus (Tomato Mosaic Virus)",
}


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def parse_label(label: str) -> Dict[str, str]:
    """
    Tách nhãn thư mục PlantVillage thành {label, crop, disease, vi}.
    Hỗ trợ cả 2 kiểu tên:
      - 38 lớp : 'Corn_(maize)___Common_rust_', 'Pepper,_bell___healthy'
      - 15 lớp : 'Tomato_Bacterial_spot', 'Tomato__Target_Spot'
    """
    if "___" in label:
        raw_crop, raw_disease = label.split("___", 1)
    else:
        raw_crop, _, raw_disease = label.partition("_")

    crop_token = re.split(r"[^A-Za-z]", raw_crop.strip("_"), maxsplit=1)[0]
    crop = next((c for c in KNOWN_CROPS if c.lower() == crop_token.lower()), crop_token.capitalize())

    disease = re.sub(r"_+", " ", raw_disease).strip(" _")
    is_healthy = disease.lower() == "healthy"
    disease = "Healthy" if is_healthy else disease

    crop_vi = CROP_VI.get(crop, crop)
    if is_healthy:
        vi = f"Lá {crop_vi} khỏe mạnh (Healthy)"
    else:
        base_vi = DISEASE_VI.get(_norm(disease))
        if base_vi:
            vi = base_vi if crop_vi.lower() in base_vi.lower() else f"{base_vi} trên {crop_vi}"
        else:
            vi = f"{disease} ({crop_vi})"

    return {"label": label, "crop": crop, "disease": disease, "vi": vi}


def load_class_list(model_dir: Path, num_outputs: Optional[int] = None) -> List[Dict[str, str]]:
    """
    Ưu tiên đọc `classes.json` (ở thư mục model hoặc thư mục gốc dự án).
    Nếu chưa có `classes.json`, tự động khớp bảng 38 lớp hoặc 15 lớp theo số chiều đầu ra của ONNX.
    """
    repo_root = Path(__file__).resolve().parents[3]
    for candidate in (model_dir / "classes.json", repo_root / "classes.json"):
        if candidate.exists():
            names = json.loads(candidate.read_text(encoding="utf-8"))
            if num_outputs is None or len(names) == num_outputs:
                return [parse_label(name) for name in names]

    if num_outputs == 38:
        return [parse_label(name) for name in DEFAULT_38_CLASS_NAMES]
    return [parse_label(name) for name in DEFAULT_15_CLASS_NAMES]
