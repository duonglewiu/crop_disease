"""
Script tự động thu thập tài liệu Bệnh hại cây trồng Quốc tế (Chuẩn Học thuật & IPM):
1. UC IPM – University of California Agriculture & Natural Resources (13/14 cây PlantVillage + General):
   - Tự động ánh xạ cây gom nhóm theo họ:
     * orange    -> citrus
     * raspberry -> caneberries
     * squash    -> cucurbits
     * pepper    -> peppers
   - CHỈ LỌC NHÁNH "Plant Diseases" / "Diseases" (loại bỏ hoàn toàn Insects, Mites, Nematodes, Weeds).
2. Crop Protection Network – CPN Encyclopedia (Bổ sung riêng cho Đậu tương - `soybean`):
   - Tự động quét sitemap CPN kết hợp danh mục bệnh hại đậu tương chuẩn (Frogeye leaf spot, Septoria brown spot,
     Soybean rust, Cercospora leaf blight, Bacterial blight, Bacterial pustule, Downy mildew, Target spot...).
3. Chuẩn hóa sang Markdown (ATX Headings + bảng hoạt chất) kèm YAML Frontmatter đầy đủ:
   - `crop_scope`, `pest_type: "disease"`, `region`, `source_url`, `source_provider`, `citation`, `regulatory_note`
   - Lưu trực tiếp vào `data/knowledge_base/<crop_scope>/` để LangChain + ChromaDB index tự động.

Cách chạy:
  # Chạy thử nhanh (giới hạn 2 bệnh/cây trên cà chua và đậu tương):
  python data/scripts/crawl_international_ipm.py --crops tomato soybean --max-diseases-per-crop 2

  # Thu thập toàn bộ 14 cây PlantVillage + vùng general:
  python data/scripts/crawl_international_ipm.py
"""

from __future__ import annotations

import argparse
import re
import sys
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Set, Tuple
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup, Tag
from markdownify import markdownify as md

USER_AGENT = (
    "AgroScanAI-AcademicRAGBot/1.0 "
    "(Educational Agricultural Thesis Research; Polite Rate-Limited Crawler)"
)

REGULATORY_NOTE_VI = (
    "Tài liệu học thuật quốc tế (Hoa Kỳ): Khai thác triệu chứng, sinh học mầm bệnh, "
    "ngưỡng giám sát, biện pháp canh tác/sinh học (IPM) và nhóm hoạt chất gốc (FRAC). "
    "Liều lượng thương phẩm và thời gian cách ly (PHI) cần đối chiếu Danh mục thuốc BVTV "
    "được phép sử dụng tại Việt Nam của Cục Bảo vệ Thực vật."
)


@dataclass(frozen=True)
class CropUCIPMConfig:
    crop_scope: str
    uc_slug: str
    display_name: str


# 13/14 cây trong tập PlantVillage có mặt trên UC IPM
UC_IPM_PLANTVILLAGE_CROPS: Dict[str, CropUCIPMConfig] = {
    "apple": CropUCIPMConfig("apple", "apple", "Apple (Táo)"),
    "blueberry": CropUCIPMConfig("blueberry", "blueberry", "Blueberry (Việt quất)"),
    "cherry": CropUCIPMConfig("cherry", "cherry", "Cherry (Anh đào)"),
    "corn": CropUCIPMConfig("corn", "corn", "Corn (Ngô / Bắp)"),
    "grape": CropUCIPMConfig("grape", "grape", "Grape (Nho)"),
    "orange": CropUCIPMConfig("orange", "citrus", "Citrus / Orange (Cam - Họ Có múi)"),
    "peach": CropUCIPMConfig("peach", "peach", "Peach (Đào)"),
    "pepper": CropUCIPMConfig("pepper", "peppers", "Peppers (Ớt chuông / Ớt)"),
    "potato": CropUCIPMConfig("potato", "potato", "Potato (Khoai tây)"),
    "raspberry": CropUCIPMConfig(
        "raspberry", "caneberries", "Caneberries / Raspberry (Mâm xôi)"
    ),
    "squash": CropUCIPMConfig("squash", "cucurbits", "Cucurbits / Squash (Bí - Họ Bầu bí)"),
    "strawberry": CropUCIPMConfig("strawberry", "strawberry", "Strawberry (Dâu tây)"),
    "tomato": CropUCIPMConfig("tomato", "tomato", "Tomato (Cà chua)"),
}

# Danh sách cây mở rộng tùy chọn phục vụ Chatbot diện rộng tại Việt Nam
UC_IPM_EXTENDED_CROPS: Dict[str, CropUCIPMConfig] = {
    "rice": CropUCIPMConfig("rice", "rice", "Rice (Lúa)"),
    "avocado": CropUCIPMConfig("avocado", "avocado", "Avocado (Bơ)"),
    "onion_garlic": CropUCIPMConfig("onion_garlic", "onion-and-garlic", "Onion & Garlic (Hành / Tỏi)"),
    "eggplant": CropUCIPMConfig("eggplant", "eggplant", "Eggplant (Cà tím)"),
    "carrot": CropUCIPMConfig("carrot", "carrot", "Carrot (Cà rốt)"),
    "lettuce": CropUCIPMConfig("lettuce", "lettuce", "Lettuce (Xà lách)"),
    "cole_crops": CropUCIPMConfig("cole_crops", "cole-crops", "Cole Crops (Bắp cải / Súp lơ)"),
}

# Tài liệu chuyên đề dùng chung trên UC IPM nạp vào phân vùng `general/`
UC_IPM_GENERAL_PAGES: List[Tuple[str, str, str]] = [
    (
        "uc_ipm_bordeaux_mixture",
        "Bordeaux Mixture — Copper Fungicide & Bactericide Guide",
        "https://ipm.ucanr.edu/PMG/PESTNOTES/pn7481.html",
    ),
    (
        "uc_ipm_powdery_mildew_general",
        "Powdery Mildew on Vegetables & Crops — General IPM & Fungicide Guide",
        "https://ipm.ucanr.edu/PMG/PESTNOTES/pn7406.html",
    ),
]

# Danh sách hạt giống bệnh hại Đậu tương (Soybean) trên Crop Protection Network (CPN)
CPN_CURATED_SOYBEAN_SLUGS: List[str] = [
    "frogeye-leaf-spot-of-soybean",
    "septoria-brown-spot-of-soybean",
    "cercospora-leaf-blight-of-soybean",
    "soybean-rust",
    "target-spot-of-soybean",
    "bacterial-blight-of-soybean",
    "bacterial-pustule-of-soybean",
    "downy-mildew-of-soybean",
    "anthracnose-of-soybean",
    "powdery-mildew-of-soybean",
    "rhizoctonia-aerial-blight-of-soybean",
    "white-mold-of-soybean",
    "sudden-death-syndrome-of-soybean",
    "pod-and-stem-blight-of-soybean",
    "stem-canker-of-soybean",
    "charcoal-rot-of-soybean",
    "phytophthora-root-and-stem-rot-of-soybean",
]

# Danh sách hạt giống bệnh hại Việt quất (Blueberry) trên PNW Plant Disease Management Handbook (OSU/WSU/UI)
# Vì trang UC IPM Blueberry chỉ có mục Invertebrates (không có nhánh Plant Diseases)
PNW_BLUEBERRY_DISEASE_SLUGS: List[str] = [
    "blueberry-vaccinium-corymbosum-mummy-berry",
    "blueberry-vaccinium-corymbosum-botrytis-blight",
    "blueberry-vaccinium-corymbosum-bacterial-canker",
    "blueberry-vaccinium-corymbosum-alternaria-fruit-rot",
    "blueberry-vaccinium-corymbosum-anthracnose-fruit-rot",
    "blueberry-vaccinium-corymbosum-godronia-canker",
    "blueberry-vaccinium-corymbosum-phytophthora-root-rot",
    "blueberry-vaccinium-corymbosum-powdery-mildew",
    "blueberry-vaccinium-corymbosum-septoria-leaf-spot",
    "blueberry-vaccinium-corymbosum-twig-blight",
    "blueberry-vaccinium-corymbosum-scorch",
    "blueberry-vaccinium-corymbosum-shock",
    "blueberry-vaccinium-corymbosum-crown-gall",
    "blueberry-vaccinium-corymbosum-armillaria-root-rot",
]

CPN_NON_DISEASE_KEYWORDS: Tuple[str, ...] = (
    "aphid",
    "beetle",
    "stink-bug",
    "spider-mite",
    "mite",
    "looper",
    "caterpillar",
    "thrips",
    "maggot",
    "borer",
    "earworm",
    "armyworm",
    "cutworm",
    "grasshopper",
    "slug",
    "nematode",
    "weed",
    "waterhemp",
    "amaranth",
    "marestail",
    "herbicide",
    "injury",
    "deficiency",
    "hail",
)


def create_http_session() -> requests.Session:
    session = requests.Session()
    session.headers.update(
        {
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9,vi;q=0.8",
        }
    )
    return session


def safe_slug(text: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_-]+", "-", text.strip().lower()).strip("-")
    return cleaned or "article"


def yaml_escape(val: str) -> str:
    return val.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ").strip()


def build_frontmatter(meta: Dict[str, str]) -> str:
    lines = ["---"]
    for key, value in meta.items():
        if value is not None:
            lines.append(f'{key}: "{yaml_escape(str(value))}"')
    lines.append("---")
    return "\n".join(lines)


def clean_html_container(container: Tag) -> Tag:
    """Loại bỏ menu điều hướng, breadcrumb, nút in/chia sẻ và script thừa trước khi convert Markdown."""
    noisy_selectors = [
        "script",
        "style",
        "noscript",
        "nav",
        "aside",
        "footer",
        "form",
        "button",
        "svg",
        "iframe",
        ".breadcrumb",
        ".breadcrumbs",
        ".pagination",
        ".pager",
        ".share",
        ".social-share",
        ".print-button",
        ".back-to-top",
        "#toc",
    ]
    for selector in noisy_selectors:
        for el in container.select(selector):
            el.decompose()
    return container


def html_to_clean_markdown(container: Tag) -> str:
    clean_html_container(container)
    raw_md = md(
        str(container),
        heading_style="ATX",
        bullets="-",
        strip=["img"],
    )
    # Làm sạch khoảng trắng thừa & dòng trống liên tiếp
    lines = [line.rstrip() for line in raw_md.splitlines()]
    text = "\n".join(lines)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return text


def fetch_html(session: requests.Session, url: str, timeout: int = 25) -> Optional[str]:
    try:
        resp = session.get(url, timeout=timeout)
        if resp.status_code == 403 or resp.status_code == 429:
            print(f"  [!] Máy chủ từ chối/giới hạn tốc độ ({resp.status_code}) tại {url}. Tạm dừng an toàn.")
            return None
        if resp.status_code != 200:
            print(f"  [!] HTTP {resp.status_code} khi tải {url}")
            return None
        resp.encoding = resp.apparent_encoding or "utf-8"
        return resp.text
    except requests.RequestException as exc:
        print(f"  [!] Lỗi kết nối tới {url}: {exc}")
        return None


# ==============================================================================
# 1. THU THẬP UC IPM (CHỈ LỌC MỤC PLANT DISEASES)
# ==============================================================================


def extract_uc_ipm_disease_links(index_html: str, index_url: str, uc_slug: str) -> List[Tuple[str, str]]:
    """
    Trích xuất CHÍNH XÁC danh sách link thuộc tất cả các khối `Plant Diseases` / `Diseases` trên UC IPM.
    Hỗ trợ đồng thời cả 2 kiểu bố cục DOM của UC IPM:
      1. Bố cục cổ điển: Các khối dịch hại phân tách bằng thẻ `<h2>` cùng cấp trong `<main>` (tomato, potato, citrus...).
      2. Bố cục lưới Bootstrap 2 cột (corn, grape, peppers):
         `<div class="row"><div class="col-md-3"><h3>Plant Diseases...</h3></div><div class="col-md-9">...links...</div></div>`
         (hỗ trợ cả các trang có 2 khối như Grape: `Plant Diseases—General Information` & `Plant Diseases—Management`).
    """
    soup = BeautifulSoup(index_html, "lxml")
    main = soup.select_one("main") or soup.body
    if not main:
        return []

    disease_headings: List[Tag] = []
    for heading in main.find_all(["h2", "h3"]):
        h_text = heading.get_text(" ", strip=True).lower()
        if (
            "disease" in h_text
            and "insect" not in h_text
            and "invertebrate" not in h_text
            and "weed" not in h_text
            and "nematode" not in h_text
        ):
            disease_headings.append(heading)

    if not disease_headings:
        return []

    candidate_containers: List[Tag] = []
    for heading in disease_headings:
        local_blocks: List[Tag] = []
        for sib in heading.find_next_siblings():
            if isinstance(sib, Tag):
                if sib.name in ("h2", "h3") and sib.name <= heading.name:
                    break
                local_blocks.append(sib)

        # Kiểm tra bố cục Bootstrap 2 cột (heading nằm trong col-md-3, link nằm ở col-md-9 anh em của thẻ cha)
        has_links_in_local = any(b.find("a", href=True) for b in local_blocks)
        if not has_links_in_local and heading.parent and isinstance(heading.parent, Tag):
            parent_next = heading.parent.find_next_sibling()
            if isinstance(parent_next, Tag) and parent_next.find("a", href=True):
                local_blocks = [parent_next]
            elif heading.parent.name in ("section", "div") and heading.parent.find("a", href=True):
                local_blocks = [heading.parent]

        candidate_containers.extend(local_blocks)

    expected_prefix = f"/agriculture/{uc_slug.strip('/')}/"
    seen_urls: Set[str] = set()
    results: List[Tuple[str, str]] = []

    for block in candidate_containers:
        for a_tag in block.find_all("a", href=True):
            href = a_tag["href"].strip()
            if not href or href.startswith("#") or href.startswith("mailto:"):
                continue
            full_url = urljoin(index_url, href).split("#")[0]
            parsed = urlparse(full_url)
            if parsed.netloc and "ipm.ucanr.edu" not in parsed.netloc:
                continue
            if not parsed.path.startswith(expected_prefix):
                continue
            sub_path = parsed.path[len(expected_prefix) :].strip("/")
            if not sub_path:
                continue
            if full_url in seen_urls:
                continue
            seen_urls.add(full_url)
            title = a_tag.get_text(" ", strip=True) or sub_path.replace("-", " ").title()
            results.append((title, full_url))

    return results


def crawl_uc_ipm_crop(
    session: requests.Session,
    cfg: CropUCIPMConfig,
    output_root: Path,
    max_diseases: int = 0,
    delay: float = 0.8,
    skip_existing: bool = True,
) -> int:
    index_url = f"https://ipm.ucanr.edu/agriculture/{cfg.uc_slug}/"
    print(f"\n[UC IPM] Đang quét danh mục bệnh của {cfg.display_name} -> {index_url}")
    index_html = fetch_html(session, index_url)
    if not index_html:
        return 0

    disease_links = extract_uc_ipm_disease_links(index_html, index_url, cfg.uc_slug)
    print(f"  -> Tìm thấy {len(disease_links)} bệnh hại trong nhánh 'Plant Diseases' (đã lọc bỏ sâu/nhện/cỏ dại).")

    if max_diseases > 0:
        disease_links = disease_links[:max_diseases]
        print(f"  -> Giới hạn tải thử nghiệm: {len(disease_links)} trang bệnh.")

    crop_dir = output_root / cfg.crop_scope
    crop_dir.mkdir(parents=True, exist_ok=True)

    saved_count = 0
    for idx, (disease_title, disease_url) in enumerate(disease_links, 1):
        parsed_slug = urlparse(disease_url).path.rstrip("/").split("/")[-1]
        out_file = crop_dir / f"uc_ipm_{safe_slug(parsed_slug)}.md"

        if skip_existing and out_file.exists() and out_file.stat().st_size > 400:
            print(f"  [{idx}/{len(disease_links)}] Bỏ qua (đã tồn tại): {out_file.name}")
            saved_count += 1
            continue

        time.sleep(delay)
        page_html = fetch_html(session, disease_url)
        if not page_html:
            continue

        soup = BeautifulSoup(page_html, "lxml")
        h1_el = soup.select_one("main h1") or soup.find("h1")
        clean_title = h1_el.get_text(" ", strip=True) if h1_el else disease_title
        main_el = soup.select_one("main") or soup.select_one("article") or soup.body
        if not main_el:
            continue

        body_md = html_to_clean_markdown(main_el)
        if len(body_md) < 150:
            print(f"  [!] Nội dung quá ngắn ({len(body_md)} ký tự), bỏ qua: {disease_url}")
            continue

        # Đảm bảo cấu trúc Heading chuẩn cho MarkdownHeaderTextSplitter của LangChain
        if not body_md.startswith("# "):
            body_md = f"# {cfg.display_name} — {clean_title}\n\n## {cfg.display_name}\n\n### {clean_title}\n\n{body_md}"
        else:
            body_md = (
                f"# {cfg.display_name} — {clean_title}\n\n"
                f"## {cfg.display_name}\n\n"
                f"### {clean_title}\n\n"
                + re.sub(r"^#\s+[^\n]+\n*", "", body_md, count=1)
            )

        frontmatter = build_frontmatter(
            {
                "title": f"{cfg.display_name} - {clean_title}",
                "crop_scope": cfg.crop_scope,
                "pest_type": "disease",
                "disease_name": clean_title,
                "region": "US-CA",
                "language": "en",
                "source_provider": "UC IPM (University of California ANR)",
                "source_url": disease_url,
                "citation": (
                    f"UC Statewide IPM Program. Pest Management Guidelines: {cfg.uc_slug.title()} "
                    f"({clean_title}). University of California Agriculture and Natural Resources (UC Regents)."
                ),
                "regulatory_note": REGULATORY_NOTE_VI,
            }
        )

        final_md = (
            f"{frontmatter}\n\n"
            f"> **Nguồn học thuật:** [{clean_title} — UC IPM]({disease_url})  \n"
            f"> **Lưu ý pháp lý BVTV:** {REGULATORY_NOTE_VI}\n\n"
            f"{body_md}\n"
        )
        out_file.write_text(final_md, encoding="utf-8")
        saved_count += 1
        print(f"  [{idx}/{len(disease_links)}] Đã lưu: {cfg.crop_scope}/{out_file.name} ({len(final_md):,} chars)")

    return saved_count


def crawl_uc_ipm_general(
    session: requests.Session,
    output_root: Path,
    delay: float = 0.8,
    skip_existing: bool = True,
) -> int:
    general_dir = output_root / "general"
    general_dir.mkdir(parents=True, exist_ok=True)

    seen_urls: Set[str] = set()
    saved = 0
    for slug_name, title, url in UC_IPM_GENERAL_PAGES:
        if url in seen_urls:
            continue
        seen_urls.add(url)

        out_file = general_dir / f"{slug_name}.md"
        if skip_existing and out_file.exists() and out_file.stat().st_size > 400:
            saved += 1
            continue

        time.sleep(delay)
        html = fetch_html(session, url)
        if not html:
            continue
        soup = BeautifulSoup(html, "lxml")
        main_el = soup.select_one("main") or soup.select_one("#content") or soup.body
        if not main_el:
            continue
        body_md = html_to_clean_markdown(main_el)
        if len(body_md) < 150:
            continue

        frontmatter = build_frontmatter(
            {
                "title": title,
                "crop_scope": "general",
                "pest_type": "disease",
                "region": "US-CA",
                "language": "en",
                "source_provider": "UC IPM (University of California ANR)",
                "source_url": url,
                "citation": f"UC Statewide IPM Program. {title}. University of California ANR (UC Regents).",
                "regulatory_note": REGULATORY_NOTE_VI,
            }
        )
        final_md = (
            f"{frontmatter}\n\n"
            f"# {title}\n\n"
            f"## Nguyên tắc BVTV & Thuốc trừ nấm chung (General)\n\n"
            f"> **Nguồn học thuật:** [{title}]({url})\n\n"
            f"{body_md}\n"
        )
        out_file.write_text(final_md, encoding="utf-8")
        saved += 1
        print(f"  [UC IPM General] Đã lưu: general/{out_file.name} ({len(final_md):,} chars)")
    return saved


# ==============================================================================
# 2. THU THẬP CROP PROTECTION NETWORK (CPN) CHO ĐẬU TƯƠNG (SOYBEAN)
# ==============================================================================


def discover_cpn_soybean_urls(session: requests.Session) -> List[str]:
    """Kết hợp quét Sitemap CPN và danh sách hạt giống các bệnh hại Đậu tương phổ biến."""
    discovered: List[str] = [
        f"https://cropprotectionnetwork.org/encyclopedia/{slug}"
        for slug in CPN_CURATED_SOYBEAN_SLUGS
    ]
    seen: Set[str] = set(discovered)

    sitemap_url = "https://cropprotectionnetwork.org/sitemap.xml"
    xml_text = fetch_html(session, sitemap_url, timeout=15)
    if xml_text and "<" in xml_text:
        try:
            root = ET.fromstring(xml_text)
            locs = [el.text.strip() for el in root.iter() if el.tag.endswith("loc") and el.text]
            # Nếu là sitemap index, quét thêm các sub-sitemap chứa encyclopedia
            sub_sitemaps = [u for u in locs if u.endswith(".xml") and ("encyclopedia" in u or "sitemap" in u)]
            for sub_url in sub_sitemaps[:4]:
                sub_xml = fetch_html(session, sub_url, timeout=15)
                if sub_xml and "<" in sub_xml:
                    sub_root = ET.fromstring(sub_xml)
                    locs.extend(
                        el.text.strip()
                        for el in sub_root.iter()
                        if el.tag.endswith("loc") and el.text
                    )

            for loc in locs:
                if "/encyclopedia/" not in loc or "soybean" not in loc.lower():
                    continue
                slug_part = loc.rstrip("/").split("/")[-1].lower()
                if any(bad in slug_part for bad in CPN_NON_DISEASE_KEYWORDS):
                    continue
                if loc not in seen:
                    seen.add(loc)
                    discovered.append(loc)
        except ET.ParseError:
            pass

    return discovered


def crawl_cpn_soybean(
    session: requests.Session,
    output_root: Path,
    max_diseases: int = 0,
    delay: float = 0.8,
    skip_existing: bool = True,
) -> int:
    print("\n[CPN] Đang thu thập tài liệu bệnh hại Đậu tương (Soybean) trên Crop Protection Network...")
    urls = discover_cpn_soybean_urls(session)
    print(f"  -> Tổng số bài viết bệnh hại Đậu tương phát hiện: {len(urls)}")

    if max_diseases > 0:
        urls = urls[:max_diseases]
        print(f"  -> Giới hạn tải thử nghiệm: {len(urls)} trang bệnh.")

    soybean_dir = output_root / "soybean"
    soybean_dir.mkdir(parents=True, exist_ok=True)

    saved_count = 0
    for idx, url in enumerate(urls, 1):
        slug = urlparse(url).path.rstrip("/").split("/")[-1]
        out_file = soybean_dir / f"cpn_{safe_slug(slug)}.md"

        if skip_existing and out_file.exists() and out_file.stat().st_size > 400:
            print(f"  [{idx}/{len(urls)}] Bỏ qua (đã tồn tại): {out_file.name}")
            saved_count += 1
            continue

        time.sleep(delay)
        html = fetch_html(session, url)
        if not html:
            continue

        soup = BeautifulSoup(html, "lxml")
        h1_el = soup.select_one("main h1") or soup.find("h1")
        clean_title = (
            h1_el.get_text(" ", strip=True)
            if h1_el
            else slug.replace("-", " ").title()
        )
        main_el = soup.select_one("main") or soup.select_one("article") or soup.body
        if not main_el:
            continue

        body_md = html_to_clean_markdown(main_el)
        if len(body_md) < 200:
            print(f"  [!] Nội dung quá ngắn ({len(body_md)} ký tự), bỏ qua: {url}")
            continue

        body_md = (
            f"# Soybean (Đậu tương) — {clean_title}\n\n"
            f"## Soybean (Đậu tương)\n\n"
            f"### {clean_title}\n\n"
            + re.sub(r"^#\s+[^\n]+\n*", "", body_md, count=1)
        )

        frontmatter = build_frontmatter(
            {
                "title": f"Soybean - {clean_title}",
                "crop_scope": "soybean",
                "pest_type": "disease",
                "disease_name": clean_title,
                "region": "US-Extension",
                "language": "en",
                "source_provider": "Crop Protection Network (Land-Grant Universities IPM)",
                "source_url": url,
                "citation": (
                    f"Crop Protection Network (CPN). Encyclopedia of Crop Diseases: {clean_title}. "
                    f"Multi-State Land-Grant University Extension."
                ),
                "regulatory_note": REGULATORY_NOTE_VI,
            }
        )

        final_md = (
            f"{frontmatter}\n\n"
            f"> **Nguồn học thuật:** [{clean_title} — Crop Protection Network]({url})  \n"
            f"> **Lưu ý pháp lý BVTV:** {REGULATORY_NOTE_VI}\n\n"
            f"{body_md}\n"
        )
        out_file.write_text(final_md, encoding="utf-8")
        saved_count += 1
        print(f"  [{idx}/{len(urls)}] Đã lưu: soybean/{out_file.name} ({len(final_md):,} chars)")

    return saved_count


# ==============================================================================
# 3. THU THẬP PNW PLANT DISEASE HANDBOOK (OSU/WSU/UI) CHO VIỆT QUẤT (BLUEBERRY)
# ==============================================================================


def crawl_pnw_blueberry(
    session: requests.Session,
    output_root: Path,
    max_diseases: int = 0,
    delay: float = 0.8,
    skip_existing: bool = True,
) -> int:
    print(
        "\n[PNW Handbook] UC IPM Blueberry không có nhánh Plant Diseases -> "
        "Tự động thu thập từ Pacific Northwest Plant Disease Management Handbook (OSU/WSU/UI)..."
    )
    urls = [
        f"https://pnwhandbooks.org/plantdisease/host-disease/{slug}"
        for slug in PNW_BLUEBERRY_DISEASE_SLUGS
    ]
    if max_diseases > 0:
        urls = urls[:max_diseases]

    blueberry_dir = output_root / "blueberry"
    blueberry_dir.mkdir(parents=True, exist_ok=True)

    saved_count = 0
    for idx, url in enumerate(urls, 1):
        slug = urlparse(url).path.rstrip("/").split("/")[-1]
        short_slug = slug.replace("blueberry-vaccinium-corymbosum-", "")
        out_file = blueberry_dir / f"pnw_{safe_slug(short_slug)}.md"

        if skip_existing and out_file.exists() and out_file.stat().st_size > 400:
            print(f"  [{idx}/{len(urls)}] Bỏ qua (đã tồn tại): {out_file.name}")
            saved_count += 1
            continue

        time.sleep(delay)
        html = fetch_html(session, url)
        if not html:
            continue

        soup = BeautifulSoup(html, "lxml")
        h1_el = soup.select_one("h1")
        clean_title = (
            h1_el.get_text(" ", strip=True)
            if h1_el
            else short_slug.replace("-", " ").title()
        )
        main_el = (
            soup.select_one("article")
            or soup.select_one(".region-content")
            or soup.select_one("main")
            or soup.body
        )
        if not main_el:
            continue

        body_md = html_to_clean_markdown(main_el)
        if len(body_md) < 200:
            continue

        body_md = (
            f"# Blueberry (Việt quất) — {clean_title}\n\n"
            f"## Blueberry (Việt quất)\n\n"
            f"### {clean_title}\n\n"
            + re.sub(r"^#\s+[^\n]+\n*", "", body_md, count=1)
        )

        frontmatter = build_frontmatter(
            {
                "title": f"Blueberry - {clean_title}",
                "crop_scope": "blueberry",
                "pest_type": "disease",
                "disease_name": clean_title,
                "region": "US-PNW",
                "language": "en",
                "source_provider": "PNW Plant Disease Management Handbook (OSU / WSU / UI Extension)",
                "source_url": url,
                "citation": (
                    f"Pacific Northwest Plant Disease Management Handbook. {clean_title}. "
                    f"Oregon State University, Washington State University, and University of Idaho Extension."
                ),
                "regulatory_note": REGULATORY_NOTE_VI,
            }
        )

        final_md = (
            f"{frontmatter}\n\n"
            f"> **Nguồn học thuật:** [{clean_title} — PNW Plant Disease Handbook]({url})  \n"
            f"> **Lưu ý pháp lý BVTV:** {REGULATORY_NOTE_VI}\n\n"
            f"{body_md}\n"
        )
        out_file.write_text(final_md, encoding="utf-8")
        saved_count += 1
        print(f"  [{idx}/{len(urls)}] Đã lưu: blueberry/{out_file.name} ({len(final_md):,} chars)")

    return saved_count


# ==============================================================================
# CLI ENTRYPOINT
# ==============================================================================


def parse_args(argv: Optional[Iterable[str]] = None) -> argparse.Namespace:
    default_kb_dir = Path(__file__).resolve().parents[1] / "knowledge_base"
    parser = argparse.ArgumentParser(
        description="Thu thập tự động tài liệu bệnh hại cây trồng từ UC IPM (13 cây) & Crop Protection Network (Đậu tương)."
    )
    parser.add_argument(
        "--crops",
        nargs="*",
        default=None,
        help=(
            "Danh sách crop_scope muốn tải (vd: tomato potato soybean general). "
            "Mặc định tải đủ 14 cây PlantVillage + general."
        ),
    )
    parser.add_argument(
        "--include-extended",
        action="store_true",
        help="Bổ sung thêm nhóm cây mở rộng trên UC IPM (rice, avocado, onion_garlic, eggplant, carrot, lettuce, cole_crops).",
    )
    parser.add_argument(
        "--max-diseases-per-crop",
        type=int,
        default=0,
        help="Giới hạn số bài bệnh tối đa mỗi cây (0 = không giới hạn, dùng 2-3 khi test nhanh).",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=0.8,
        help="Thời gian nghỉ lịch sự giữa các HTTP request (giây, mặc định: 0.8s).",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Ghi đè lại các file .md đã tải trước đó.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=default_kb_dir,
        help=f"Thư mục đích chứa phân vùng tri thức (mặc định: {default_kb_dir}).",
    )
    return parser.parse_args(list(argv) if argv is not None else None)


def main() -> int:
    args = parse_args()
    output_root: Path = args.output_dir.resolve()
    output_root.mkdir(parents=True, exist_ok=True)

    available_uc_crops: Dict[str, CropUCIPMConfig] = dict(UC_IPM_PLANTVILLAGE_CROPS)
    if args.include_extended:
        available_uc_crops.update(UC_IPM_EXTENDED_CROPS)

    if args.crops:
        requested = [c.strip().lower() for c in args.crops if c.strip()]
        # Hỗ trợ cả trường hợp người dùng truyền thêm cây mở rộng trực tiếp qua --crops (vd: --crops rice)
        for req in requested:
            if req in UC_IPM_EXTENDED_CROPS and req not in available_uc_crops:
                available_uc_crops[req] = UC_IPM_EXTENDED_CROPS[req]
    else:
        requested = list(available_uc_crops.keys()) + ["soybean", "general"]

    session = create_http_session()
    skip_existing = not args.overwrite
    total_saved = 0

    print("=" * 78)
    print(" CRAWLER TRI THỨC BỆNH CÂY QUỐC TẾ (UC IPM DISEASES + CPN SOYBEAN)")
    print(f" Thư mục đích: {output_root}")
    print(f" Danh sách phân vùng xử lý: {requested}")
    print("=" * 78)

    if "general" in requested:
        total_saved += crawl_uc_ipm_general(
            session=session,
            output_root=output_root,
            delay=args.delay,
            skip_existing=skip_existing,
        )

    for scope in requested:
        if scope in ("general", "soybean"):
            continue
        if scope not in available_uc_crops:
            print(f"\n[!] Bỏ qua phân vùng không xác định: '{scope}'")
            continue
        uc_saved = crawl_uc_ipm_crop(
            session=session,
            cfg=available_uc_crops[scope],
            output_root=output_root,
            max_diseases=args.max_diseases_per_crop,
            delay=args.delay,
            skip_existing=skip_existing,
        )
        total_saved += uc_saved
        if scope == "blueberry" and uc_saved == 0:
            total_saved += crawl_pnw_blueberry(
                session=session,
                output_root=output_root,
                max_diseases=args.max_diseases_per_crop,
                delay=args.delay,
                skip_existing=skip_existing,
            )

    if "soybean" in requested:
        total_saved += crawl_cpn_soybean(
            session=session,
            output_root=output_root,
            max_diseases=args.max_diseases_per_crop,
            delay=args.delay,
            skip_existing=skip_existing,
        )

    print("\n" + "=" * 78)
    print(f" HOÀN TẤT: Đã sẵn sàng {total_saved} tài liệu bệnh cây (.md) tại {output_root}")
    print(" Tiếp theo: Chạy `curl -X POST http://localhost:8000/api/v1/rag/ingest` để nạp vào ChromaDB.")
    print("=" * 78)
    return 0


if __name__ == "__main__":
    sys.exit(main())
