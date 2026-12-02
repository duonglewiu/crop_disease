import { getOfflineTreatment } from '../database/sqlite_client';

export type NetworkMode = 'hybrid' | 'online' | 'offline';

export interface HybridTreatmentRequest {
  cropName: string;
  diseaseName: string;
  severityPercentage: number;
  networkMode?: NetworkMode;
  userNotes?: string;
  apiBaseUrl?: string;
  ollamaBaseUrl?: string;
  ollamaModel?: string;
}

/**
 * Tầng 2 (Offline Edge SLM): Gọi trực tiếp Ollama cục bộ (100% không cần Internet)
 * để cá nhân hóa phác đồ JSON dựa chặt trên bản ghi SQLite chuẩn + Severity %.
 */
async function generateLocalOllamaTreatment(
  req: HybridTreatmentRequest,
  sqliteRow: Record<string, any>
): Promise<any | null> {
  const ollamaBase = (
    req.ollamaBaseUrl ||
    process.env.OLLAMA_BASE_URL ||
    'http://127.0.0.1:11434/v1'
  ).replace(/\/+$/, '');
  const model = req.ollamaModel || process.env.OLLAMA_MODEL || 'qwen2.5:1.5b';
  const phiDays = Number(sqliteRow.pre_harvest_interval_days ?? 0);
  const isHealthy =
    req.severityPercentage <= 0 ||
    String(sqliteRow.pathogen_type || '').toLowerCase() === 'healthy';
  const severityLevel =
    req.severityPercentage <= 0
      ? 'Khỏe mạnh (0%)'
      : req.severityPercentage < 15
      ? 'Nhẹ (<15%)'
      : req.severityPercentage <= 40
      ? 'Trung bình (15% - 40%)'
      : 'Nghiêm trọng (>40%)';

  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 30000);

  try {
    const res = await fetch(`${ollamaBase}/chat/completions`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        model,
        temperature: 0.15,
        response_format: { type: 'json_object' },
        messages: [
          {
            role: 'system',
            content:
              'Bạn là chuyên gia BVTV chạy ngoại tuyến. Chỉ dùng dữ liệu từ bản ghi SQLite chuẩn, cá nhân hóa theo Severity % và CHỈ trả về JSON hợp lệ gồm các khóa: crop_name, disease_name, severity_level, immediate_actions (mảng chuỗi), chemical_treatments (mảng {active_ingredient, product_name, dosage, pre_harvest_interval_days}), biological_treatments (mảng {method, description}), prevention_guidelines (mảng chuỗi). Nếu cây khỏe mạnh, để chemical_treatments là [].',
          },
          {
            role: 'user',
            content: `Cây: ${sqliteRow.crop_name} | Bệnh: ${sqliteRow.vietnamese_name} | Severity: ${req.severityPercentage}% (${severityLevel}) | Ghi chú: ${req.userNotes || 'Không có'}.\nSQLite gốc:\n- PHI: ${phiDays} ngày\n- Xử lý ngay: ${sqliteRow.immediate_actions}\n- Hóa học: ${sqliteRow.chemical_treatment}\n- Sinh học: ${sqliteRow.biological_treatment}\n- Phòng ngừa: ${sqliteRow.preventive_measures}`,
          },
        ],
      }),
      signal: controller.signal,
    });
    clearTimeout(timeout);
    if (!res.ok) return null;

    const payload: any = await res.json();
    const content = payload?.choices?.[0]?.message?.content;
    if (!content) return null;
    const parsed = JSON.parse(content);

    return {
      crop_name: parsed.crop_name || sqliteRow.crop_name || req.cropName,
      disease_name: parsed.disease_name || sqliteRow.vietnamese_name || req.diseaseName,
      severity_level: severityLevel,
      immediate_actions:
        Array.isArray(parsed.immediate_actions) && parsed.immediate_actions.length > 0
          ? parsed.immediate_actions.slice(0, 4)
          : [sqliteRow.immediate_actions || 'Vệ sinh tán lá và theo dõi vườn.'],
      chemical_treatments: isHealthy || phiDays === 0
        ? []
        : Array.isArray(parsed.chemical_treatments) && parsed.chemical_treatments.length > 0
        ? parsed.chemical_treatments.slice(0, 3).map((c: any) => {
            const matchedPhi = String(c.pre_harvest_interval_days ?? '').match(/\d+/);
            const parsedPhi = matchedPhi ? Number(matchedPhi[0]) : phiDays;
            return {
              active_ingredient: c.active_ingredient || 'Theo phác đồ SQLite',
              product_name: c.product_name || c.active_ingredient || 'Thuốc BVTV chuẩn',
              dosage: c.dosage || sqliteRow.chemical_treatment,
              pre_harvest_interval_days: Math.max(parsedPhi, phiDays),
            };
          })
        : [
            {
              active_ingredient: 'Theo phác đồ SQLite',
              product_name: 'Thuốc BVTV khuyến nghị (SQLite Offline)',
              dosage: sqliteRow.chemical_treatment,
              pre_harvest_interval_days: phiDays,
            },
          ],
      biological_treatments:
        Array.isArray(parsed.biological_treatments) && parsed.biological_treatments.length > 0
          ? parsed.biological_treatments.slice(0, 3)
          : [{ method: 'Sinh học (SQLite)', description: sqliteRow.biological_treatment }],
      prevention_guidelines:
        Array.isArray(parsed.prevention_guidelines) && parsed.prevention_guidelines.length > 0
          ? parsed.prevention_guidelines.slice(0, 4)
          : [sqliteRow.preventive_measures],
      source_documents: [
        `[Offline SLM | ${model}] SQLite (${sqliteRow.disease_name}) — Cá nhân hóa theo Severity ${req.severityPercentage.toFixed(1)}%`,
      ],
    };
  } catch {
    clearTimeout(timeout);
    return null;
  }
}

/**
 * Bộ định tuyến 3 tầng thích ứng (Cloud RAG -> Local Edge SLM Ollama + SQLite -> Static SQLite):
 * 1. Online / Hybrid (có mạng): FastAPI Cloud RAG + ChromaDB + OpenRouter.
 * 2. Offline / Mất mạng (có Ollama cục bộ): Local SLM `qwen2.5:1.5b` cá nhân hóa trên bản ghi SQLite chuẩn.
 * 3. Offline thuần (không bật Ollama): Trả ngay bản ghi tĩnh từ SQLite (`better-sqlite3`, < 5ms).
 */
export async function resolveHybridTreatment(req: HybridTreatmentRequest) {
  const mode: NetworkMode = req.networkMode || 'hybrid';
  const baseUrl = req.apiBaseUrl || process.env.VITE_API_BASE_URL || 'http://localhost:8000/api/v1';

  // Luôn truy vấn sẵn bản ghi SQLite cục bộ để làm dữ liệu gốc an toàn (< 5ms)
  const offlineResult = getOfflineTreatment(req.cropName, req.diseaseName, req.severityPercentage);
  const sqliteRow: any = offlineResult.status === 'success' ? offlineResult.data : null;

  if (mode !== 'offline') {
    try {
      const controller = new AbortController();
      const timeout = setTimeout(() => controller.abort(), 8000);

      const response = await fetch(`${baseUrl}/rag/treatment`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          crop_name: req.cropName,
          disease_name: req.diseaseName,
          severity_percentage: req.severityPercentage,
          user_notes: req.userNotes || 'Truy vấn từ Electron Hybrid Router',
        }),
        signal: controller.signal,
      });
      clearTimeout(timeout);

      if (!response.ok) {
        throw new Error(`HTTP ${response.status}`);
      }

      const onlineData = await response.json();
      return {
        activeSource: 'Online FastAPI RAG + ChromaDB Vectorstore',
        networkModeRequested: mode,
        offlineTreatment: offlineResult,
        onlineRagTreatment: onlineData,
      };
    } catch (err: any) {
      console.warn(`[Hybrid Router] Không thể kết nối Cloud RAG (${err?.message}). Thử Local Ollama SLM...`);
    }
  }

  // Tầng 2: Offline Local SLM (Ollama + SQLite)
  if (sqliteRow && (process.env.OFFLINE_LLM_ENABLED ?? 'true').toLowerCase() !== 'false') {
    const localPlan = await generateLocalOllamaTreatment(req, sqliteRow);
    if (localPlan) {
      const model = req.ollamaModel || process.env.OLLAMA_MODEL || 'qwen2.5:1.5b';
      return {
        activeSource: `Offline Local SLM (Ollama ${model} + SQLite)`,
        networkModeRequested: mode,
        offlineTreatment: offlineResult,
        onlineRagTreatment: localPlan,
      };
    }
  }

  // Tầng 3: Static SQLite Database thuần
  return {
    activeSource:
      mode === 'offline'
        ? 'Offline SQLite Database (better-sqlite3)'
        : 'Fallback Offline SQLite Database (Mất kết nối RAG & Ollama)',
    networkModeRequested: mode,
    offlineTreatment: offlineResult,
    onlineRagTreatment: null,
  };
}
