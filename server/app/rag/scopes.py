"""
Chuẩn hóa phân vùng loài cây (`crop_scope`) cho 14 cây PlantVillage + vùng dùng chung (`general`).
"""

from typing import List, Optional

_CROP_SCOPE_ALIASES = {
    "general": "general",
    "chung": "general",
    "shared": "general",
    "common": "general",
    "healthy": "general",
    "potato": "potato",
    "khoai_tay": "potato",
    "khoai tay": "potato",
    "tomato": "tomato",
    "ca_chua": "tomato",
    "ca chua": "tomato",
    "corn": "corn",
    "maize": "corn",
    "ngo": "corn",
    "bap": "corn",
    "grape": "grape",
    "nho": "grape",
    "apple": "apple",
    "tao": "apple",
    "pepper": "pepper",
    "peppers": "pepper",
    "ot": "pepper",
    "ot_chuong": "pepper",
    "blueberry": "blueberry",
    "viet_quat": "blueberry",
    "cherry": "cherry",
    "anh_dao": "cherry",
    "orange": "orange",
    "citrus": "orange",
    "cam": "orange",
    "co_mui": "orange",
    "peach": "peach",
    "dao": "peach",
    "raspberry": "raspberry",
    "caneberries": "raspberry",
    "mam_xoi": "raspberry",
    "soybean": "soybean",
    "dau_tuong": "soybean",
    "dau_nanh": "soybean",
    "squash": "squash",
    "cucurbits": "squash",
    "bau_bi": "squash",
    "strawberry": "strawberry",
    "dau_tay": "strawberry",
}


def normalize_crop_scope(raw_crop: Optional[str]) -> Optional[str]:
    """Chuẩn hóa tên thư mục, nhãn PlantVillage (`Tomato___Late_blight`) hoặc tên tiếng Việt về `crop_scope`."""
    if not raw_crop:
        return None
    cleaned = raw_crop.strip().lower().replace("-", "_")
    if "___" in cleaned:
        cleaned = cleaned.split("___")[0]
    return _CROP_SCOPE_ALIASES.get(cleaned, cleaned if cleaned else None)


def resolve_allowed_scopes(crop_filter: Optional[str]) -> Optional[List[str]]:
    """Trả về `[scope, 'general']` nếu có lọc loài cây, hoặc `None` nếu tìm trên toàn kho."""
    scope = normalize_crop_scope(crop_filter)
    if scope and scope != "general":
        return list(dict.fromkeys([scope, "general"]))
    return None
