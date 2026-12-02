import * as fs from 'fs';
import * as path from 'path';
import * as ort from 'onnxruntime-node';
import { nativeImage } from 'electron';

let swinSession: ort.InferenceSession | null = null;
let unetSession: ort.InferenceSession | null = null;

function resolveModelDir(): string {
  const candidates = [
    path.resolve(__dirname, '../../../test'),
    path.resolve(__dirname, '../../../ai_core/weights'),
  ];
  for (const dir of candidates) {
    if (fs.existsSync(path.join(dir, 'swinv2_plantdisease.onnx'))) {
      return dir;
    }
  }
  return candidates[0];
}

export interface CropDiseaseMeta {
  label: string;
  crop: string;
  disease: string;
  vi: string;
}

const DEFAULT_15_LABELS = [
  'Pepper__bell___Bacterial_spot',
  'Pepper__bell___healthy',
  'Potato___Early_blight',
  'Potato___Late_blight',
  'Potato___healthy',
  'Tomato_Bacterial_spot',
  'Tomato_Early_blight',
  'Tomato_Late_blight',
  'Tomato_Leaf_Mold',
  'Tomato_Septoria_leaf_spot',
  'Tomato_Spider_mites_Two_spotted_spider_mite',
  'Tomato__Target_Spot',
  'Tomato__Tomato_YellowLeaf__Curl_Virus',
  'Tomato__Tomato_mosaic_virus',
  'Tomato_healthy',
];

const DEFAULT_38_LABELS = [
  'Apple___Apple_scab', 'Apple___Black_rot', 'Apple___Cedar_apple_rust', 'Apple___healthy',
  'Blueberry___healthy', 'Cherry_(including_sour)___Powdery_mildew', 'Cherry_(including_sour)___healthy',
  'Corn_(maize)___Cercospora_leaf_spot Gray_leaf_spot', 'Corn_(maize)___Common_rust_',
  'Corn_(maize)___Northern_Leaf_Blight', 'Corn_(maize)___healthy', 'Grape___Black_rot',
  'Grape___Esca_(Black_Measles)', 'Grape___Leaf_blight_(Isariopsis_Leaf_Spot)', 'Grape___healthy',
  'Orange___Haunglongbing_(Citrus_greening)', 'Peach___Bacterial_spot', 'Peach___healthy',
  'Pepper,_bell___Bacterial_spot', 'Pepper,_bell___healthy', 'Potato___Early_blight',
  'Potato___Late_blight', 'Potato___healthy', 'Raspberry___healthy', 'Soybean___healthy',
  'Squash___Powdery_mildew', 'Strawberry___Leaf_scorch', 'Strawberry___healthy',
  'Tomato___Bacterial_spot', 'Tomato___Early_blight', 'Tomato___Late_blight', 'Tomato___Leaf_Mold',
  'Tomato___Septoria_leaf_spot', 'Tomato___Spider_mites Two-spotted_spider_mite',
  'Tomato___Target_Spot', 'Tomato___Tomato_Yellow_Leaf_Curl_Virus',
  'Tomato___Tomato_mosaic_virus', 'Tomato___healthy',
];

function parseLabelMeta(label: string): CropDiseaseMeta {
  const parts = label.includes('___') ? label.split('___') : label.split(/_(.+)/);
  const rawCrop = (parts[0] || '').replace(/^_+/, '');
  const cropToken = rawCrop.split(/[^A-Za-z]/)[0] || rawCrop;
  const crop = cropToken.charAt(0).toUpperCase() + cropToken.slice(1).toLowerCase();
  const rawDisease = (parts[1] || '').replace(/_+/g, ' ').trim();
  const disease = rawDisease.toLowerCase() === 'healthy' ? 'Healthy' : rawDisease;
  return { label, crop, disease, vi: `${disease} (${crop})` };
}

function loadActiveClasses(modelDir: string, numOutputs: number): CropDiseaseMeta[] {
  const candidates = [
    path.join(modelDir, 'classes.json'),
    path.resolve(__dirname, '../../../classes.json'),
  ];
  for (const file of candidates) {
    if (fs.existsSync(file)) {
      try {
        const names: string[] = JSON.parse(fs.readFileSync(file, 'utf-8'));
        if (names.length === numOutputs) {
          return names.map(parseLabelMeta);
        }
      } catch (_) {
        // Ignore malformed json
      }
    }
  }
  const fallback = numOutputs === 38 ? DEFAULT_38_LABELS : DEFAULT_15_LABELS;
  return fallback.map(parseLabelMeta);
}

export const CROP_DISEASE_CLASSES: CropDiseaseMeta[] = DEFAULT_15_LABELS.map(parseLabelMeta);

export async function initModels() {
  const modelDir = resolveModelDir();
  if (!swinSession) {
    const swinPath = path.join(modelDir, 'swinv2_plantdisease.onnx');
    swinSession = await ort.InferenceSession.create(swinPath);
    console.log('[ONNX Runtime] Đã nạp thành công Swin Transformer V2 Classifier.');
  }
  if (!unetSession) {
    const unetPath = path.join(modelDir, 'unet_plantdisease.onnx');
    unetSession = await ort.InferenceSession.create(unetPath);
    console.log('[ONNX Runtime] Đã nạp thành công U-Net Severity Segmentor.');
  }
}

/**
 * Chuyển đổi Buffer ảnh sang Float32Array [1, 3, 256, 256]
 * - normalizeImageNet = true: chuẩn hóa ImageNet cho SwinV2
 * - normalizeImageNet = false: chuẩn hóa [0, 1] khớp với U-Net trong week1.ipynb
 */
function imageBufferToTensor(imageBuffer: Buffer, normalizeImageNet: boolean = true): Float32Array {
  const float32Data = new Float32Array(1 * 3 * 256 * 256);
  const mean = [0.485, 0.456, 0.406];
  const std = [0.229, 0.224, 0.225];

  try {
    const img = nativeImage.createFromBuffer(imageBuffer);
    if (!img.isEmpty()) {
      const resized = img.resize({ width: 256, height: 256 });
      const bgra = resized.toBitmap();
      const area = 256 * 256;
      for (let i = 0; i < area; i++) {
        const b = bgra[i * 4] / 255.0;
        const g = bgra[i * 4 + 1] / 255.0;
        const r = bgra[i * 4 + 2] / 255.0;
        if (normalizeImageNet) {
          float32Data[i] = (r - mean[0]) / std[0];
          float32Data[area + i] = (g - mean[1]) / std[1];
          float32Data[2 * area + i] = (b - mean[2]) / std[2];
        } else {
          float32Data[i] = r;
          float32Data[area + i] = g;
          float32Data[2 * area + i] = b;
        }
      }
      return float32Data;
    }
  } catch (_) {
    // Fallback
  }

  for (let i = 0; i < float32Data.length; i++) {
    float32Data[i] = 0.5;
  }
  return float32Data;
}

/**
 * Pipeline suy luận toàn diện trên Node.js qua ONNX Runtime (Task 3.3 & Task 5.2 User-Guided Filtering).
 */
export async function runInferencePipeline(imageBuffer: Buffer, cropFilter?: string) {
  const t0 = Date.now();
  await initModels();

  const swinTensor = new ort.Tensor('float32', imageBufferToTensor(imageBuffer, true), [1, 3, 256, 256]);
  const unetTensor = new ort.Tensor('float32', imageBufferToTensor(imageBuffer, false), [1, 3, 256, 256]);

  // 1. Chạy mô hình Phân loại (Swin Transformer V2)
  const swinResults = await swinSession!.run({ input: swinTensor });
  const rawLogits = Array.from(swinResults.output.data as Float32Array);
  const activeClasses = loadActiveClasses(resolveModelDir(), rawLogits.length);

  // Áp dụng User-Guided Crop Filtering nếu người dùng chọn loài cây
  const normalizedFilter = (cropFilter || '').trim().toLowerCase();
  const filteredLogits = rawLogits.map((val, idx) => {
    if (!normalizedFilter) return val;
    const clsCrop = activeClasses[idx]?.crop.toLowerCase();
    return clsCrop === normalizedFilter ? val : -1e9;
  });

  const hasValidFilterMatch = filteredLogits.some((v) => v > -1e8);
  const activeLogits = hasValidFilterMatch ? filteredLogits : rawLogits;

  // Tính Softmax
  const maxLogit = Math.max(...activeLogits);
  const expVals = activeLogits.map((v) => Math.exp(v - maxLogit));
  const sumExp = expVals.reduce((a, b) => a + b, 0);
  const probs = expVals.map((v) => v / sumExp);

  const rankedIndices = probs
    .map((p, idx) => ({ p, idx }))
    .sort((a, b) => b.p - a.p);

  const best = rankedIndices[0];
  const bestMeta = activeClasses[best.idx] || activeClasses[0];

  // 2. Chạy mô hình Phân đoạn (U-Net Severity)
  const unetResults = await unetSession!.run({ input: unetTensor });
  const maskData = unetResults.output.data as Float32Array;

  // Tránh Double-Sigmoid: chỉ áp dụng Sigmoid nếu output là logits ngoài [0, 1]
  let needsSigmoid = false;
  for (let i = 0; i < maskData.length; i++) {
    if (maskData[i] < 0 || maskData[i] > 1) {
      needsSigmoid = true;
      break;
    }
  }

  let lesionCount = 0;
  for (let i = 0; i < maskData.length; i++) {
    const prob = needsSigmoid ? 1.0 / (1.0 + Math.exp(-maskData[i])) : maskData[i];
    if (prob > 0.52) lesionCount++;
  }
  const severityPercentage =
    bestMeta.disease === 'Healthy'
      ? 0
      : Math.round((lesionCount / maskData.length) * 10000) / 100;

  return {
    crop: bestMeta.crop,
    diseaseName: bestMeta.disease,
    diseaseVi: bestMeta.vi,
    rawLabel: bestMeta.label,
    confidence: Math.round(best.p * 10000) / 10000,
    severityPercentage,
    topPredictions: rankedIndices.slice(0, 3).map((item) => ({
      label: activeClasses[item.idx].label,
      crop_name: activeClasses[item.idx].crop,
      disease_name: activeClasses[item.idx].disease,
      disease_vi: activeClasses[item.idx].vi,
      confidence: Math.round(item.p * 10000) / 10000,
    })),
    inferenceTimeMs: Date.now() - t0,
  };
}
