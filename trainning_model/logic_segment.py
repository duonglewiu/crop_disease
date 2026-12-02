import streamlit as st
import torch
import cv2
import numpy as np
from PIL import Image
import segmentation_models_pytorch as smp
import timm
from torchvision import models
import torch.nn as nn
import os

# --- CẤU HÌNH GIAO DIỆN WEB ---
st.set_page_config(page_title="AI Plant Disease Edge", layout="wide", page_icon="🌿")
st.title("🌿 Hệ thống Chẩn đoán & Đánh giá Mức độ Bệnh (Edge AI Demo)")
st.markdown("Tải lên một bức ảnh lá cây. Hệ thống sẽ sử dụng 2 mô hình PyTorch gốc (Swin V2 & U-Net) để phân loại và bôi đỏ vùng bệnh.")

# Cập nhật danh sách 15 nhãn đúng với cấu trúc thư mục dataset
LABELS = [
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
    "Tomato_healthy"
]

# --- HÀM LOAD MODEL TỪ FILE GỐC (.pth) ---
# --- HÀM LOAD MODEL TỪ FILE GỐC (.pth) ---
@st.cache_resource
def load_models():
    device = torch.device('cuda' if torch.cuda.is_available() else 'cpu')

    swin_path = 'models/swinv2_best_model.pth'
    unet_path = 'models/unet_best_model.pth'

    # 1. KHỞI TẠO SWIN V2 (DÙNG TIMM CHO KHỚP VỚI LÚC TRAIN)
    # Khai báo pretrained=False vì ta sẽ tự load trọng số từ file .pth
    swin_model = timm.create_model('swinv2_tiny_window16_256.ms_in1k', pretrained=False, num_classes=15)

    if os.path.exists(swin_path):
        checkpoint = torch.load(swin_path, map_location=device)

        # Gỡ bỏ tiền tố 'module.' nếu lúc train anh dùng hàm DataParallel (Multi-GPU)
        if isinstance(checkpoint, dict) and any(k.startswith('module.') for k in checkpoint.keys()):
            checkpoint = {k.replace('module.', ''): v for k, v in checkpoint.items()}

        # Nạp trọng số
        swin_model.load_state_dict(checkpoint)
    else:
        st.warning(f"Không tìm thấy file: {swin_path}")

    swin_model = swin_model.to(device)
    swin_model.eval()

    # 2. KHỞI TẠO U-NET
    unet_model = smp.Unet(
        encoder_name="resnet34",
        encoder_weights=None,
        in_channels=3,
        classes=1,
        activation='sigmoid'
    )

    if os.path.exists(unet_path):
        unet_checkpoint = torch.load(unet_path, map_location=device)
        if isinstance(unet_checkpoint, dict) and any(k.startswith('module.') for k in unet_checkpoint.keys()):
            unet_checkpoint = {k.replace('module.', ''): v for k, v in unet_checkpoint.items()}
        unet_model.load_state_dict(unet_checkpoint)
    else:
        st.warning(f"Không tìm thấy file: {unet_path}")

    unet_model = unet_model.to(device)
    unet_model.eval()

    return swin_model, unet_model, device

swin_model, unet_model, device = load_models()

# --- GIAO DIỆN UPLOAD ẢNH ---
uploaded_file = st.file_uploader("📸 Chọn hoặc kéo thả ảnh vào đây...", type=['jpg', 'jpeg', 'png'])

if uploaded_file is not None:
    # 1. Đọc ảnh
    image = Image.open(uploaded_file).convert('RGB')
    img_np = np.array(image)

    st.markdown("---")
    st.subheader("📊 Báo cáo phân tích")
    col1, col2, col3 = st.columns([1, 1, 1])

    with col1:
        st.image(image, caption="1. Ảnh gốc tải lên", use_column_width=True)

    # 2. Tiền xử lý chung (Resize 256x256, chuyển Tensor)
    img_resized = cv2.resize(img_np, (256, 256))
    input_tensor = img_resized.astype(np.float32) / 255.0
    input_tensor = np.transpose(input_tensor, (2, 0, 1))
    input_tensor = np.expand_dims(input_tensor, 0)
    input_tensor = torch.tensor(input_tensor).to(device)

    # 3. TRẠM 1: CHẠY SWIN V2
    with torch.no_grad():
        outputs = swin_model(input_tensor)
        pred_idx = torch.argmax(outputs, dim=1).item()
        disease_name = LABELS[pred_idx]

    with col2:
        st.markdown(f"### Phân loại (Swin V2)")
        st.info(f"🦠 **Kết luận:**\n\n### {disease_name}")

    # 4. TRẠM 2: CHẠY U-NET NẾU CÓ BỆNH
    if "healthy" not in disease_name.lower():
        with torch.no_grad():
            unet_out = unet_model(input_tensor)

        # Mask lá khỏe từ U-Net
        healthy_mask = unet_out.cpu().numpy()[0, 0] > 0.5

        # --- THUẬT TOÁN TÁCH NỀN MỚI (HSV + OTSU) ---
        # Chuyển ảnh sang không gian HSV để tách phần "lá" ra khỏi "nền/bóng" dễ hơn
        hsv = cv2.cvtColor(img_resized, cv2.COLOR_RGB2HSV)

        # Tạo mask dựa trên kênh Saturation (Độ bão hòa) để loại bỏ nền xám/trắng
        s_channel = hsv[:, :, 1]
        _, s_mask = cv2.threshold(s_channel, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)

        # Kết hợp thêm kênh Hue (Màu sắc) để bắt các vùng màu vàng/nâu/xanh lá, loại bỏ đen/xám
        h_channel = hsv[:, :, 0]
        # Lá cây và vết bệnh thường nằm trong khoảng màu từ cam/nâu đến xanh lá (khoảng H: 10-90)
        h_mask = cv2.inRange(hsv, (5, 20, 20), (100, 255, 255))

        # Gộp 2 mask lại và làm sạch nhiễu
        leaf_full_mask = cv2.bitwise_and(s_mask, h_mask)

        # Dùng hình thái học (Morphology) để lấp lỗ hổng và xóa nhiễu nhỏ
        kernel = np.ones((5, 5), np.uint8)
        leaf_full_mask = cv2.morphologyEx(leaf_full_mask, cv2.MORPH_CLOSE, kernel)
        leaf_full_mask = cv2.morphologyEx(leaf_full_mask, cv2.MORPH_OPEN, kernel)

        leaf_full_mask = leaf_full_mask > 0

        # --- KẾT THÚC THUẬT TOÁN TÁCH NỀN ---

        # Vết bệnh thật = Lá - Khỏe
        actual_disease_mask = leaf_full_mask & (~healthy_mask)

        total_leaf = np.sum(leaf_full_mask)
        disease_pixels = np.sum(actual_disease_mask)
        severity = (disease_pixels / total_leaf * 100) if total_leaf > 0 else 0

        with col2:
            st.error(f"⚠️ **Độ hư hại (Severity):**\n\n### {severity:.2f}%")

        with col3:
            st.markdown(f"### Phân đoạn (U-Net + Otsu)")
            overlay = img_resized.copy()
            overlay[actual_disease_mask] = [255, 0, 0] # Tô đỏ vùng bệnh
            st.image(overlay, caption=f"2. Mapping vùng bệnh ({disease_pixels} px)", use_column_width=True)
    else:
        with col2:
            st.success("✅ **Độ hư hại:** 0%\n\nLá khỏe mạnh, không kích hoạt luồng quét U-Net.")
        with col3:
            st.markdown("### Phân đoạn (U-Net)")
            st.image(image, caption="Lá khỏe (Bỏ qua xử lý)", use_column_width=True)