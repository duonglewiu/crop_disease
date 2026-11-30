"""
Pipeline Tự động Tìm kiếm – Tải về – Chuyển đổi PDF hàng loạt bằng IBM Docling
dành cho Nguồn Khuyến nông Quốc gia, Viện Khoa học Nông nghiệp (VAAS), Viện BVTV (PPRI) & Cục BVTV:

Tính năng chính:
1. Chế độ `seeds`: Tải bộ tài liệu PDF chính thống đã kiểm chứng (Khuyến nông Quốc gia, VAAS, Cục BVTV/CropLife).
2. Chế độ `search`: Dùng `ddgs` tự động dò tìm tài liệu `.pdf` (và trích xuất file đính kèm `.pdf` nằm trong trang bài viết)
   từ các cổng `.gov.vn` / `.org.vn` uy tín theo từng loại cây (`tomato`, `potato`, `pepper`, `corn`, `soybean`, `orange`...)
   và vùng dùng chung (`general` - Danh mục thuốc BVTV, nguyên tắc 4 đúng, thời gian cách ly PHI).
3. Chế độ `local`: Quét toàn bộ file `.pdf` người dùng tải thủ công bỏ vào `data/raw_pdfs/<crop_scope>/`.
4. Bộ chuyển đổi AI `Docling` (`DocumentConverter`):
   - Bảo toàn cấu trúc bảng hoạt chất – liều lượng – thời gian cách ly (PHI) sang bảng Markdown (`do_table_structure=True`).
   - Tự động nhận diện PDF điện tử siêu tốc và tự động bật OCR (`do_ocr=True`) dự phòng khi gặp PDF bản scan ảnh.
   - Đính kèm YAML Frontmatter (`crop_scope`, `pest_type: "disease"`, `region: "VN"`, `source_url`, `original_pdf`)
     và xuất thẳng sang `data/knowledge_base/<crop_scope>/*.md` (giữ PDF thô tách biệt ở `data/raw_pdfs/` để tránh index trùng).

Cách chạy:
  # Chạy bộ PDF hạt giống chính thống (nhanh & ổn định nhất):
  python data/scripts/crawl_vn_pdfs_docling.py --mode seeds

  # Tự động tìm kiếm thêm PDF trên cổng Khuyến nông / VAAS / Cục BVTV cho cà chua & đậu tương:
  python data/scripts/crawl_vn_pdfs_docling.py --mode search --crops tomato soybean general --max-results 3

  # Chuyển đổi hàng loạt toàn bộ PDF bạn tự tải bỏ vào data/raw_pdfs/:
  python data/scripts/crawl_vn_pdfs_docling.py --mode local
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import unicodedata
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Set, Tuple
from urllib.parse import unquote, urljoin, urlparse

os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

import requests
import urllib3
from bs4 import BeautifulSoup

# Một số cổng .gov.vn dùng chứng chỉ SSL chuỗi trung gian cũ; tắt cảnh báo khi fallback verify=False
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AgroScanAI-VNDoclingPipeline/1.0"
)

TRUSTED_VN_DOMAINS: Tuple[str, ...] = (
    "khuyennongvn.gov.vn",
    "vaas.vn",
    "ppri.org.vn",
    "ppd.gov.vn",
    "lamdong.gov.vn",
    "iasvn.org",
    "favri.org.vn",
    "mard.gov.vn",
    "croplifevietnam.org",
)


@dataclass
class PDFDocumentSpec:
    slug: str
    title: str
    crop_scope: str
    url: str
    source_provider: str
    region: str = "VN"
    pest_type: str = "disease"


# Bộ tài liệu PDF chính thống Việt Nam đã xác thực link tải trực tiếp
VN_OFFICIAL_SEED_PDFS: List[PDFDocumentSpec] = [
    PDFDocumentSpec(
        slug="vn_vaas_ky_thuat_trong_va_phong_tru_sau_benh_khoai_tay",
        title="Hướng dẫn kỹ thuật trồng và phòng trừ sâu bệnh hại Khoai tây vụ Đông (VAAS)",
        crop_scope="potato",
        url="https://vaas.vn/sites/default/files/library/attachments/05%20HDKT%20TRONG%20KHOAI%20TAY%20VU%20DONG-%C4%91%C3%A3%20n%C3%A9n.pdf",
        source_provider="Viện Khoa học Nông nghiệp Việt Nam (VAAS)",
    ),
    PDFDocumentSpec(
        slug="vn_khuyennong_su_dung_thuoc_bvtv_an_toan_4_dung_phi",
        title="Tài liệu ToT GAP Chuyên đề 4: Sử dụng thuốc Bảo vệ Thực vật an toàn, nguyên tắc 4 đúng & PHI",
        crop_scope="general",
        url="https://khuyennongvn.gov.vn/portals/0/tailieu/2021/05/hangweb/tot_material_04_utilization_of_pesticides_and_chemicals_vn_da_chuyen_doi_da_nen.pdf",
        source_provider="Trung tâm Khuyến nông Quốc gia (NAEC - Bộ NN&PTNT)",
    ),
    PDFDocumentSpec(
        slug="vn_khuyennong_so_tay_san_xuat_gap",
        title="Sổ tay hướng dẫn sản xuất nông nghiệp tốt (GAP) & Quản lý dịch hại tổng hợp",
        crop_scope="general",
        url="https://khuyennongvn.gov.vn/portals/0/tailieu/2021/05/hangweb/sotay_hd_sx_gapmanual_for_production_da_nen.pdf",
        source_provider="Trung tâm Khuyến nông Quốc gia (NAEC - Bộ NN&PTNT)",
    ),
    PDFDocumentSpec(
        slug="vn_cuc_bvtv_croplife_su_dung_thuoc_bvtv_co_trach_nhiem",
        title="Hướng dẫn nông dân sử dụng thuốc Bảo vệ Thực vật an toàn, hiệu quả và có trách nhiệm",
        crop_scope="general",
        url="https://croplifevietnam.org/wp-content/uploads/2026/05/View_CLV_DONG-THAP_TAI-LIEU-CHO-NONG-DAN-2026_final.pdf",
        source_provider="Cục Bảo vệ Thực vật & CropLife Việt Nam",
    ),
]

# Bộ từ khóa tìm kiếm tự động trên các cổng Khuyến nông / Viện nghiên cứu / Cục BVTV theo từng phân vùng
VN_CROP_SEARCH_QUERIES: Dict[str, List[str]] = {
    "general": [
        'site:khuyennongvn.gov.vn "bảo vệ thực vật" "thời gian cách ly" filetype:pdf',
        'site:ppd.gov.vn OR site:vaas.vn "danh mục thuốc bảo vệ thực vật" filetype:pdf',
    ],
    "tomato": [
        '(site:khuyennongvn.gov.vn OR site:vaas.vn OR site:lamdong.gov.vn) "cà chua" "phòng trừ" bệnh filetype:pdf',
    ],
    "potato": [
        '(site:khuyennongvn.gov.vn OR site:vaas.vn OR site:lamdong.gov.vn) "khoai tây" "mốc sương" OR "phòng trừ" filetype:pdf',
    ],
    "pepper": [
        '(site:khuyennongvn.gov.vn OR site:vaas.vn) "cây ớt" "thán thư" OR "héo xanh" phòng trừ filetype:pdf',
    ],
    "corn": [
        '(site:khuyennongvn.gov.vn OR site:vaas.vn) "cây ngô" "phòng trừ sâu bệnh" filetype:pdf',
    ],
    "soybean": [
        '(site:khuyennongvn.gov.vn OR site:vaas.vn) "đậu tương" "phòng trừ sâu bệnh" OR "gỉ sắt" filetype:pdf',
    ],
    "orange": [
        '(site:khuyennongvn.gov.vn OR site:vaas.vn OR site:iasvn.org) "cây có múi" OR "cây cam" bệnh vàng lá loét filetype:pdf',
    ],
    "grape": [
        '(site:khuyennongvn.gov.vn OR site:vaas.vn) "cây nho" "phấn trắng" OR "sương mai" phòng trừ filetype:pdf',
    ],
    "strawberry": [
        '(site:khuyennongvn.gov.vn OR site:lamdong.gov.vn) "dâu tây" phòng trừ sâu bệnh filetype:pdf',
    ],
    "squash": [
        '(site:khuyennongvn.gov.vn OR site:vaas.vn) "họ bầu bí" OR "dưa chuột" OR "bí xanh" phấn trắng sương mai filetype:pdf',
    ],
    "apple": [
        '(site:khuyennongvn.gov.vn OR site:vaas.vn) "cây táo" phòng trừ bệnh thán thư phấn trắng filetype:pdf',
    ],
    "peach": [
        '(site:khuyennongvn.gov.vn OR site:vaas.vn) "cây đào" phòng trừ bệnh xoăn lá chảy gôm filetype:pdf',
    ],
}

CROP_KEYWORD_GUESS: Dict[str, Tuple[str, ...]] = {
    "tomato": ("ca chua", "tomato"),
    "potato": ("khoai tay", "potato"),
    "pepper": ("cay ot", "ot chuong", "pepper"),
    "corn": ("cay ngo", "ngo ", "bap ", "corn", "maize"),
    "soybean": ("dau tuong", "dau nanh", "soybean"),
    "orange": ("co mui", "cay cam", "cam sanh", "buoi", "quyt", "citrus", "orange"),
    "grape": ("cay nho", "nho ", "grape"),
    "strawberry": ("dau tay", "strawberry"),
    "squash": ("bau bi", "bi do", "bi xanh", "dua chuot", "cucurbit", "squash"),
    "apple": ("cay tao", "apple"),
    "peach": ("cay dao", "peach"),
    "cherry": ("anh dao", "cherry"),
    "blueberry": ("viet quat", "blueberry"),
    "raspberry": ("mam xoi", "phuc bon tu", "raspberry"),
}


def strip_accents(text: str) -> str:
    norm = unicodedata.normalize("NFD", text.replace("đ", "d").replace("Đ", "D"))
    return "".join(ch for ch in norm if unicodedata.category(ch) != "Mn")


def slugify_vn(text: str, max_len: int = 72) -> str:
    ascii_text = strip_accents(text).lower()
    slug = re.sub(r"[^a-z0-9]+", "_", ascii_text).strip("_")
    return (slug[:max_len].rstrip("_")) or "tai_lieu_bvtv"


def yaml_escape(val: str) -> str:
    return val.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ").strip()


def build_frontmatter(meta: Dict[str, str]) -> str:
    lines = ["---"]
    for k, v in meta.items():
        if v is not None and str(v).strip():
            lines.append(f'{k}: "{yaml_escape(str(v))}"')
    lines.append("---")
    return "\n".join(lines)


def infer_crop_from_text(text: str, fallback: str = "general") -> str:
    lowered = strip_accents(text).lower()
    for scope, kw_tuple in CROP_KEYWORD_GUESS.items():
        if any(kw in lowered for kw in kw_tuple):
            return scope
    return fallback


def create_session() -> requests.Session:
    s = requests.Session()
    s.headers.update({"User-Agent": USER_AGENT})
    return s


def load_manifest(manifest_path: Path) -> Dict[str, dict]:
    if manifest_path.exists():
        try:
            return json.loads(manifest_path.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def save_manifest(manifest_path: Path, data: Dict[str, dict]) -> None:
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
    )


# ==============================================================================
# 1. TÌM KIẾM TỰ ĐỘNG TRÊN CỔNG KHUYẾN NÔNG / VAAS / CỤC BVTV QUA DDGS
# ==============================================================================


def extract_pdf_links_from_landing_page(
    session: requests.Session, page_url: str
) -> List[Tuple[str, str]]:
    """Nếu kết quả tìm kiếm là trang bài viết .gov.vn/.org.vn, quét tiếp các file .pdf đính kèm bên trong."""
    try:
        resp = session.get(page_url, timeout=20, verify=False)
        if resp.status_code != 200 or "text/html" not in resp.headers.get("Content-Type", ""):
            return []
        soup = BeautifulSoup(resp.text, "lxml")
        found: List[Tuple[str, str]] = []
        seen: Set[str] = set()
        for a_tag in soup.find_all("a", href=True):
            href = a_tag["href"].strip()
            if ".pdf" not in href.lower():
                continue
            full_pdf_url = urljoin(page_url, href).split("#")[0]
            if full_pdf_url in seen:
                continue
            seen.add(full_pdf_url)
            link_title = a_tag.get_text(" ", strip=True) or Path(unquote(urlparse(full_pdf_url).path)).stem
            found.append((link_title, full_pdf_url))
        return found
    except requests.RequestException:
        return []


def search_vn_agricultural_pdfs(
    session: requests.Session,
    scopes: List[str],
    max_results_per_query: int = 4,
    delay: float = 1.2,
) -> List[PDFDocumentSpec]:
    try:
        from ddgs import DDGS
    except ImportError:
        print("  [!] Chưa cài đặt thư viện `ddgs`. Chạy `pip install ddgs` để dùng chế độ search.")
        return []

    discovered: List[PDFDocumentSpec] = []
    seen_urls: Set[str] = set()

    with DDGS() as ddgs:
        for scope in scopes:
            queries = VN_CROP_SEARCH_QUERIES.get(scope, [])
            if not queries and scope != "general":
                queries = [
                    f'(site:khuyennongvn.gov.vn OR site:vaas.vn) "{scope}" phòng trừ bệnh filetype:pdf'
                ]

            for q in queries:
                print(f"\n[Search VN] Đang dò tìm ({scope}): {q}")
                try:
                    hits = list(ddgs.text(q, max_results=max_results_per_query))
                except Exception as exc:
                    print(f"  [!] Lỗi truy vấn tìm kiếm: {exc}")
                    continue

                for hit in hits:
                    href = (hit.get("href") or "").strip()
                    title = (hit.get("title") or "").strip()
                    if not href or href in seen_urls:
                        continue

                    host = urlparse(href).netloc.lower()
                    if not any(dom in host for dom in TRUSTED_VN_DOMAINS):
                        # Chỉ nhận nguồn học thuật/cơ quan nhà nước uy tín để đảm bảo chất lượng RAG
                        continue

                    if href.lower().split("?")[0].endswith(".pdf"):
                        seen_urls.add(href)
                        file_stem = Path(unquote(urlparse(href).path)).stem
                        slug = f"vn_{slugify_vn(title or file_stem)}"
                        discovered.append(
                            PDFDocumentSpec(
                                slug=slug,
                                title=title or file_stem,
                                crop_scope=scope,
                                url=href,
                                source_provider=host,
                            )
                        )
                        print(f"  + Phát hiện PDF trực tiếp: {title[:68]} ({host})")
                    else:
                        # Trang bài viết chứa tệp PDF đính kèm
                        embedded_pdfs = extract_pdf_links_from_landing_page(session, href)
                        for emb_title, pdf_url in embedded_pdfs[:2]:
                            if pdf_url in seen_urls:
                                continue
                            seen_urls.add(pdf_url)
                            slug = f"vn_{slugify_vn(emb_title or title)}"
                            discovered.append(
                                PDFDocumentSpec(
                                    slug=slug,
                                    title=emb_title or title,
                                    crop_scope=scope,
                                    url=pdf_url,
                                    source_provider=host,
                                )
                            )
                            print(f"  + Phát hiện PDF đính kèm trong bài: {(emb_title or title)[:65]} ({host})")

                time.sleep(delay)

    return discovered


# ==============================================================================
# 2. TẢI FILE PDF AN TOÀN VỀ THƯ MỤC TẠM `data/raw_pdfs/<crop_scope>/`
# ==============================================================================


def download_pdf_spec(
    session: requests.Session,
    spec: PDFDocumentSpec,
    raw_pdf_root: Path,
    manifest: Dict[str, dict],
    overwrite: bool = False,
) -> Optional[Path]:
    scope_dir = raw_pdf_root / spec.crop_scope
    scope_dir.mkdir(parents=True, exist_ok=True)
    target_pdf = scope_dir / f"{spec.slug}.pdf"
    rel_key = f"{spec.crop_scope}/{target_pdf.name}"

    if target_pdf.exists() and target_pdf.stat().st_size > 1024 and not overwrite:
        manifest[rel_key] = asdict(spec)
        print(f"  [PDF] Đã có sẵn: {rel_key} ({target_pdf.stat().st_size // 1024:,} KB)")
        return target_pdf

    print(f"  [PDF] Đang tải: {spec.title}\n        URL: {spec.url}")
    try:
        try:
            resp = session.get(spec.url, stream=True, timeout=45)
        except requests.exceptions.SSLError:
            resp = session.get(spec.url, stream=True, timeout=45, verify=False)

        if resp.status_code != 200:
            print(f"  [!] Tải thất bại (HTTP {resp.status_code}): {spec.url}")
            return None

        chunks: List[bytes] = []
        for chunk in resp.iter_content(chunk_size=65536):
            if chunk:
                chunks.append(chunk)
        raw_bytes = b"".join(chunks)

        # Kiểm tra chữ ký %PDF- ở đầu file (tránh lưu nhầm trang báo lỗi HTML)
        if not raw_bytes.startswith(b"%PDF"):
            print(f"  [!] Tệp tải về không phải định dạng PDF hợp lệ (bỏ qua): {spec.url}")
            return None

        target_pdf.write_bytes(raw_bytes)
        manifest[rel_key] = asdict(spec)
        print(f"  [PDF] Đã lưu thành công: {rel_key} ({len(raw_bytes) // 1024:,} KB)")
        return target_pdf
    except requests.RequestException as exc:
        print(f"  [!] Lỗi mạng khi tải {spec.url}: {exc}")
        return None


# ==============================================================================
# 3. CHUYỂN ĐỔI HÀNG LOẠT PDF -> MARKDOWN CÓ CẤU TRÚC BẰNG DOCLING
# ==============================================================================


class DoclingMarkdownPipeline:
    """Bộ chuyển đổi PDF nông nghiệp sang Markdown bảo toàn bảng liều lượng & PHI bằng IBM Docling."""

    def __init__(self, force_ocr: bool = False) -> None:
        self.force_ocr = force_ocr
        self._digital_converter = None
        self._ocr_converter = None

    def _get_converter(self, use_ocr: bool):
        import shutil
        from docling.datamodel.base_models import InputFormat
        from docling.datamodel.pipeline_options import (
            EasyOcrOptions,
            PdfPipelineOptions,
            TesseractCliOcrOptions,
        )
        from docling.document_converter import DocumentConverter, PdfFormatOption

        if use_ocr:
            if self._ocr_converter is None:
                ocr_opts = None
                try:
                    import easyocr  # noqa: F401

                    ocr_opts = EasyOcrOptions(lang=["vi", "en"])
                    print("    [OCR] Sử dụng EasyOCR (lang=['vi', 'en']) tối ưu dấu tiếng Việt.")
                except ImportError:
                    if shutil.which("tesseract"):
                        ocr_opts = TesseractCliOcrOptions(lang=["vie", "eng"])
                        print("    [OCR] Sử dụng Tesseract CLI (lang=['vie', 'eng']).")

                opts = (
                    PdfPipelineOptions(
                        do_ocr=True,
                        do_table_structure=True,
                        ocr_options=ocr_opts,
                    )
                    if ocr_opts is not None
                    else PdfPipelineOptions(
                        do_ocr=True,
                        do_table_structure=True,
                    )
                )
                self._ocr_converter = DocumentConverter(
                    format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=opts)}
                )
            return self._ocr_converter

        if self._digital_converter is None:
            opts = PdfPipelineOptions(
                do_ocr=False,
                do_table_structure=True,
            )
            self._digital_converter = DocumentConverter(
                format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=opts)}
            )
        return self._digital_converter

    def convert_pdf_to_markdown(self, pdf_path: Path, max_pages: int = 0) -> str:
        convert_kwargs = {}
        if max_pages > 0:
            convert_kwargs["max_num_pages"] = max_pages

        converter = self._get_converter(use_ocr=self.force_ocr)
        result = converter.convert(pdf_path, **convert_kwargs)
        md_text = result.document.export_to_markdown()

        # Tự động bật OCR dự phòng nếu PDF là bản scan ảnh (ít hơn 200 ký tự chữ trích xuất được)
        stripped_check = re.sub(r"<!--.*?-->|\s+", "", md_text)
        if not self.force_ocr and len(stripped_check) < 200:
            print(f"    -> Phát hiện PDF dạng ảnh scan ({pdf_path.name}), tự động chuyển sang chế độ Docling OCR...")
            ocr_converter = self._get_converter(use_ocr=True)
            result = ocr_converter.convert(pdf_path, **convert_kwargs)
            md_text = result.document.export_to_markdown()

        return self._postprocess_markdown(md_text)

    @staticmethod
    def _postprocess_markdown(md_text: str) -> str:
        # Xóa thẻ placeholder ảnh rỗng của Docling & làm sạch khoảng trắng thừa
        cleaned = re.sub(r"<!--\s*image\s*-->", "", md_text)
        lines = [line.rstrip() for line in cleaned.splitlines()]
        cleaned = "\n".join(lines)
        cleaned = re.sub(r"\n{3,}", "\n\n", cleaned).strip()
        return cleaned


def convert_all_staged_pdfs(
    pdf_files: List[Path],
    raw_pdf_root: Path,
    kb_output_root: Path,
    manifest: Dict[str, dict],
    force_ocr: bool = False,
    max_pages: int = 0,
    overwrite: bool = False,
) -> int:
    if not pdf_files:
        print("\n[Docling] Không có file PDF nào cần chuyển đổi.")
        return 0

    pipeline = DoclingMarkdownPipeline(force_ocr=force_ocr)
    converted_count = 0

    for idx, pdf_path in enumerate(pdf_files, 1):
        try:
            rel_parts = pdf_path.resolve().relative_to(raw_pdf_root.resolve()).parts
            folder_scope = rel_parts[0] if len(rel_parts) >= 2 else ""
        except ValueError:
            folder_scope = ""

        rel_key = f"{folder_scope}/{pdf_path.name}" if folder_scope else pdf_path.name
        spec_info = manifest.get(rel_key, {})

        crop_scope = (
            spec_info.get("crop_scope")
            or folder_scope
            or infer_crop_from_text(pdf_path.stem, fallback="general")
        )
        out_dir = kb_output_root / crop_scope
        out_dir.mkdir(parents=True, exist_ok=True)
        out_md_path = out_dir / f"{pdf_path.stem}.md"

        if out_md_path.exists() and out_md_path.stat().st_size > 400 and not overwrite:
            print(f"  [{idx}/{len(pdf_files)}] Bỏ qua (đã convert): {crop_scope}/{out_md_path.name}")
            converted_count += 1
            continue

        print(f"\n  [{idx}/{len(pdf_files)}] Đang chạy Docling convert: {pdf_path.name} -> {crop_scope}/{out_md_path.name} ...")
        t0 = time.time()
        try:
            body_md = pipeline.convert_pdf_to_markdown(pdf_path, max_pages=max_pages)
        except Exception as exc:
            print(f"    [!] Lỗi Docling khi xử lý {pdf_path.name}: {exc}")
            continue

        if len(body_md) < 100:
            print(f"    [!] Nội dung trích xuất quá ngắn ({len(body_md)} chars), bỏ qua {pdf_path.name}.")
            continue

        title = spec_info.get("title") or pdf_path.stem.replace("_", " ").title()
        source_url = spec_info.get("url") or ""
        source_provider = spec_info.get("source_provider") or "Tài liệu Khuyến nông / BVTV Việt Nam"

        if not body_md.startswith("# "):
            body_md = f"# {title}\n\n## Tài liệu Khuyến nông & BVTV ({crop_scope.upper()})\n\n{body_md}"

        frontmatter = build_frontmatter(
            {
                "title": title,
                "crop_scope": crop_scope,
                "pest_type": spec_info.get("pest_type", "disease"),
                "region": spec_info.get("region", "VN"),
                "language": "vi",
                "source_provider": source_provider,
                "source_url": source_url,
                "original_pdf": pdf_path.name,
                "citation": f"{source_provider}. {title}." + (f" ({source_url})" if source_url else ""),
            }
        )

        header_banner = f"> **Nguồn tài liệu chính thống (VN):** {title} — *{source_provider}*"
        if source_url:
            header_banner += f" ([Tải PDF gốc]({source_url}))"

        final_md = f"{frontmatter}\n\n{header_banner}\n\n{body_md}\n"
        out_md_path.write_text(final_md, encoding="utf-8")
        elapsed = time.time() - t0
        converted_count += 1
        print(
            f"    -> Hoàn tất sau {elapsed:.1f}s: {crop_scope}/{out_md_path.name} "
            f"({len(final_md):,} ký tự Markdown)"
        )

    return converted_count


# ==============================================================================
# CLI ENTRYPOINT
# ==============================================================================


def parse_args(argv: Optional[Iterable[str]] = None) -> argparse.Namespace:
    data_root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(
        description="Tự động tìm kiếm, tải PDF Khuyến nông / Cục BVTV & chuyển đổi hàng loạt sang Markdown bằng IBM Docling."
    )
    parser.add_argument(
        "--mode",
        choices=["seeds", "search", "local", "all"],
        default="seeds",
        help=(
            "Chế độ chạy: 'seeds' (tải bộ PDF chuẩn đã xác thực), "
            "'search' (tự tìm kiếm PDF mới trên cổng .gov.vn/.org.vn), "
            "'local' (chuyển đổi các file PDF có sẵn trong data/raw_pdfs/), "
            "'all' (kết hợp cả 3)."
        ),
    )
    parser.add_argument(
        "--crops",
        nargs="*",
        default=None,
        help="Giới hạn theo danh sách crop_scope (vd: potato tomato general). Mặc định lấy tất cả.",
    )
    parser.add_argument(
        "--max-pdfs",
        type=int,
        default=0,
        help="Giới hạn số lượng file PDF xử lý tối đa trong phiên chạy (0 = không giới hạn).",
    )
    parser.add_argument(
        "--max-results",
        type=int,
        default=3,
        help="Số kết quả tối đa trên mỗi câu truy vấn tìm kiếm DDGS (mặc định: 3).",
    )
    parser.add_argument(
        "--max-pages",
        type=int,
        default=0,
        help="Giới hạn số trang convert mỗi file PDF khi test nhanh (0 = convert toàn bộ file).",
    )
    parser.add_argument(
        "--enable-ocr",
        action="store_true",
        help="Bật cưỡng bức OCR ngay từ đầu cho toàn bộ PDF (mặc định tự động bật khi gặp PDF scan).",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Tải lại và convert ghi đè kể cả khi file .md đích đã tồn tại.",
    )
    parser.add_argument(
        "--raw-pdf-dir",
        type=Path,
        default=data_root / "raw_pdfs",
        help="Thư mục lưu trữ file PDF gốc tải về (ngoài knowledge_base để không bị index trùng).",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=data_root / "knowledge_base",
        help="Thư mục đích chứa phân vùng Markdown cho ChromaDB.",
    )
    return parser.parse_args(list(argv) if argv is not None else None)


def main() -> int:
    args = parse_args()
    raw_pdf_root: Path = args.raw_pdf_dir.resolve()
    kb_output_root: Path = args.output_dir.resolve()
    raw_pdf_root.mkdir(parents=True, exist_ok=True)
    kb_output_root.mkdir(parents=True, exist_ok=True)

    manifest_path = raw_pdf_root / "manifest.json"
    manifest = load_manifest(manifest_path)
    session = create_session()

    requested_crops: Optional[Set[str]] = (
        {c.strip().lower() for c in args.crops if c.strip()} if args.crops else None
    )

    print("=" * 78)
    print(" PIPELINE TỰ ĐỘNG TÌM – TẢI – CONVERT PDF KHUYẾN NÔNG & BVTV BẰNG DOCLING")
    print(f" Chế độ chạy (`--mode`): {args.mode}")
    print(f" Thư mục PDF thô       : {raw_pdf_root}")
    print(f" Thư mục Knowledge Base: {kb_output_root}")
    print("=" * 78)

    specs_to_download: List[PDFDocumentSpec] = []

    if args.mode in ("seeds", "all"):
        for s in VN_OFFICIAL_SEED_PDFS:
            if requested_crops is None or s.crop_scope in requested_crops:
                specs_to_download.append(s)

    if args.mode in ("search", "all"):
        search_scopes = (
            sorted(requested_crops)
            if requested_crops
            else list(VN_CROP_SEARCH_QUERIES.keys())
        )
        searched_specs = search_vn_agricultural_pdfs(
            session=session,
            scopes=search_scopes,
            max_results_per_query=args.max_results,
        )
        specs_to_download.extend(searched_specs)

    if args.max_pdfs > 0 and specs_to_download:
        specs_to_download = specs_to_download[: args.max_pdfs]

    staged_pdfs: List[Path] = []
    for spec in specs_to_download:
        pdf_file = download_pdf_spec(
            session=session,
            spec=spec,
            raw_pdf_root=raw_pdf_root,
            manifest=manifest,
            overwrite=args.overwrite,
        )
        if pdf_file:
            staged_pdfs.append(pdf_file)

    save_manifest(manifest_path, manifest)

    if args.mode in ("local", "all"):
        for local_pdf in sorted(raw_pdf_root.rglob("*.pdf")):
            if local_pdf not in staged_pdfs:
                if requested_crops is not None:
                    try:
                        rel_p = local_pdf.resolve().relative_to(raw_pdf_root).parts
                        sc = rel_p[0] if len(rel_p) >= 2 else infer_crop_from_text(local_pdf.stem)
                    except ValueError:
                        sc = "general"
                    if sc not in requested_crops:
                        continue
                staged_pdfs.append(local_pdf)

    if args.max_pdfs > 0:
        staged_pdfs = staged_pdfs[: args.max_pdfs]

    converted = convert_all_staged_pdfs(
        pdf_files=staged_pdfs,
        raw_pdf_root=raw_pdf_root,
        kb_output_root=kb_output_root,
        manifest=manifest,
        force_ocr=args.enable_ocr,
        max_pages=args.max_pages,
        overwrite=args.overwrite,
    )

    print("\n" + "=" * 78)
    print(f" HOÀN TẤT DOCLING PIPELINE: Đã chuyển đổi thành công {converted}/{len(staged_pdfs)} tài liệu PDF -> Markdown.")
    print(" Tiếp theo: Gọi `curl -X POST http://localhost:8000/api/v1/rag/ingest` để cập nhật ChromaDB.")
    print("=" * 78)
    return 0


if __name__ == "__main__":
    sys.exit(main())
