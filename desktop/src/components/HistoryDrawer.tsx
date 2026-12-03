import React, { useCallback, useEffect, useState } from 'react';
import {
  AlertCircle,
  Clock,
  Eye,
  FileDown,
  History,
  ImageDown,
  Loader2,
  Lock,
  LogIn,
  Trash2,
  X,
} from 'lucide-react';
import { AuthUserProfile } from './AuthModal';
import { OfflineSQLiteTreatment, OnlineRAGTreatment } from '../types/diagnosis';
import { exportTreatmentToImage, exportTreatmentToPDF } from '../utils/exportTreatment';

export interface SavedDiagnosisRecord {
  id: string;
  owner_id: string;
  crop_name: string;
  disease_name: string;
  disease_vi: string;
  raw_label: string;
  confidence: number;
  severity_percentage: number;
  severity_level: string;
  active_treatment_source: string;
  user_notes: string;
  mask_overlay_base64?: string | null;
  offline_treatment?: OfflineSQLiteTreatment | null;
  online_rag_treatment?: OnlineRAGTreatment | null;
  created_at: string;
}

interface HistoryDrawerProps {
  open: boolean;
  onClose: () => void;
  apiBaseUrl: string;
  authToken: string | null;
  currentUser: AuthUserProfile | null;
  onRequireAuth: () => void;
  onLoadRecord: (record: SavedDiagnosisRecord) => void;
}

function formatDateTime(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString('vi-VN', {
    hour12: false,
    day: '2-digit',
    month: '2-digit',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}

export const HistoryDrawer: React.FC<HistoryDrawerProps> = ({
  open,
  onClose,
  apiBaseUrl,
  authToken,
  currentUser,
  onRequireAuth,
  onLoadRecord,
}) => {
  const [records, setRecords] = useState<SavedDiagnosisRecord[]>([]);
  const [loading, setLoading] = useState(false);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const fetchHistory = useCallback(async () => {
    if (!authToken) {
      setRecords([]);
      return;
    }
    setLoading(true);
    setErrorMsg(null);
    try {
      const res = await fetch(`${apiBaseUrl}/history`, {
        headers: { Authorization: `Bearer ${authToken}` },
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        throw new Error(data?.detail || `HTTP ${res.status}`);
      }
      setRecords(data.records || []);
    } catch (err: any) {
      setErrorMsg(err?.message || 'Không tải được lịch sử phác đồ.');
    } finally {
      setLoading(false);
    }
  }, [apiBaseUrl, authToken]);

  useEffect(() => {
    if (open && authToken) {
      fetchHistory();
    }
  }, [open, authToken, fetchHistory]);

  if (!open) return null;

  const handleDelete = async (id: string) => {
    if (!authToken) return;
    setBusyId(id);
    setErrorMsg(null);
    try {
      const res = await fetch(`${apiBaseUrl}/history/${id}`, {
        method: 'DELETE',
        headers: { Authorization: `Bearer ${authToken}` },
      });
      if (!res.ok) {
        const data = await res.json().catch(() => ({}));
        throw new Error(data?.detail || `Xóa thất bại (HTTP ${res.status}).`);
      }
      setRecords((prev) => prev.filter((r) => r.id !== id));
    } catch (err: any) {
      setErrorMsg(err?.message || 'Không thể xóa bản ghi lịch sử.');
    } finally {
      setBusyId(null);
    }
  };

  const toExportPayload = (rec: SavedDiagnosisRecord) => ({
    cropName: rec.crop_name,
    diseaseName: rec.disease_name,
    diseaseVi: rec.disease_vi,
    confidence: rec.confidence,
    severityPercentage: rec.severity_percentage,
    severityLevel: rec.severity_level,
    activeSource: rec.active_treatment_source,
    userNotes: rec.user_notes,
    createdAt: rec.created_at,
    maskOverlayBase64: rec.mask_overlay_base64,
    onlineRagTreatment: rec.online_rag_treatment,
    offlineTreatment: rec.offline_treatment,
  });

  return (
    <div
      className="fixed inset-0 z-50 flex justify-end bg-slate-900/35 backdrop-blur-[1px]"
      role="dialog"
      aria-modal="true"
      aria-label="Lịch sử chẩn đoán và phác đồ đã lưu"
    >
      <div className="w-full max-w-lg bg-white h-full shadow-2xl border-l border-slate-200 flex flex-col">
        <div className="px-5 py-4 border-b border-slate-200 flex items-center justify-between bg-slate-50/70">
          <div className="flex items-center gap-2.5">
            <div className="w-9 h-9 rounded-xl bg-emerald-100 text-emerald-700 flex items-center justify-center">
              <History className="w-5 h-5" aria-hidden="true" />
            </div>
            <div>
              <h2 className="text-sm font-bold text-slate-900">
                Lịch sử phác đồ điều trị
              </h2>
              <p className="text-[11px] text-slate-500">
                {currentUser
                  ? `Tự động lưu cho @${currentUser.username} sau mỗi lần quét lá`
                  : 'Đăng nhập để tự động lưu và xuất lại các phác đồ cũ'}
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Đóng lịch sử phác đồ"
            className="cursor-pointer p-1.5 rounded-lg text-slate-500 hover:text-slate-800 hover:bg-slate-200/70"
          >
            <X className="w-4 h-4" aria-hidden="true" />
          </button>
        </div>

        {!authToken || !currentUser ? (
          <div className="flex-1 flex flex-col items-center justify-center px-6 text-center space-y-4">
            <div className="w-14 h-14 rounded-2xl bg-emerald-50 border border-emerald-200 text-emerald-700 flex items-center justify-center">
              <Lock className="w-6 h-6" aria-hidden="true" />
            </div>
            <div className="space-y-1.5 max-w-xs">
              <h3 className="text-sm font-bold text-slate-900">
                Đăng nhập để lưu lịch sử quét lá
              </h3>
              <p className="text-xs text-slate-500">
                Mỗi lần quét lá sẽ được lưu tự động kèm ảnh phân đoạn vết bệnh và phác đồ điều trị để bạn xem lại hoặc xuất PDF / hình ảnh bất cứ lúc nào.
              </p>
            </div>
            <button
              type="button"
              onClick={onRequireAuth}
              className="cursor-pointer inline-flex items-center gap-2 text-xs font-semibold px-4 py-2.5 rounded-xl bg-emerald-700 hover:bg-emerald-800 text-white shadow-sm"
            >
              <LogIn className="w-4 h-4" aria-hidden="true" />
              <span>Đăng nhập / Đăng ký ngay</span>
            </button>
          </div>
        ) : (
          <div className="flex-1 overflow-y-auto px-5 py-4 space-y-3">
            {errorMsg && (
              <div className="rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-xs text-rose-800 flex items-start gap-2">
                <AlertCircle className="w-4 h-4 shrink-0 mt-0.5 text-rose-600" aria-hidden="true" />
                <span>{errorMsg}</span>
              </div>
            )}

            {loading ? (
              <div className="py-10 flex items-center justify-center gap-2 text-xs text-slate-500">
                <Loader2 className="w-4 h-4 animate-spin" aria-hidden="true" />
                <span>Đang tải lịch sử chẩn đoán...</span>
              </div>
            ) : records.length === 0 ? (
              <div className="rounded-2xl border border-dashed border-slate-200 px-4 py-10 text-center">
                <History className="w-7 h-7 text-slate-300 mx-auto mb-2" aria-hidden="true" />
                <p className="text-xs font-medium text-slate-600">
                  Chưa có phác đồ nào được lưu
                </p>
                <p className="text-[11px] text-slate-400 mt-1">
                  Hãy quét một ảnh lá cây — hệ thống sẽ tự động lưu kết quả và phác đồ tại đây.
                </p>
              </div>
            ) : (
              <ul className="space-y-3">
                {records.map((rec) => (
                  <li
                    key={rec.id}
                    className="rounded-xl border border-slate-200 bg-white p-3 space-y-2.5 hover:border-emerald-300 transition-colors"
                  >
                    <div className="flex items-start gap-3">
                      {rec.mask_overlay_base64 && (
                        <img
                          src={rec.mask_overlay_base64}
                          alt={rec.disease_vi}
                          className="w-16 h-16 rounded-lg object-cover border border-slate-200 shrink-0"
                        />
                      )}
                      <div className="min-w-0 flex-1">
                        <div className="flex items-center gap-1.5 flex-wrap">
                          <span className="px-1.5 py-0.5 rounded bg-emerald-50 text-emerald-800 text-[10px] font-semibold">
                            {rec.crop_name}
                          </span>
                          <span className="px-1.5 py-0.5 rounded bg-amber-50 text-amber-800 text-[10px] font-semibold tabular-nums">
                            Tổn thương {rec.severity_percentage.toFixed(1)}%
                          </span>
                        </div>
                        <p className="text-xs font-bold text-slate-900 mt-1 line-clamp-2">
                          {rec.disease_vi}
                        </p>
                        <div className="mt-1 flex items-center gap-1 text-[11px] text-slate-500">
                          <Clock className="w-3 h-3" aria-hidden="true" />
                          <span>{formatDateTime(rec.created_at)}</span>
                        </div>
                      </div>
                    </div>

                    <div className="flex flex-wrap items-center gap-1.5 pt-2 border-t border-slate-100">
                      <button
                        type="button"
                        onClick={() => {
                          onLoadRecord(rec);
                          onClose();
                        }}
                        className="cursor-pointer inline-flex items-center gap-1 text-[11px] font-semibold px-2.5 py-1.5 rounded-lg bg-emerald-50 hover:bg-emerald-100 text-emerald-800 border border-emerald-200"
                      >
                        <Eye className="w-3.5 h-3.5" aria-hidden="true" />
                        <span>Xem lại</span>
                      </button>

                      <button
                        type="button"
                        onClick={() => {
                          try {
                            exportTreatmentToPDF(toExportPayload(rec));
                          } catch (err: any) {
                            setErrorMsg(err?.message || 'Không thể xuất PDF.');
                          }
                        }}
                        className="cursor-pointer inline-flex items-center gap-1 text-[11px] font-medium px-2.5 py-1.5 rounded-lg bg-white hover:bg-slate-50 text-slate-700 border border-slate-200"
                      >
                        <FileDown className="w-3.5 h-3.5 text-rose-600" aria-hidden="true" />
                        <span>Xuất PDF</span>
                      </button>

                      <button
                        type="button"
                        onClick={() => {
                          exportTreatmentToImage(toExportPayload(rec)).catch((err: any) =>
                            setErrorMsg(err?.message || 'Không thể xuất hình ảnh.')
                          );
                        }}
                        className="cursor-pointer inline-flex items-center gap-1 text-[11px] font-medium px-2.5 py-1.5 rounded-lg bg-white hover:bg-slate-50 text-slate-700 border border-slate-200"
                      >
                        <ImageDown className="w-3.5 h-3.5 text-sky-600" aria-hidden="true" />
                        <span>Xuất ảnh</span>
                      </button>

                      <button
                        type="button"
                        disabled={busyId === rec.id}
                        onClick={() => handleDelete(rec.id)}
                        aria-label={`Xóa bản ghi ${rec.disease_vi}`}
                        className="ml-auto cursor-pointer p-1.5 rounded-lg border border-rose-200 bg-rose-50 text-rose-700 hover:bg-rose-100 disabled:opacity-50"
                      >
                        <Trash2 className="w-3.5 h-3.5" aria-hidden="true" />
                      </button>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}
      </div>
    </div>
  );
};
