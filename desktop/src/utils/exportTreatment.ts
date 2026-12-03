import { OfflineSQLiteTreatment, OnlineRAGTreatment } from '../types/diagnosis';

export interface TreatmentExportPayload {
  cropName: string;
  diseaseName: string;
  diseaseVi: string;
  confidence?: number;
  severityPercentage: number;
  severityLevel: string;
  activeSource: string;
  userNotes?: string;
  createdAt?: string;
  maskOverlayBase64?: string | null;
  onlineRagTreatment?: OnlineRAGTreatment | null;
  offlineTreatment?: OfflineSQLiteTreatment | null;
}

function escapeHtml(raw: string): string {
  return String(raw || '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function formatViDate(iso?: string): string {
  const date = iso ? new Date(iso) : new Date();
  if (Number.isNaN(date.getTime())) return new Date().toLocaleString('vi-VN');
  return date.toLocaleString('vi-VN', {
    hour12: false,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  });
}

function buildFilename(cropName: string, ext: 'png' | 'pdf'): string {
  const safeCrop = (cropName || 'cay-trong')
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-|-$/g, '');
  const now = new Date();
  const stamp = `${now.getFullYear()}${String(now.getMonth() + 1).padStart(2, '0')}${String(
    now.getDate()
  ).padStart(2, '0')}-${String(now.getHours()).padStart(2, '0')}${String(
    now.getMinutes()
  ).padStart(2, '0')}`;
  return `phac-do-${safeCrop}-${stamp}.${ext}`;
}

/**
 * Xuất phác đồ điều trị ra PDF chuẩn A4 (hỗ trợ đầy đủ tiếng Việt UTF-8, ảnh mặt nạ U-Net, bảng thuốc + PHI).
 * Sử dụng cửa sổ in chuyên dụng với `@media print` để tạo PDF vector sắc nét, không lỗi font dấu tiếng Việt.
 */
export function exportTreatmentToPDF(data: TreatmentExportPayload): void {
  const rag = data.onlineRagTreatment;
  const off = data.offlineTreatment;
  const dateStr = formatViDate(data.createdAt);
  const confStr =
    typeof data.confidence === 'number' ? `${(data.confidence * 100).toFixed(1)}%` : 'N/A';

  const immediateHtml = rag?.immediate_actions?.length
    ? `<ul>${rag.immediate_actions.map((a) => `<li>${escapeHtml(a)}</li>`).join('')}</ul>`
    : `<p>Xử lý theo mức độ tổn thương ${data.severityPercentage.toFixed(1)}% (${escapeHtml(
        data.severityLevel
      )}).</p>`;

  const chemHtml = rag?.chemical_treatments?.length
    ? `<table>
        <thead>
          <tr>
            <th>Hoạt chất</th>
            <th>Sản phẩm khuyến nghị</th>
            <th>Liều lượng / Cách phun</th>
            <th>Cách ly (PHI)</th>
          </tr>
        </thead>
        <tbody>
          ${rag.chemical_treatments
            .map(
              (c) => `<tr>
              <td><strong>${escapeHtml(c.active_ingredient)}</strong></td>
              <td>${escapeHtml(c.product_name)}</td>
              <td>${escapeHtml(c.dosage)}</td>
              <td><strong>${c.pre_harvest_interval_days} ngày</strong></td>
            </tr>`
            )
            .join('')}
        </tbody>
      </table>`
    : off?.chemical_treatment
      ? `<p>${escapeHtml(off.chemical_treatment)}${
          off.pre_harvest_interval_days
            ? ` <strong>(PHI: ${off.pre_harvest_interval_days} ngày)</strong>`
            : ''
        }</p>`
      : `<p>Không yêu cầu sử dụng thuốc hóa học.</p>`;

  const bioHtml = rag?.biological_treatments?.length
    ? `<ul>${rag.biological_treatments
        .map((b) => `<li><strong>${escapeHtml(b.method)}:</strong> ${escapeHtml(b.description)}</li>`)
        .join('')}</ul>`
    : off?.biological_treatment
      ? `<p>${escapeHtml(off.biological_treatment)}</p>`
      : `<p>Áp dụng chế phẩm sinh học đối kháng theo khuyến cáo địa phương.</p>`;

  const prevHtml = rag?.prevention_guidelines?.length
    ? `<ul>${rag.prevention_guidelines.map((p) => `<li>${escapeHtml(p)}</li>`).join('')}</ul>`
    : off?.preventive_measures
      ? `<p>${escapeHtml(off.preventive_measures)}</p>`
      : `<p>Giữ vườn thông thoáng, luân canh cây trồng và thăm đồng định kỳ.</p>`;

  const sourcesHtml = rag?.source_documents?.length
    ? `<div class="section">
        <h3>5. Nguồn tài liệu tham khảo</h3>
        <ul class="sources">${rag.source_documents
          .map((s) => `<li>${escapeHtml(s)}</li>`)
          .join('')}</ul>
      </div>`
    : '';

  const html = `<!DOCTYPE html>
<html lang="vi">
<head>
  <meta charset="UTF-8" />
  <title>${escapeHtml(buildFilename(data.cropName, 'pdf'))}</title>
  <style>
    @page { size: A4; margin: 14mm; }
    * { box-sizing: border-box; }
    body {
      font-family: "Segoe UI", Arial, Helvetica, sans-serif;
      color: #0f172a;
      margin: 0;
      padding: 20px;
      line-height: 1.5;
      font-size: 13px;
    }
    .header {
      display: flex;
      justify-content: space-between;
      align-items: center;
      border-bottom: 3px solid #047857;
      padding-bottom: 12px;
      margin-bottom: 16px;
    }
    .brand h1 { margin: 0; font-size: 20px; color: #065f46; }
    .brand p { margin: 2px 0 0; font-size: 12px; color: #475569; }
    .meta { text-align: right; font-size: 11px; color: #475569; }
    .summary {
      display: flex;
      gap: 16px;
      background: #f8fafc;
      border: 1px solid #cbd5e1;
      border-radius: 10px;
      padding: 14px;
      margin-bottom: 16px;
    }
    .summary img {
      width: 140px;
      height: 140px;
      object-fit: cover;
      border-radius: 8px;
      border: 1px solid #cbd5e1;
      flex-shrink: 0;
    }
    .summary-info { flex: 1; }
    .summary-info h2 { margin: 0 0 6px; font-size: 17px; color: #0f172a; }
    .badges { display: flex; flex-wrap: wrap; gap: 8px; margin: 8px 0; }
    .badge {
      display: inline-block;
      padding: 3px 10px;
      border-radius: 999px;
      font-size: 11px;
      font-weight: 600;
      background: #ecfdf5;
      color: #065f46;
      border: 1px solid #a7f3d0;
    }
    .badge-warn { background: #fffbeb; color: #92400e; border-color: #fde68a; }
    .section { margin-bottom: 14px; }
    .section h3 {
      margin: 0 0 6px;
      font-size: 14px;
      color: #065f46;
      border-left: 4px solid #10b981;
      padding-left: 8px;
    }
    ul { margin: 4px 0; padding-left: 20px; }
    li { margin-bottom: 4px; }
    table { width: 100%; border-collapse: collapse; margin-top: 6px; font-size: 12px; }
    th, td { border: 1px solid #cbd5e1; padding: 7px 8px; text-align: left; }
    th { background: #ecfdf5; color: #065f46; }
    .sources { font-size: 11px; color: #475569; }
    .footer {
      margin-top: 20px;
      padding-top: 10px;
      border-top: 1px dashed #cbd5e1;
      font-size: 11px;
      color: #64748b;
      display: flex;
      justify-content: space-between;
    }
  </style>
</head>
<body>
  <div class="header">
    <div class="brand">
      <h1>AgroScan AI — Phiếu Phác Đồ Điều Trị Bệnh Cây Trồng</h1>
      <p>Hệ thống Chẩn đoán Edge AI (SwinV2 38 lớp + U-Net) &amp; Hybrid RAG Nông học</p>
    </div>
    <div class="meta">
      <div><strong>Ngày lập:</strong> ${escapeHtml(dateStr)}</div>
      <div><strong>Nguồn tư vấn:</strong> ${escapeHtml(data.activeSource || 'AgroScan AI')}</div>
    </div>
  </div>

  <div class="summary">
    ${
      data.maskOverlayBase64
        ? `<img src="${data.maskOverlayBase64}" alt="Ảnh phân đoạn vết bệnh U-Net" />`
        : ''
    }
    <div class="summary-info">
      <h2>${escapeHtml(data.diseaseVi || data.diseaseName)}</h2>
      <div class="badges">
        <span class="badge">Cây trồng: ${escapeHtml(data.cropName)}</span>
        <span class="badge">Độ tin cậy: ${escapeHtml(confStr)}</span>
        <span class="badge badge-warn">Tổn thương lá (U-Net): ${data.severityPercentage.toFixed(1)}% (${escapeHtml(data.severityLevel)})</span>
      </div>
      ${
        data.userNotes
          ? `<p style="margin:6px 0 0;font-size:12px;color:#334155;"><strong>Ghi chú thực địa:</strong> ${escapeHtml(data.userNotes)}</p>`
          : ''
      }
    </div>
  </div>

  <div class="section">
    <h3>1. Hành động xử lý tức thời</h3>
    ${immediateHtml}
  </div>

  <div class="section">
    <h3>2. Phác đồ hóa học &amp; Thời gian cách ly (PHI)</h3>
    ${chemHtml}
  </div>

  <div class="section">
    <h3>3. Biện pháp sinh học (IPM)</h3>
    ${bioHtml}
  </div>

  <div class="section">
    <h3>4. Phòng ngừa tái phát</h3>
    ${prevHtml}
  </div>

  ${sourcesHtml}

  <div class="footer">
    <span>Lưu ý: Tuân thủ nguyên tắc 4 đúng và đối chiếu nhãn thuốc thuộc Danh mục Cục BVTV Việt Nam.</span>
    <span>AgroScan Edge AI</span>
  </div>
</body>
</html>`;

  const printWin = window.open('', '_blank', 'width=900,height=760');
  if (!printWin) {
    throw new Error('Trình duyệt đang chặn cửa sổ bật lên (Pop-up). Hãy cho phép pop-up để xuất PDF.');
  }
  printWin.document.open();
  printWin.document.write(html);
  printWin.document.close();
  printWin.focus();
  setTimeout(() => {
    printWin.print();
  }, 300);
}

function wrapLines(
  ctx: CanvasRenderingContext2D,
  text: string,
  maxWidth: number
): string[] {
  const words = String(text || '').split(/\s+/);
  const lines: string[] = [];
  let current = '';
  for (const w of words) {
    const candidate = current ? `${current} ${w}` : w;
    if (ctx.measureText(candidate).width > maxWidth && current) {
      lines.push(current);
      current = w;
    } else {
      current = candidate;
    }
  }
  if (current) lines.push(current);
  return lines;
}

function loadImage(src: string): Promise<HTMLImageElement | null> {
  return new Promise((resolve) => {
    const img = new Image();
    img.crossOrigin = 'anonymous';
    img.onload = () => resolve(img);
    img.onerror = () => resolve(null);
    img.src = src;
  });
}

/**
 * Xuất phiếu phác đồ điều trị trực tiếp ra file ảnh PNG độ phân giải cao (1080px, 100% offline).
 */
export async function exportTreatmentToImage(
  data: TreatmentExportPayload
): Promise<void> {
  const width = 1080;
  const pad = 44;
  const contentWidth = width - pad * 2;
  const rag = data.onlineRagTreatment;
  const off = data.offlineTreatment;

  const sections: Array<{ title: string; items: string[] }> = [
    {
      title: '1. Hành động xử lý tức thời',
      items: rag?.immediate_actions?.length
        ? rag.immediate_actions
        : [
            `Xử lý bệnh ${data.diseaseVi} theo mức độ tổn thương ${data.severityPercentage.toFixed(1)}% (${data.severityLevel}).`,
          ],
    },
    {
      title: '2. Phác đồ hóa học & Thời gian cách ly (PHI)',
      items: rag?.chemical_treatments?.length
        ? rag.chemical_treatments.map(
            (c) =>
              `${c.active_ingredient} (${c.product_name}) — ${c.dosage} [PHI: ${c.pre_harvest_interval_days} ngày]`
          )
        : off?.chemical_treatment
          ? [
              `${off.chemical_treatment}${
                off.pre_harvest_interval_days
                  ? ` [PHI: ${off.pre_harvest_interval_days} ngày]`
                  : ''
              }`,
            ]
          : ['Không yêu cầu sử dụng thuốc hóa học.'],
    },
    {
      title: '3. Biện pháp sinh học (IPM)',
      items: rag?.biological_treatments?.length
        ? rag.biological_treatments.map((b) => `${b.method}: ${b.description}`)
        : off?.biological_treatment
          ? [off.biological_treatment]
          : ['Áp dụng chế phẩm sinh học đối kháng theo khuyến cáo.'],
    },
    {
      title: '4. Phòng ngừa tái phát',
      items: rag?.prevention_guidelines?.length
        ? rag.prevention_guidelines
        : off?.preventive_measures
          ? [off.preventive_measures]
          : ['Giữ vườn thông thoáng và thăm đồng định kỳ.'],
    },
  ];

  // Đo chiều cao động trước khi vẽ để ảnh không bị cắt chữ
  const measureCanvas = document.createElement('canvas');
  const mctx = measureCanvas.getContext('2d');
  if (!mctx) {
    throw new Error('Trình duyệt không hỗ trợ Canvas 2D để xuất hình ảnh.');
  }
  mctx.font = '400 22px "Segoe UI", Arial, sans-serif';

  let estHeight = 390; // Header + Summary card
  for (const sec of sections) {
    estHeight += 48;
    for (const item of sec.items) {
      const wrapped = wrapLines(mctx, `• ${item}`, contentWidth - 28);
      estHeight += wrapped.length * 30 + 8;
    }
    estHeight += 18;
  }
  estHeight += 70; // Footer

  const canvas = document.createElement('canvas');
  canvas.width = width;
  canvas.height = Math.max(estHeight, 760);
  const ctx = canvas.getContext('2d')!;

  // Background
  ctx.fillStyle = '#ffffff';
  ctx.fillRect(0, 0, canvas.width, canvas.height);

  // Emerald header banner
  ctx.fillStyle = '#065f46';
  ctx.fillRect(0, 0, width, 118);
  ctx.fillStyle = '#ffffff';
  ctx.font = '700 30px "Segoe UI", Arial, sans-serif';
  ctx.fillText('AgroScan AI — Phiếu Phác Đồ Điều Trị', pad, 56);
  ctx.fillStyle = '#a7f3d0';
  ctx.font = '400 18px "Segoe UI", Arial, sans-serif';
  ctx.fillText(
    `Ngày lập: ${formatViDate(data.createdAt)}  |  Nguồn: ${data.activeSource || 'AgroScan AI'}`,
    pad,
    92
  );

  // Summary box
  const boxY = 142;
  const boxH = 196;
  ctx.fillStyle = '#f8fafc';
  ctx.strokeStyle = '#cbd5e1';
  ctx.lineWidth = 2;
  ctx.fillRect(pad, boxY, contentWidth, boxH);
  ctx.strokeRect(pad, boxY, contentWidth, boxH);

  let textX = pad + 22;
  if (data.maskOverlayBase64) {
    const img = await loadImage(data.maskOverlayBase64);
    if (img) {
      ctx.drawImage(img, pad + 18, boxY + 18, 160, 160);
      textX = pad + 198;
    }
  }

  ctx.fillStyle = '#0f172a';
  ctx.font = '700 26px "Segoe UI", Arial, sans-serif';
  const titleLines = wrapLines(ctx, data.diseaseVi || data.diseaseName, width - textX - pad - 16);
  titleLines.slice(0, 2).forEach((line, idx) => {
    ctx.fillText(line, textX, boxY + 52 + idx * 34);
  });

  const infoY = boxY + 125;
  ctx.fillStyle = '#065f46';
  ctx.font = '600 20px "Segoe UI", Arial, sans-serif';
  const confText =
    typeof data.confidence === 'number' ? `${(data.confidence * 100).toFixed(1)}%` : 'N/A';
  ctx.fillText(`Cây trồng: ${data.cropName}   •   Độ tin cậy: ${confText}`, textX, infoY);

  ctx.fillStyle = '#b45309';
  ctx.fillText(
    `Mức độ tổn thương lá (U-Net): ${data.severityPercentage.toFixed(1)}% (${data.severityLevel})`,
    textX,
    infoY + 34
  );

  // Sections
  let cursorY = boxY + boxH + 42;
  for (const sec of sections) {
    ctx.fillStyle = '#10b981';
    ctx.fillRect(pad, cursorY - 22, 6, 28);
    ctx.fillStyle = '#065f46';
    ctx.font = '700 23px "Segoe UI", Arial, sans-serif';
    ctx.fillText(sec.title, pad + 18, cursorY);
    cursorY += 34;

    ctx.fillStyle = '#1e293b';
    ctx.font = '400 21px "Segoe UI", Arial, sans-serif';
    for (const item of sec.items) {
      const wrapped = wrapLines(ctx, `• ${item}`, contentWidth - 28);
      for (const line of wrapped) {
        ctx.fillText(line, pad + 18, cursorY);
        cursorY += 30;
      }
      cursorY += 6;
    }
    cursorY += 16;
  }

  // Footer
  ctx.strokeStyle = '#e2e8f0';
  ctx.beginPath();
  ctx.moveTo(pad, canvas.height - 54);
  ctx.lineTo(width - pad, canvas.height - 54);
  ctx.stroke();

  ctx.fillStyle = '#64748b';
  ctx.font = '400 16px "Segoe UI", Arial, sans-serif';
  ctx.fillText(
    'Lưu ý: Tuân thủ nguyên tắc 4 đúng và đối chiếu nhãn thuốc thuộc Danh mục Cục BVTV Việt Nam.',
    pad,
    canvas.height - 24
  );

  const pngUrl = canvas.toDataURL('image/png');
  const link = document.createElement('a');
  link.href = pngUrl;
  link.download = buildFilename(data.cropName, 'png');
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
}
