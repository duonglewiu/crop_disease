import Database from 'better-sqlite3';
import * as path from 'path';
import * as fs from 'fs';

const DB_DIR = path.resolve(__dirname, '../../../data/sqlite');
const DB_FILE = path.join(DB_DIR, 'disease_treatments.db');
const SCHEMA_FILE = path.join(DB_DIR, 'default_treatments.sql');

let db: Database.Database | null = null;

function normalizeCropAlias(cropName: string): string {
  const cleaned = (cropName || '').trim().toLowerCase();
  if (cleaned === 'pepper_bell' || cleaned === 'peppers') return 'Pepper';
  if (cleaned === 'citrus') return 'Orange';
  if (cleaned === 'cucurbits') return 'Squash';
  if (cleaned === 'caneberries') return 'Raspberry';
  return cropName.trim();
}

export function getDatabase(): Database.Database {
  if (!db) {
    if (!fs.existsSync(DB_DIR)) {
      fs.mkdirSync(DB_DIR, { recursive: true });
    }
    db = new Database(DB_FILE);

    // Đảm bảo bảng tồn tại và đầy đủ cột pre_harvest_interval_days
    let needsInit = false;
    try {
      const cols = db.prepare('PRAGMA table_info(DiseaseTreatments)').all() as Array<{ name: string }>;
      const hasPhi = cols.some((c) => c.name === 'pre_harvest_interval_days');
      const countRow = db.prepare('SELECT COUNT(*) as cnt FROM DiseaseTreatments').get() as { cnt: number };
      if (!hasPhi || (countRow?.cnt || 0) < 38) {
        needsInit = true;
      }
    } catch {
      needsInit = true;
    }

    if (needsInit && fs.existsSync(SCHEMA_FILE)) {
      const schemaSql = fs.readFileSync(SCHEMA_FILE, 'utf-8');
      db.exec(schemaSql);
    }
  }
  return db;
}

export function getOfflineTreatment(cropName: string, diseaseName: string, _severity: number) {
  const database = getDatabase();
  const normCrop = normalizeCropAlias(cropName);
  const normDisease = (diseaseName || '').trim();
  const likePattern = `%${normDisease.replace(/\s+/g, '_')}%`;

  // 1. Khớp chính xác hoặc LIKE theo đúng loại cây
  let record = database
    .prepare(
      `
      SELECT * FROM DiseaseTreatments
      WHERE LOWER(crop_name) = LOWER(?)
        AND (LOWER(disease_name) = LOWER(?) OR LOWER(disease_name) LIKE LOWER(?))
      LIMIT 1
      `
    )
    .get(normCrop, normDisease, likePattern);

  // 2. Fallback theo tên bệnh toàn bảng (hỗ trợ nhãn đầy đủ kiểu Tomato___Late_blight)
  if (!record && normDisease) {
    record = database
      .prepare(
        `
        SELECT * FROM DiseaseTreatments
        WHERE LOWER(disease_name) = LOWER(?) OR LOWER(disease_name) LIKE LOWER(?)
        LIMIT 1
        `
      )
      .get(normDisease, likePattern);
  }

  // 3. Fallback chuẩn cho lá khỏe mạnh
  if (!record && normDisease.toLowerCase().includes('healthy')) {
    record = database
      .prepare("SELECT * FROM DiseaseTreatments WHERE LOWER(crop_name) = 'healthy' LIMIT 1")
      .get();
  }

  if (record) {
    return {
      status: 'success',
      source: 'Offline SQLite Database (better-sqlite3)',
      data: record,
    };
  }

  return {
    status: 'not_found',
    source: 'Offline SQLite Database',
    message: 'Chưa có dữ liệu tĩnh cho loại bệnh này. Vui lòng kết nối mạng để sử dụng Server RAG.',
  };
}
