-- Bảng lưu trữ phác đồ điều trị chuẩn cho chế độ Ngoại tuyến (Offline SQLite + Local SLM Ollama)
-- Bao phủ đầy đủ 14 loại cây / 38 lớp PlantVillage + 3 bệnh lá Đậu tương phổ biến + 1 bản ghi Healthy dự phòng (42 bản ghi)
DROP TABLE IF EXISTS DiseaseTreatments;

CREATE TABLE DiseaseTreatments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    crop_name TEXT NOT NULL,
    disease_name TEXT NOT NULL UNIQUE,
    vietnamese_name TEXT NOT NULL,
    pathogen_type TEXT NOT NULL, -- Fungi, Bacteria, Virus, Oomycete, Mite, Healthy
    severity_level TEXT NOT NULL, -- Nhẹ, Trung bình, Nghiêm trọng, Khỏe mạnh
    pre_harvest_interval_days INTEGER NOT NULL DEFAULT 0, -- Thời gian cách ly tiêu chuẩn (PHI - ngày)
    immediate_actions TEXT NOT NULL,
    chemical_treatment TEXT NOT NULL,
    biological_treatment TEXT NOT NULL,
    preventive_measures TEXT NOT NULL,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_disease_crop ON DiseaseTreatments (crop_name, disease_name);

INSERT INTO DiseaseTreatments (
    crop_name, disease_name, vietnamese_name, pathogen_type, severity_level,
    pre_harvest_interval_days, immediate_actions, chemical_treatment, biological_treatment, preventive_measures
) VALUES
-- ============================================================================
-- 1. APPLE (TÁO - 4 LỚP)
-- ============================================================================
(
    'Apple',
    'Apple___Apple_scab',
    'Bệnh ghẻ hại táo (Venturia inaequalis)',
    'Fungi',
    'Trung bình',
    14,
    'Cắt tỉa cành vượt, thu gom toàn bộ lá rụng dưới gốc đem tiêu hủy để diệt nguồn bào tử túi qua đông.',
    'Phun luân phiên Captan 80WG, Myclobutanil hoặc Difenoconazole vào giai đoạn nụ hồng và sau rụng cánh hoa. Thời gian cách ly (PHI): 14 ngày.',
    'Phun dung dịch Lưu huỳnh vôi (Lime Sulfur) hoặc chế phẩm Bacillus subtilis chủng QST 713 định kỳ 7-10 ngày.',
    'Tỉa tán thông thoáng đón nắng sớm, phun urê 5% lên lá rụng cuối vụ để thúc đẩy phân hủy tàn dư nấm bệnh.'
),
(
    'Apple',
    'Apple___Black_rot',
    'Bệnh thối đen táo (Botryosphaeria obtusa)',
    'Fungi',
    'Nghiêm trọng',
    14,
    'Cắt bỏ ngay các cành khô mục, hái tiêu hủy toàn bộ quả khô xác (mummies) còn treo trên cây.',
    'Phun Thiophanate-methyl hoặc Captan kết hợp Mancozeb phủ đều tán lá và vết cắt. Thời gian cách ly (PHI): 14 ngày.',
    'Quét dung dịch Bordeaux 1% lên các vết cắt cành lớn và phun nấm đối kháng Trichoderma harzianum.',
    'Tránh gây vết thương cơ giới trên vỏ cây và quả khi chăm sóc; kiểm soát côn trùng chích hút tạo vết mở cho nấm.'
),
(
    'Apple',
    'Apple___Cedar_apple_rust',
    'Bệnh gỉ sắt táo - tùng (Gymnosporangium juniperi-virginianae)',
    'Fungi',
    'Nhẹ',
    14,
    'Tỉa bỏ lá xuất hiện đốm vàng cam sáng; rà soát loại bỏ cây ký chủ phụ họ Tùng Bách gần vườn.',
    'Phun Myclobutanil hoặc Difenoconazole định kỳ 7-10 ngày từ giai đoạn bung nụ hồng đến khi đậu quả non. Thời gian cách ly (PHI): 14 ngày.',
    'Phun chế phẩm đồng hữu cơ hoặc lưu huỳnh sinh học kết hợp vi sinh vật đối kháng.',
    'Ưu tiên trồng giống táo kháng gỉ sắt, thăm vườn và kiểm tra mặt dưới lá thường xuyên vào đầu mùa ẩm.'
),
(
    'Apple',
    'Apple___healthy',
    'Lá táo khỏe mạnh (Healthy)',
    'Healthy',
    'Khỏe mạnh',
    0,
    'Tán lá táo xanh đều, không có đốm ghẻ hay ổ bào tử gỉ sắt. Duy trì lịch tưới gốc và dinh dưỡng cân đối.',
    'Không sử dụng thuốc bảo vệ thực vật hóa học khi cây khỏe mạnh để bảo vệ thiên địch.',
    'Bổ sung phân hữu cơ hoai mục ủ nấm Trichoderma quanh hình chiếu tán cây định kỳ 1 tháng/lần.',
    'Tỉa cành tạo tán thông thoáng sau mỗi vụ thu hoạch và theo dõi dự báo ẩm độ để phòng ngừa sớm.'
),

-- ============================================================================
-- 2. BLUEBERRY (VIỆT QUẤT - 1 LỚP)
-- ============================================================================
(
    'Blueberry',
    'Blueberry___healthy',
    'Lá việt quất khỏe mạnh (Healthy)',
    'Healthy',
    'Khỏe mạnh',
    0,
    'Lá việt quất khỏe mạnh, không có triệu chứng cháy cành hay thối quả. Tiếp tục duy trì pH đất chua nhẹ (4.5 - 5.5).',
    'Không cần phun thuốc hóa học khi cây khỏe mạnh.',
    'Tủ gốc bằng vỏ thông/mùn cưa kết hợp nấm đối kháng Trichoderma để giữ ẩm và hạn chế mầm bệnh đất.',
    'Tưới nhỏ giọt dưới gốc (tránh làm ướt hoa và tán lá), cắt tỉa cành già sau thu hoạch để giảm bệnh Botrytis và Mummy berry.'
),

-- ============================================================================
-- 3. CHERRY (ANH ĐÀO - 2 LỚP)
-- ============================================================================
(
    'Cherry',
    'Cherry___Powdery_mildew',
    'Bệnh phấn trắng anh đào (Podosphaera clandestina)',
    'Fungi',
    'Trung bình',
    7,
    'Cắt bỏ các chồi non và lá xoăn phủ lớp phấn trắng dày; ngừng bón dư phân đạm gây phát lộc non liên tục.',
    'Phun luân phiên thuốc gốc Lưu huỳnh (Sulfur 80WG), Myclobutanil hoặc Azoxystrobin + Difenoconazole. Thời gian cách ly (PHI): 7 ngày.',
    'Phun dầu khoáng sinh học (Horticultural Oil 1%), Kali Bicarbonate (KHCO3 0.5%) hoặc Bacillus subtilis vào chiều mát.',
    'Tỉa tán thoáng gió, tránh tưới phun mưa lên tán vào chiều tối và không phun lưu huỳnh khi nhiệt độ > 32°C.'
),
(
    'Cherry',
    'Cherry___healthy',
    'Lá anh đào khỏe mạnh (Healthy)',
    'Healthy',
    'Khỏe mạnh',
    0,
    'Lá anh đào khỏe mạnh, quang hợp tốt. Duy trì chế độ tưới gốc và tỉa chồi vượt định kỳ.',
    'Không cần phun thuốc BVTV hóa học khi không phát hiện dấu hiệu bệnh.',
    'Sử dụng phân bón lá sinh học và chế phẩm vi sinh vùng rễ giúp tăng sức đề kháng tự nhiên.',
    'Thu gom lá rụng cuối vụ, giữ tán cây thông thoáng tránh tạo tiểu khí hậu ẩm cho nấm phấn trắng.'
),

-- ============================================================================
-- 4. CORN (NGÔ / BẮP - 4 LỚP)
-- ============================================================================
(
    'Corn',
    'Corn___Cercospora_leaf_spot',
    'Bệnh đốm lá xám ngô (Cercospora zeae-maydis)',
    'Fungi',
    'Trung bình',
    14,
    'Vệ sinh bẻ bỏ lá chân bị vết đốm chữ nhật màu xám nâu chạy dọc gân lá; làm sạch cỏ dại ven bờ ruộng.',
    'Phun Pyraclostrobin hoặc Trifloxystrobin + Tebuconazole (Nativo 750WG, liều 10g/16L) khi bệnh đạt ngưỡng 10-15%. Thời gian cách ly (PHI): 14 ngày.',
    'Phun chế phẩm Bacillus subtilis hoặc Trichoderma kết hợp bón bổ sung Kali tăng độ cứng lá.',
    'Luân canh tối thiểu 1 vụ với cây họ Đậu, cày vùi tàn dư thân lá sau thu hoạch và chọn giống ngô kháng bệnh.'
),
(
    'Corn',
    'Corn___Common_rust',
    'Bệnh gỉ sắt thông thường trên ngô (Puccinia sorghi)',
    'Fungi',
    'Trung bình',
    14,
    'Bẻ bỏ các lá chân mang nhiều ổ bào tử nâu đỏ hai mặt lá để giảm mật độ phát tán theo gió.',
    'Phun Propiconazole 250EC (Tilt Super 300EC, liều 15ml/16L) hoặc Azoxystrobin + Tebuconazole khi tỷ lệ bệnh vượt 15%. Thời gian cách ly (PHI): 14 ngày.',
    'Phun nấm đối kháng Trichoderma harzianum để ức chế sự nảy mầm của bào tử gỉ sắt giai đoạn đầu.',
    'Gieo trồng giống ngô lai kháng gỉ sắt, bố trí thời vụ tránh giai đoạn trỗ cờ trùng với đợt lạnh ẩm kéo dài.'
),
(
    'Corn',
    'Corn___Northern_Leaf_Blight',
    'Bệnh cháy lá lớn ngô (Exserohilum turcicum)',
    'Fungi',
    'Nghiêm trọng',
    14,
    'Tỉa bỏ lá tầng dưới có vết cháy hình thoi dài màu xám xanh (dài 2.5 - 15cm); khơi thông rãnh thoát nước.',
    'Phun luân phiên Azoxystrobin + Propiconazole hoặc Mancozeb 80WP vào giai đoạn trước và sau trỗ cờ. Thời gian cách ly (PHI): 14 ngày.',
    'Xử lý tàn dư rơm rạ bằng chế phẩm vi sinh phân giải xenlulo chứa Trichoderma để diệt nấm tồn lưu.',
    'Cày vùi sâu tàn dư cây ngô sau thu hoạch, luân canh với đậu tương hoặc lạc và không trồng quá dày.'
),
(
    'Corn',
    'Corn___healthy',
    'Lá ngô khỏe mạnh (Healthy)',
    'Healthy',
    'Khỏe mạnh',
    0,
    'Cây ngô sinh trưởng khỏe mạnh, phiến lá xanh sạch bệnh. Tiếp tục bón thúc đúng giai đoạn xoáy nõn và trỗ cờ.',
    'Không sử dụng thuốc hóa học khi ruộng ngô khỏe mạnh.',
    'Bổ sung phân hữu cơ vi sinh và giữ ẩm hợp lý giai đoạn trỗ cờ - phun râu.',
    'Thăm đồng định kỳ 5-7 ngày/lần, đặc biệt khi trời âm u có sương mù kéo dài.'
),

-- ============================================================================
-- 5. GRAPE (NHO - 4 LỚP)
-- ============================================================================
(
    'Grape',
    'Grape___Black_rot',
    'Bệnh thối đen nho (Guignardia bidwellii)',
    'Fungi',
    'Nghiêm trọng',
    14,
    'Cắt bỏ ngay các chùm quả teo khô hóa đen và lá có đốm nâu viền đen; tỉa lá làm thoáng giàn nho.',
    'Phun luân phiên Mancozeb 80WP, Myclobutanil hoặc Tebuconazole từ khi chồi non dài 10cm đến trước khi quả chín. Thời gian cách ly (PHI): 14 ngày.',
    'Phun Bacillus subtilis kết hợp Kali Bicarbonate (KHCO3 0.5%) vào chiều mát để ức chế bào tử nấm.',
    'Buộc cành gọn trên giàn cao, tỉa lá che chùm quả giúp nắng gió làm khô nhanh giọt sương sau mưa.'
),
(
    'Grape',
    'Grape___Esca',
    'Bệnh sởi đen / khô vằn thân nho (Phaeomoniella chlamydospora)',
    'Fungi',
    'Nghiêm trọng',
    14,
    'Đánh dấu cây nhiễm bệnh, cắt bỏ phần cành gỗ bị hoại tử nâu đen lùi sâu xuống mô khỏe tối thiểu 15cm; khử trùng cưa kéo bằng cồn 70 độ.',
    'Quét keo liền sẹo pha hoạt chất Tebuconazole hoặc Thiophanate-methyl lên vết cắt tỉa cành ngay sau khi cắt. Thời gian cách ly (PHI): 14 ngày.',
    'Bổ sung chế phẩm nấm đối kháng Trichoderma atroviride chủng SC1 vào vết cắt tỉa mùa đông để chiếm chỗ ngăn nấm xâm nhập.',
    'Tuyệt đối không cắt tỉa cành nho vào những ngày mưa ẩm; thu gom đốt bỏ toàn bộ gỗ già nhiễm bệnh.'
),
(
    'Grape',
    'Grape___Leaf_blight',
    'Bệnh cháy lá nho (Pseudocercospora vitis)',
    'Fungi',
    'Trung bình',
    10,
    'Thu gom lá già bị đốm cháy nâu góc cạnh ở tầng dưới, giữ nền đất dưới giàn thông thoáng.',
    'Phun thuốc gốc Đồng (Bordeaux 1% hoặc Copper Hydroxide) luân phiên Azoxystrobin + Difenoconazole. Thời gian cách ly (PHI): 10 ngày.',
    'Phun chế phẩm nấm đối kháng Chaetomium cupreum và Trichoderma kết hợp dinh dưỡng cân đối.',
    'Bón phân hữu cơ hoai mục, thoát nước tốt, tránh tưới thừa đạm làm tán lá rậm rạp.'
),
(
    'Grape',
    'Grape___healthy',
    'Lá nho khỏe mạnh (Healthy)',
    'Healthy',
    'Khỏe mạnh',
    0,
    'Giàn nho xanh khỏe, không xuất hiện vết cháy hay thối đen. Duy trì tỉa chồi phụ và tưới nhỏ giọt gốc.',
    'Không cần phun thuốc bảo vệ thực vật hóa học khi cây khỏe mạnh.',
    'Phun định kỳ chế phẩm vi sinh tăng đề kháng hoặc bón phân hữu cơ sinh học quanh gốc.',
    'Đảm bảo giàn thoáng nắng, vệ sinh lá rụng định kỳ và kiểm tra kỹ trước mùa mưa.'
),

-- ============================================================================
-- 6. ORANGE / CITRUS (CAM / CÂY CÓ MÚI - 1 LỚP)
-- ============================================================================
(
    'Orange',
    'Orange___Haunglongbing_(Citrus_greening)',
    'Bệnh vàng lá gân xanh (Huanglongbing - Candidatus Liberibacter asiaticus)',
    'Bacteria',
    'Nghiêm trọng',
    14,
    'Đánh dấu ngay cây có triệu chứng lá vàng loang lổ không đối xứng (blotchy mottle) và quả nhỏ lệch tâm. Bệnh hiện CHƯA CÓ THUỐC ĐẶC TRỊ khỏi hoàn toàn; cây nặng phải chặt bỏ tiêu hủy để tránh lây cả vườn.',
    'Không dùng thuốc trừ nấm (không có tác dụng). Tập trung phun thuốc trừ rầy chổng cánh (Diaphorina citri - môi giới truyền bệnh) bằng hoạt chất Imidacloprid, Thiamethoxam hoặc Abamectin vào các đợt ra lộc non đồng loạt. Thời gian cách ly (PHI): 14 ngày.',
    'Thả ong ký sinh Tamarixia radiata, kiến vàng thiên địch và phun dầu khoáng sinh học (Horticultural Oil) xua đuổi rầy chổng cánh.',
    'Trồng 100% cây giống sạch bệnh có chứng nhận trong nhà lưới; điều khiển ra lộc tập trung để dễ quản lý rầy; nhổ tiêu hủy sớm cây nhiễm bệnh.'
),

-- ============================================================================
-- 7. PEACH (ĐÀO - 2 LỚP)
-- ============================================================================
(
    'Peach',
    'Peach___Bacterial_spot',
    'Bệnh đốm vi khuẩn hại đào (Xanthomonas arboricola pv. pruni)',
    'Bacteria',
    'Trung bình',
    10,
    'Cắt tỉa cành bị loét và thu gom lá rụng có lỗ thủng nhỏ (shot-hole); tránh tưới phun mạnh làm bắn nước mang vi khuẩn.',
    'Phun phòng thuốc gốc Đồng (Copper Hydroxide / Bordeaux) giai đoạn ngủ nghỉ và rụng lá cuối vụ; giai đoạn mang quả phun liều thấp gốc Đồng hoặc Kasugamycin theo nhãn. Thời gian cách ly (PHI): 10 ngày.',
    'Phun vi khuẩn đối kháng Bacillus amyloliquefaciens và bổ sung phân bón cân đối Canxi - Kali.',
    'Chọn giống đào ít mẫn cảm, trồng ở nơi chắn gió mạnh (gió cát gây xước lá giúp vi khuẩn xâm nhập).'
),
(
    'Peach',
    'Peach___healthy',
    'Lá đào khỏe mạnh (Healthy)',
    'Healthy',
    'Khỏe mạnh',
    0,
    'Lá đào xanh khỏe, không có vết đốm thủng hay xoăn lá. Duy trì chế độ tỉa cành thông thoáng.',
    'Không sử dụng thuốc BVTV hóa học khi cây khỏe mạnh.',
    'Bón phân hữu cơ ủ nấm Trichoderma quanh gốc đầu mùa sinh trưởng.',
    'Vệ sinh vườn sạch cỏ dại, theo dõi kỹ các đợt mưa gió đầu xuân.'
),

-- ============================================================================
-- 8. PEPPER (ỚT CHUÔNG / ỚT - 2 LỚP)
-- ============================================================================
(
    'Pepper',
    'Pepper___Bacterial_spot',
    'Bệnh đốm vi khuẩn ớt (Xanthomonas euvesicatoria)',
    'Bacteria',
    'Trung bình',
    7,
    'Tỉa bỏ các lá đốm nâu sũng nước rụng sớm; ngừng ngay tưới phun mưa và không đi vào ruộng khi lá còn ướt.',
    'Phun phối hợp Copper Hydroxide (Kocide 53.8DF) + Mancozeb hoặc Kasugamycin 2L. Thời gian cách ly (PHI): 7 ngày.',
    'Phun chế phẩm Bacillus subtilis hoặc Bacillus amyloliquefaciens kết hợp dịch chiết thảo mộc.',
    'Xử lý hạt giống trước khi gieo, sử dụng màng phủ nông nghiệp chống bắn đất và luân canh với cây họ Hòa thảo.'
),
(
    'Pepper',
    'Pepper___healthy',
    'Lá ớt chuông khỏe mạnh (Healthy)',
    'Healthy',
    'Khỏe mạnh',
    0,
    'Cây ớt sinh trưởng khỏe mạnh, bộ lá xanh bóng. Tiếp tục tưới gốc giữ ẩm đều và bổ sung Canxi - Bo giai đoạn nuôi quả.',
    'Không dùng thuốc hóa học khi cây khỏe mạnh.',
    'Tưới gốc chế phẩm Trichoderma định kỳ giúp phòng ngừa bệnh héo rũ và thối rễ.',
    'Duy trì màng phủ luống, thoát nước tốt vào mùa mưa và kiểm tra bọ trĩ/rầy mềm.'
),

-- ============================================================================
-- 9. POTATO (KHOAI TÂY - 3 LỚP)
-- ============================================================================
(
    'Potato',
    'Potato___Early_blight',
    'Bệnh đốm vòng khoai tây (Alternaria solani)',
    'Fungi',
    'Nhẹ',
    7,
    'Tỉa bỏ các lá tầng dưới xuất hiện vết đốm nâu đồng tâm; bổ sung phân bón lá giàu Kali và vi lượng.',
    'Phun Difenoconazole 250EC (Score 250EC, liều 10ml/16L), Chlorothalonil 75WP hoặc Mancozeb 80WP khi bệnh chớm xuất hiện. Thời gian cách ly (PHI): 7 ngày.',
    'Phun chế phẩm sinh học Bacillus subtilis kết hợp dịch chiết tỏi hoặc tinh dầu neem.',
    'Bón phân cân đối N-P-K, tránh để cây thiếu dinh dưỡng ở giai đoạn phình củ và luân canh 2-3 vụ.'
),
(
    'Potato',
    'Potato___Late_blight',
    'Bệnh mốc sương khoai tây (Phytophthora infestans)',
    'Oomycete',
    'Nghiêm trọng',
    14,
    'Thu gom toàn bộ thân lá thối đen đem đốt hoặc chôn sâu với vôi bột; vun cao luống tránh bào tử rửa trôi xuống củ.',
    'Phun phòng trước khép tán bằng Mancozeb/Chlorothalonil; khi chớm bệnh phun dập dịch nội hấp Dimethomorph + Mancozeb (Acrobat MZ, 40g/16L), Cymoxanil + Mancozeb hoặc Fluopicolide + Propamocarb. Thời gian cách ly (PHI): 14 ngày.',
    'Tưới gốc và phun lá bằng chế phẩm Trichoderma viride kết hợp Pseudomonas fluorescens.',
    'Sử dụng củ giống sạch bệnh (ưu tiên giống kháng mốc sương KT6/KT1), cắt thân lá trước thu hoạch 10-14 ngày để vỏ củ hóa bần.'
),
(
    'Potato',
    'Potato___healthy',
    'Lá khoai tây khỏe mạnh (Healthy)',
    'Healthy',
    'Khỏe mạnh',
    0,
    'Ruộng khoai tây xanh tốt, không có dấu hiệu mốc sương hay đốm vòng. Tiếp tục vun luống giữ ẩm hợp lý.',
    'Không phun thuốc BVTV hóa học khi cây khỏe mạnh (chỉ theo dõi sát nếu trời mưa phùn ẩm < 26°C liên tục 2-3 ngày).',
    'Bổ sung phân hữu cơ vi sinh chứa Trichoderma để bảo vệ vùng củ.',
    'Giữ rãnh thoát nước tốt, thăm ruộng đều đặn vào sáng sớm giai đoạn cây sắp khép tán.'
),

-- ============================================================================
-- 10. RASPBERRY (MÂM XÔI - 1 LỚP)
-- ============================================================================
(
    'Raspberry',
    'Raspberry___healthy',
    'Lá mâm xôi khỏe mạnh (Healthy)',
    'Healthy',
    'Khỏe mạnh',
    0,
    'Lá và cành mâm xôi khỏe mạnh, quang hợp tốt. Duy trì buộc giàn gọn gàng và tưới nhỏ giọt vùng gốc.',
    'Không cần phun thuốc hóa học khi cây khỏe mạnh.',
    'Ủ gốc bằng phân hữu cơ kết hợp nấm Trichoderma để bảo vệ bộ rễ khỏi nấm Phytophthora.',
    'Tỉa bỏ cành già đã cho quả sau thu hoạch, giữ hàng thông thoáng hạn chế thối quả Botrytis.'
),

-- ============================================================================
-- 11. SOYBEAN (ĐẬU TƯƠNG - 1 LỚP PLANTVILLAGE + 3 BỆNH LÁ PHỔ BIẾN)
-- ============================================================================
(
    'Soybean',
    'Soybean___healthy',
    'Lá đậu tương khỏe mạnh (Healthy)',
    'Healthy',
    'Khỏe mạnh',
    0,
    'Bộ lá đậu tương xanh khỏe, nốt sần cố định đạm phát triển tốt. Duy trì giữ ẩm hợp lý giai đoạn ra hoa và làm hạt.',
    'Không sử dụng thuốc hóa học khi ruộng đậu tương khỏe mạnh.',
    'Xử lý hạt giống bằng vi khuẩn nốt sần Rhizobium và bổ sung chế phẩm Trichoderma vào đất.',
    'Luân canh với lúa nước hoặc ngô, thăm ruộng định kỳ từ giai đoạn R1-R5 (ra hoa đến chắc hạt).'
),
(
    'Soybean',
    'Soybean___Frogeye_leaf_spot',
    'Bệnh đốm mắt ếch đậu tương (Cercospora sojina)',
    'Fungi',
    'Trung bình',
    14,
    'Kiểm tra tầng lá trên từ giai đoạn R1-R3 (vết đốm tròn tâm xám nhạt viền nâu đỏ tía); giữ ruộng thoát nước tốt.',
    'Khi bệnh vượt ngưỡng gây hại ở giai đoạn R3 (tạo quả), phun luân phiên nhóm hoạt chất DMI (Difenoconazole/Propiconazole) hoặc SDHI + QoI (Azoxystrobin + Difenoconazole) theo nhãn thuốc đăng ký tại VN để tránh nấm kháng QoI. Thời gian cách ly (PHI): 14 ngày.',
    'Phun chế phẩm sinh học Bacillus subtilis và tăng cường phân bón lá giàu Kali - Silic.',
    'Trồng giống đậu tương kháng đốm mắt ếch, luân canh 1-2 năm với cây họ Hòa thảo và cày vùi tàn dư sau thu hoạch.'
),
(
    'Soybean',
    'Soybean___Septoria_brown_spot',
    'Bệnh đốm nâu đậu tương (Septoria glycines)',
    'Fungi',
    'Nhẹ',
    14,
    'Vết bệnh đốm nâu nhỏ thường xuất hiện ở lá tầng dưới sau mưa rào; nếu chỉ ở tầng lá gốc thì chưa cần phun thuốc.',
    'Chỉ can thiệp hóa học nếu bệnh lan mạnh lên tầng lá giữa/trên giai đoạn R3-R5 bằng Azoxystrobin, Difenoconazole hoặc Mancozeb theo khuyến cáo nhãn. Thời gian cách ly (PHI): 14 ngày.',
    'Sử dụng chế phẩm vi sinh phân giải tàn dư thực vật chứa Trichoderma sau vụ thu hoạch.',
    'Luân canh với ngô hoặc lúa, tránh gieo quá dày để gió làm khô nhanh tầng lá gốc.'
),
(
    'Soybean',
    'Soybean___Soybean_rust',
    'Bệnh gỉ sắt đậu tương (Phakopsora pachyrhizi)',
    'Fungi',
    'Nghiêm trọng',
    14,
    'Kiểm tra kỹ mặt dưới lá tầng thấp tìm các ổ bào tử nhỏ màu nâu vàng; bệnh lây cực nhanh trong điều kiện ẩm ướt nên cần dập dịch sớm.',
    'Phun sớm khi bệnh mới xuất hiện bằng Hexaconazole, Tebuconazole + Trifloxystrobin hoặc Azoxystrobin + Difenoconazole. Thời gian cách ly (PHI): 14 ngày.',
    'Kết hợp phun chế phẩm đối kháng Bacillus subtilis khi bệnh ở mức rất nhẹ và bổ sung Kali.',
    'Gieo trồng tập trung đúng thời vụ, chọn giống ngắn ngày chống chịu gỉ sắt và diệt cỏ ký chủ phụ quanh bờ.'
),

-- ============================================================================
-- 12. SQUASH / CUCURBITS (BÍ / HỌ BẦU BÍ - 1 LỚP)
-- ============================================================================
(
    'Squash',
    'Squash___Powdery_mildew',
    'Bệnh phấn trắng họ bầu bí (Podosphaera xanthii / Erysiphe cichoracearum)',
    'Fungi',
    'Trung bình',
    7,
    'Cắt tỉa ngay các lá già sát gốc phủ lớp phấn trắng dày; tăng cường thông thoáng giàn và ngừng bón thừa phân đạm.',
    'Phun luân phiên thuốc gốc Lưu huỳnh (Sulfur 80WG), Azoxystrobin + Difenoconazole (Amistar Top) hoặc Myclobutanil, phun kỹ cả mặt trên và mặt dưới lá. Thời gian cách ly (PHI): 7 ngày.',
    'Phun Kali Bicarbonate (KHCO3 0.5%), dầu neem (Azadirachtin), dầu khoáng sinh học hoặc Bacillus subtilis vào chiều mát.',
    'Trồng giống bầu bí kháng phấn trắng, tưới gốc nhỏ giọt và không phun lưu huỳnh khi trời nắng gắt trên 32°C.'
),

-- ============================================================================
-- 13. STRAWBERRY (DÂU TÂY - 2 LỚP)
-- ============================================================================
(
    'Strawberry',
    'Strawberry___Leaf_scorch',
    'Bệnh cháy lá dâu tây (Diplocarpon earliana)',
    'Fungi',
    'Trung bình',
    7,
    'Cắt bỏ và tiêu hủy các lá già có đốm tím sẫm không đều lan rộng cháy khô mép lá; không tưới phun mưa lên tán.',
    'Phun luân phiên Captan, Azoxystrobin + Difenoconazole hoặc thuốc gốc Đồng (Copper Hydroxide) vào giai đoạn trước khi quả chín. Thời gian cách ly (PHI): 7 ngày.',
    'Phun chế phẩm Bacillus subtilis kết hợp nấm Trichoderma tưới gốc để tăng sức khỏe bộ lá.',
    'Trồng cây giống sạch bệnh, phủ màng nilon/rơm sạch trên luống, trồng mật độ thoáng và tưới nhỏ giọt.'
),
(
    'Strawberry',
    'Strawberry___healthy',
    'Lá dâu tây khỏe mạnh (Healthy)',
    'Healthy',
    'Khỏe mạnh',
    0,
    'Lá dâu tây xanh mướt, không có đốm cháy hay mốc xám. Duy trì tỉa lá già chân gốc định kỳ.',
    'Không sử dụng thuốc hóa học khi vườn dâu tây khỏe mạnh (đặc biệt do dâu tây thu hái quả liên tục).',
    'Bổ sung nấm đối kháng Trichoderma định kỳ vùng rễ và phân bón hữu cơ sinh học.',
    'Giữ luống thoát nước tốt, thông gió nhà màng và kiểm tra mặt dưới lá phòng nhện đỏ/phấn trắng.'
),

-- ============================================================================
-- 14. TOMATO (CÀ CHUA - 10 LỚP ĐẦY ĐỦ)
-- ============================================================================
(
    'Tomato',
    'Tomato___Bacterial_spot',
    'Bệnh đốm vi khuẩn cà chua (Xanthomonas spp.)',
    'Bacteria',
    'Trung bình',
    7,
    'Ngừng tưới phun mưa để tránh bắn nước lây vi khuẩn; tỉa lá bệnh và khử trùng kéo cắt tỉa bằng cồn 70 độ.',
    'Phun thuốc gốc Đồng (Copper Hydroxide 77WP - Kocide, 30g/16L) kết hợp Mancozeb hoặc Kasugamycin 2L. Thời gian cách ly (PHI): 7 ngày.',
    'Phun vi khuẩn đối kháng Bacillus amyloliquefaciens hoặc xạ khuẩn Streptomyces lydicus.',
    'Xử lý hạt giống bằng nước ấm 50°C trong 25 phút trước gieo; không chăm sóc vườn khi tán lá còn ướt sương.'
),
(
    'Tomato',
    'Tomato___Early_blight',
    'Bệnh đốm vòng cà chua (Alternaria solani)',
    'Fungi',
    'Trung bình',
    7,
    'Cắt tỉa toàn bộ lá già sát mặt đất có vết đốm nâu vòng tròn đồng tâm; dọn sạch tàn dư quanh gốc.',
    'Phun Azoxystrobin + Difenoconazole (Amistar Top 325SC, 15ml/16L), Chlorothalonil 75WP hoặc Mancozeb 80WP. Thời gian cách ly (PHI): 7 ngày.',
    'Sử dụng dịch chiết tỏi 2%, tinh dầu neem kết hợp nấm đối kháng Chaetomium cupreum hoặc Bacillus subtilis.',
    'Luân canh 2-3 năm với cây khác họ Cà, phủ nilon mặt luống và bón tăng cường Kali - Canxi giúp cứng vách tế bào.'
),
(
    'Tomato',
    'Tomato___Late_blight',
    'Bệnh mốc sương cà chua (Phytophthora infestans)',
    'Oomycete',
    'Nghiêm trọng',
    7,
    'Tỉa bỏ ngay các lá và chùm quả thối sũng đem tiêu hủy xa vườn; ngừng bón đạm; tuyệt đối không tưới phun mưa chiều tối.',
    'Phun luân phiên Metalaxyl-M + Mancozeb (Ridomil Gold 68WG, 50g/16L), Dimethomorph + Mancozeb hoặc Cymoxanil + Famoxadone. Thời gian cách ly (PHI): 7 ngày.',
    'Phun chế phẩm nấm đối kháng Trichoderma asperellum (10^8 bào tử/g) kết hợp Bacillus subtilis định kỳ 7 ngày/lần.',
    'Chọn giống kháng bệnh, trồng mật độ thoáng, phủ màng nilon mặt luống và thoát nước triệt để khi trời mưa ẩm.'
),
(
    'Tomato',
    'Tomato___Leaf_Mold',
    'Bệnh mốc lá cà chua (Passalora fulva / Cladosporium fulvum)',
    'Fungi',
    'Trung bình',
    7,
    'Hạ độ ẩm nhà màng xuống dưới 85% bằng cách mở thông gió tối đa; tỉa bớt lá già tầng dưới có lớp mốc xanh ô-liu mặt dưới lá.',
    'Phun Chlorothalonil 75WP, Difenoconazole + Azoxystrobin hoặc Copper Hydroxide phủ kỹ mặt dưới lá. Thời gian cách ly (PHI): 7 ngày.',
    'Phun chế phẩm sinh học Bacillus subtilis và tăng cường đối lưu không khí trong nhà lưới.',
    'Trồng giống cà chua kháng gen Cf, tưới nhỏ giọt buổi sáng để lá khô hoàn toàn trước khi trời tối.'
),
(
    'Tomato',
    'Tomato___Septoria_leaf_spot',
    'Bệnh đốm lá Septoria cà chua (Septoria lycopersici)',
    'Fungi',
    'Trung bình',
    7,
    'Tỉa bỏ ngay lá tầng dưới có nhiều đốm tròn nhỏ tâm xám trắng chấm đen li ti ở giữa; không để lá chạm mặt đất.',
    'Phun luân phiên Chlorothalonil 75WP, Mancozeb 80WP hoặc Azoxystrobin theo đúng liều khuyến cáo trên nhãn. Thời gian cách ly (PHI): 7 ngày.',
    'Phun thuốc gốc Đồng sinh học kết hợp Bacillus subtilis và bón cân đối dinh dưỡng.',
    'Làm giàn leo cao, phủ rơm/nilon chống bùn bắn, dọn sạch cỏ họ Cà quanh ruộng và luân canh 2-3 vụ.'
),
(
    'Tomato',
    'Tomato___Spider_mites_Two-spotted_spider_mite',
    'Nhện đỏ hai chấm hại cà chua (Tetranychus urticae)',
    'Mite',
    'Trung bình',
    7,
    'Kiểm tra kỹ mặt dưới lá lốm đốm vàng bạc và tơ mịn; tỉa bỏ lá bị hại nặng; tránh phun thuốc trừ sâu phổ rộng diệt thiên địch.',
    'Phun luân phiên thuốc trừ nhện chuyên dụng chứa hoạt chất Abamectin, Spiromesifen hoặc Bifenazate tập trung ướt đều mặt dưới lá. Thời gian cách ly (PHI): 7 ngày.',
    'Phun dầu khoáng sinh học (Horticultural Oil), xà phòng diệt côn trùng (Insecticidal Soap), tinh dầu neem hoặc thả nhện bắt mồi Phytoseiulus persimilis.',
    'Giữ ẩm độ hợp lý tránh khô hạn kéo dài, hạn chế bụi bám trên lá và không lạm dụng thuốc nhóm Pyrethroid.'
),
(
    'Tomato',
    'Tomato___Target_Spot',
    'Bệnh đốm bia / đốm mắt cua cà chua (Corynespora cassiicola)',
    'Fungi',
    'Trung bình',
    7,
    'Cắt tỉa lá tầng dưới có vết đốm nâu đồng tâm nhỏ và quả bị lõm; mở thoáng tán để giảm ẩm độ trong luống.',
    'Phun luân phiên Chlorothalonil, Mancozeb hoặc Azoxystrobin + Difenoconazole (luân phiên mã FRAC để chống kháng). Thời gian cách ly (PHI): 7 ngày.',
    'Phun chế phẩm Bacillus subtilis kết hợp nấm đối kháng Trichoderma vào chiều mát.',
    'Tránh tưới phun mưa, bón đủ Kali - Canxi, vệ sinh tàn dư cây bệnh cuối vụ và luân canh khác họ.'
),
(
    'Tomato',
    'Tomato___Tomato_Yellow_Leaf_Curl_Virus',
    'Bệnh xoăn vàng lá cà chua do Virus (TYLCV)',
    'Virus',
    'Nghiêm trọng',
    7,
    'Bệnh do Virus hiện CHƯA CÓ THUỐC ĐẶC TRỊ; cần nhổ bỏ ngay cây bị xoăn ngọn nặng cho vào bao kín tiêu hủy để chặn nguồn lây.',
    'Không phun thuốc trừ nấm/kháng sinh. Phun trừ bọ phấn trắng (Bemisia tabaci - môi giới truyền virus) bằng Dinotefuran, Pymetrozine hoặc Spirotetramat theo nhãn. Thời gian cách ly (PHI): 7 ngày.',
    'Treo bẫy dính màu vàng mật độ dày, phun tinh dầu neem hoặc dầu khoáng sinh học xua đuổi bọ phấn trắng.',
    'Dùng giống cà chua kháng TYLCV, che lưới chắn côn trùng (50 mesh) giai đoạn vườn ươm và phủ nilon mặt bạc phản quang.'
),
(
    'Tomato',
    'Tomato___Tomato_mosaic_virus',
    'Bệnh khảm lá cà chua do Virus (ToMV)',
    'Virus',
    'Nghiêm trọng',
    0,
    'Nhổ bỏ tiêu hủy ngay cây có triệu chứng lá khảm loang xanh vàng, biến dạng dương xỉ; rửa tay bằng xà phòng và khử trùng dao kéo bằng sữa tươi 10% hoặc cồn trước khi chạm cây khỏe.',
    'Bệnh do Virus KHÔNG CÓ THUỐC HÓA HỌC ĐẶC TRỊ; tuyệt đối không phun thuốc trừ nấm gây lãng phí và độc hại. Thời gian cách ly (PHI): 0 ngày.',
    'Phun bổ sung phân bón lá vi lượng + dịch chiết rong biển giúp các cây khỏe lân cận tăng sức chống chịu.',
    'Dùng hạt giống sạch bệnh có chứng nhận, chọn giống kháng gen Tm-2^2 và cấm hút thuốc lá khi chăm sóc vườn cà chua.'
),
(
    'Tomato',
    'Tomato___healthy',
    'Lá cà chua khỏe mạnh (Healthy)',
    'Healthy',
    'Khỏe mạnh',
    0,
    'Cây cà chua sinh trưởng tốt, bộ lá xanh đều không có đốm bệnh hay xoăn ngọn. Duy trì tưới gốc đều đặn và tỉa chồi nách.',
    'Không sử dụng thuốc bảo vệ thực vật hóa học khi cây khỏe mạnh.',
    'Định kỳ tưới gốc chế phẩm Trichoderma hoặc bón phân hữu cơ vi sinh để bảo vệ rễ.',
    'Giữ thông thoáng tán lá, treo bẫy dính vàng giám sát bọ phấn trắng và thăm vườn 3 ngày/lần.'
),

-- ============================================================================
-- 15. FALLBACK CHUNG CHO CÂY KHỎE MẠNH
-- ============================================================================
(
    'Healthy',
    'Healthy',
    'Cây trồng khỏe mạnh (Không phát hiện dấu hiệu bệnh lý)',
    'Healthy',
    'Khỏe mạnh',
    0,
    'Phiến lá xanh tốt, quang hợp bình thường. Tiếp tục duy trì chế độ tưới nước và dinh dưỡng hiện tại.',
    'Không sử dụng thuốc bảo vệ thực vật hóa học khi cây khỏe mạnh để bảo vệ thiên địch và môi trường.',
    'Có thể phun định kỳ phân bón lá sinh học, dịch trùn quế hoặc nấm Trichoderma ủ gốc 1 tháng/lần để tăng đề kháng.',
    'Thăm đồng định kỳ 3-5 ngày/lần, giữ vệ sinh đồng ruộng và theo dõi dự báo thời tiết.'
);
