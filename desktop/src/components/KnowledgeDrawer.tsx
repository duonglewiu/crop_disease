import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  AlertCircle,
  BookOpen,
  CheckCircle2,
  Database,
  FileText,
  FolderUp,
  Loader2,
  Lock,
  LogIn,
  Power,
  ShieldCheck,
  Trash2,
  Upload,
  X,
} from 'lucide-react';
import { AuthUserProfile } from './AuthModal';

export interface UserDocumentItem {
  doc_id: string;
  original_filename: string;
  file_type: string;
  file_size_bytes: number;
  crop_scope: string;
  chunk_count: number;
  is_enabled: boolean;
  sha256_hash: string;
  uploaded_at: string;
}

interface UserDocumentListResponse {
  documents: UserDocumentItem[];
  total_documents: number;
  enabled_documents: number;
  total_user_chunks: number;
  core_chunks: number;
  user_collection: string;
}

interface KnowledgeDrawerProps {
  open: boolean;
  onClose: () => void;
  apiBaseUrl: string;
  authToken: string | null;
  currentUser: AuthUserProfile | null;
  onRequireAuth: () => void;
  onRefreshProfile?: () => void;
}

const CROP_SCOPE_OPTIONS: Array<{ value: string; label: string }> = [
  { value: 'general', label: 'Chung (mọi loại cây)' },
  { value: 'tomato', label: 'Cà chua (Tomato)' },
  { value: 'potato', label: 'Khoai tây (Potato)' },
  { value: 'corn', label: 'Ngô / Bắp (Corn)' },
  { value: 'pepper', label: 'Ớt chuông (Pepper)' },
  { value: 'apple', label: 'Táo (Apple)' },
  { value: 'grape', label: 'Nho (Grape)' },
  { value: 'strawberry', label: 'Dâu tây (Strawberry)' },
  { value: 'cherry', label: 'Anh đào (Cherry)' },
  { value: 'peach', label: 'Đào (Peach)' },
  { value: 'orange', label: 'Cam / Có múi (Citrus)' },
  { value: 'blueberry', label: 'Việt quất (Blueberry)' },
  { value: 'raspberry', label: 'Mâm xôi (Raspberry)' },
  { value: 'squash', label: 'Bí ngô / Bầu bí (Squash)' },
  { value: 'soybean', label: 'Đậu tương (Soybean)' },
];

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function getScopeLabel(scope: string): string {
  const found = CROP_SCOPE_OPTIONS.find((opt) => opt.value === scope);
  return found ? found.label.split(' (')[0] : scope;
}

export const KnowledgeDrawer: React.FC<KnowledgeDrawerProps> = ({
  open,
  onClose,
  apiBaseUrl,
  authToken,
  currentUser,
  onRequireAuth,
  onRefreshProfile,
}) => {
  const [documents, setDocuments] = useState<UserDocumentItem[]>([]);
  const [coreChunks, setCoreChunks] = useState<number>(0);
  const [totalUserChunks, setTotalUserChunks] = useState<number>(0);
  const [loadingList, setLoadingList] = useState<boolean>(false);

  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [cropScope, setCropScope] = useState<string>('general');
  const [uploading, setUploading] = useState<boolean>(false);
  const [busyDocId, setBusyDocId] = useState<string | null>(null);

  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const fetchDocuments = useCallback(async () => {
    if (!authToken) {
      setDocuments([]);
      setTotalUserChunks(0);
      return;
    }
    setLoadingList(true);
    setErrorMsg(null);
    try {
      const res = await fetch(`${apiBaseUrl}/knowledge/documents`, {
        headers: { Authorization: `Bearer ${authToken}` },
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err?.detail || `HTTP ${res.status}`);
      }
      const data: UserDocumentListResponse = await res.json();
      setDocuments(data.documents || []);
      setCoreChunks(data.core_chunks ?? 0);
      setTotalUserChunks(data.total_user_chunks ?? 0);
    } catch (err: any) {
      setErrorMsg(
        `Không tải được danh sách tài liệu (${err?.message || 'lỗi kết nối Backend'}).`
      );
    } finally {
      setLoadingList(false);
    }
  }, [apiBaseUrl, authToken]);

  useEffect(() => {
    if (open && authToken) {
      fetchDocuments();
    }
  }, [open, authToken, fetchDocuments]);

  if (!open) return null;

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0] || null;
    setSelectedFile(file);
    setErrorMsg(null);
    setSuccessMsg(null);
  };

  const handleUpload = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!authToken) {
      onRequireAuth();
      return;
    }
    if (!selectedFile) {
      setErrorMsg('Vui lòng chọn một tệp tài liệu (.pdf, .docx, .md hoặc .txt).');
      return;
    }

    setUploading(true);
    setErrorMsg(null);
    setSuccessMsg(null);

    try {
      const formData = new FormData();
      formData.append('file', selectedFile);
      formData.append('crop_scope', cropScope);

      const res = await fetch(`${apiBaseUrl}/knowledge/upload`, {
        method: 'POST',
        headers: { Authorization: `Bearer ${authToken}` },
        body: formData,
      });

      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        throw new Error(data?.detail || `Tải lên thất bại (HTTP ${res.status}).`);
      }

      setSuccessMsg(data?.message || `Đã nạp thành công '${selectedFile.name}'.`);
      setSelectedFile(null);
      if (fileInputRef.current) {
        fileInputRef.current.value = '';
      }
      await fetchDocuments();
      onRefreshProfile?.();
    } catch (err: any) {
      setErrorMsg(err?.message || 'Không thể tải lên tài liệu.');
    } finally {
      setUploading(false);
    }
  };

  const handleToggle = async (doc: UserDocumentItem) => {
    if (!authToken) return;
    setBusyDocId(doc.doc_id);
    setErrorMsg(null);
    setSuccessMsg(null);
    try {
      const res = await fetch(`${apiBaseUrl}/knowledge/documents/${doc.doc_id}`, {
        method: 'PATCH',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${authToken}`,
        },
        body: JSON.stringify({ is_enabled: !doc.is_enabled }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        throw new Error(data?.detail || `Cập nhật thất bại (HTTP ${res.status}).`);
      }
      setDocuments((prev) =>
        prev.map((item) => (item.doc_id === doc.doc_id ? data : item))
      );
    } catch (err: any) {
      setErrorMsg(err?.message || 'Không thể thay đổi trạng thái tài liệu.');
    } finally {
      setBusyDocId(null);
    }
  };

  const handleDelete = async (doc: UserDocumentItem) => {
    if (!authToken) return;
    setBusyDocId(doc.doc_id);
    setErrorMsg(null);
    setSuccessMsg(null);
    try {
      const res = await fetch(`${apiBaseUrl}/knowledge/documents/${doc.doc_id}`, {
        method: 'DELETE',
        headers: { Authorization: `Bearer ${authToken}` },
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        throw new Error(data?.detail || `Xóa thất bại (HTTP ${res.status}).`);
      }
      setSuccessMsg(
        `Đã xóa '${doc.original_filename}' (${data?.deleted_chunks ?? doc.chunk_count} đoạn tri thức).`
      );
      await fetchDocuments();
      onRefreshProfile?.();
    } catch (err: any) {
      setErrorMsg(err?.message || 'Không thể xóa tài liệu.');
    } finally {
      setBusyDocId(null);
    }
  };

  const totalUsedBytes = documents.reduce((acc, d) => acc + (d.file_size_bytes || 0), 0);
  const usedMb = (totalUsedBytes / (1024 * 1024)).toFixed(2);

  return (
    <div
      className="fixed inset-0 z-50 flex justify-end bg-slate-900/35 backdrop-blur-[1px]"
      role="dialog"
      aria-modal="true"
      aria-label="Kho tài liệu người dùng"
    >
      <div className="w-full max-w-lg bg-white h-full shadow-2xl border-l border-slate-200 flex flex-col">
        {/* Header */}
        <div className="px-5 py-4 border-b border-slate-200 flex items-center justify-between bg-slate-50/70">
          <div className="flex items-center gap-2.5">
            <div className="w-9 h-9 rounded-xl bg-violet-100 text-violet-700 flex items-center justify-center">
              <BookOpen className="w-5 h-5" aria-hidden="true" />
            </div>
            <div>
              <h2 className="text-sm font-bold text-slate-900">
                Kho tài liệu người dùng
              </h2>
              <p className="text-[11px] text-slate-500">
                {currentUser
                  ? `Tài khoản @${currentUser.username} • Tách biệt với Kho Lõi & người dùng khác`
                  : 'Đăng nhập để sở hữu kho tài liệu riêng biệt'}
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Đóng kho tài liệu"
            className="cursor-pointer p-1.5 rounded-lg text-slate-500 hover:text-slate-800 hover:bg-slate-200/70 transition-colors"
          >
            <X className="w-4 h-4" aria-hidden="true" />
          </button>
        </div>

        {/* Auth Gate khi chưa đăng nhập */}
        {!authToken || !currentUser ? (
          <div className="flex-1 flex flex-col items-center justify-center px-6 text-center space-y-4">
            <div className="w-14 h-14 rounded-2xl bg-violet-50 border border-violet-200 text-violet-700 flex items-center justify-center">
              <Lock className="w-6 h-6" aria-hidden="true" />
            </div>
            <div className="space-y-1.5 max-w-xs">
              <h3 className="text-sm font-bold text-slate-900">
                Cần đăng nhập để quản lý Kho tài liệu riêng
              </h3>
              <p className="text-xs text-slate-500">
                Mỗi tài khoản có kho tài liệu cách ly hoàn toàn theo mã người dùng (JWT), chống truy cập chéo (IDOR) và tự động tra cứu song song cùng Kho Tri thức Lõi.
              </p>
            </div>
            <button
              type="button"
              onClick={onRequireAuth}
              className="cursor-pointer inline-flex items-center gap-2 text-xs font-semibold px-4 py-2.5 rounded-xl bg-emerald-700 hover:bg-emerald-800 text-white shadow-sm transition-colors"
            >
              <LogIn className="w-4 h-4" aria-hidden="true" />
              <span>Đăng nhập / Đăng ký ngay</span>
            </button>
          </div>
        ) : (
          <>
            {/* Stats + Quota bar */}
            <div className="px-5 py-3 bg-slate-50/40 border-b border-slate-200 grid grid-cols-2 gap-2.5">
              <div className="rounded-xl border border-emerald-200/80 bg-emerald-50/50 px-3 py-2">
                <div className="flex items-center gap-1.5 text-[11px] font-medium text-emerald-800">
                  <ShieldCheck className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
                  <span>Kho Lõi (Chỉ đọc)</span>
                </div>
                <div className="mt-0.5 text-sm font-bold text-emerald-950 tabular-nums">
                  {coreChunks.toLocaleString('vi-VN')} đoạn
                </div>
              </div>

              <div className="rounded-xl border border-violet-200/80 bg-violet-50/50 px-3 py-2">
                <div className="flex items-center gap-1.5 text-[11px] font-medium text-violet-800">
                  <Database className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
                  <span>Hạn mức của bạn</span>
                </div>
                <div className="mt-0.5 text-xs font-bold text-violet-950 tabular-nums">
                  {documents.length}/{currentUser.max_files} tệp • {usedMb}/{currentUser.max_storage_mb} MB
                </div>
                <div className="text-[10px] text-violet-700 tabular-nums">
                  {totalUserChunks.toLocaleString('vi-VN')} đoạn vector
                </div>
              </div>
            </div>

            {/* Body */}
            <div className="flex-1 overflow-y-auto px-5 py-4 space-y-5">
              {/* Upload form */}
              <form
                onSubmit={handleUpload}
                className="rounded-2xl border border-slate-200 bg-slate-50/60 p-4 space-y-3"
              >
                <div className="flex items-center justify-between">
                  <span className="text-xs font-semibold text-slate-800 flex items-center gap-1.5">
                    <FolderUp className="w-4 h-4 text-violet-700" aria-hidden="true" />
                    Tải thêm tài liệu nông học
                  </span>
                  <span className="text-[11px] text-slate-500">
                    .PDF, .DOCX, .MD, .TXT (tối đa 20MB)
                  </span>
                </div>

                <div>
                  <label
                    htmlFor="user-knowledge-file-input"
                    className="flex flex-col items-center justify-center w-full px-3 py-4 border-2 border-dashed border-slate-300 rounded-xl bg-white hover:border-violet-400 hover:bg-violet-50/30 transition-colors cursor-pointer text-center"
                  >
                    <Upload className="w-5 h-5 text-slate-400 mb-1" aria-hidden="true" />
                    {selectedFile ? (
                      <div className="text-xs font-medium text-slate-800 truncate max-w-full">
                        {selectedFile.name}{' '}
                        <span className="text-slate-500 font-normal">
                          ({formatBytes(selectedFile.size)})
                        </span>
                      </div>
                    ) : (
                      <span className="text-xs text-slate-600">
                        Bấm để chọn tệp tài liệu từ máy tính
                      </span>
                    )}
                  </label>
                  <input
                    ref={fileInputRef}
                    id="user-knowledge-file-input"
                    type="file"
                    accept=".pdf,.docx,.md,.txt"
                    onChange={handleFileChange}
                    className="sr-only"
                  />
                </div>

                <div className="flex items-center gap-2">
                  <div className="flex-1">
                    <label
                      htmlFor="user-knowledge-crop-scope"
                      className="block text-[11px] font-medium text-slate-600 mb-1"
                    >
                      Phân vùng loài cây áp dụng
                    </label>
                    <select
                      id="user-knowledge-crop-scope"
                      value={cropScope}
                      onChange={(e) => setCropScope(e.target.value)}
                      className="w-full text-xs px-2.5 py-2 rounded-lg border border-slate-300 bg-white text-slate-800 focus:outline-none focus:ring-2 focus:ring-violet-600"
                    >
                      {CROP_SCOPE_OPTIONS.map((opt) => (
                        <option key={opt.value} value={opt.value}>
                          {opt.label}
                        </option>
                      ))}
                    </select>
                  </div>

                  <button
                    type="submit"
                    disabled={!selectedFile || uploading}
                    className="mt-5 cursor-pointer inline-flex items-center gap-1.5 text-xs font-semibold px-3.5 py-2 rounded-lg bg-violet-700 hover:bg-violet-800 text-white transition-colors disabled:opacity-50 disabled:cursor-not-allowed shrink-0"
                  >
                    {uploading ? (
                      <>
                        <Loader2 className="w-3.5 h-3.5 animate-spin" aria-hidden="true" />
                        <span>Đang nạp...</span>
                      </>
                    ) : (
                      <>
                        <Upload className="w-3.5 h-3.5" aria-hidden="true" />
                        <span>Tải lên &amp; Nhúng</span>
                      </>
                    )}
                  </button>
                </div>
              </form>

              {/* Status banners */}
              {errorMsg && (
                <div className="rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-xs text-rose-800 flex items-start gap-2">
                  <AlertCircle className="w-4 h-4 shrink-0 mt-0.5 text-rose-600" aria-hidden="true" />
                  <span>{errorMsg}</span>
                </div>
              )}

              {successMsg && (
                <div className="rounded-xl border border-emerald-200 bg-emerald-50 px-3.5 py-2.5 text-xs text-emerald-900 flex items-start gap-2">
                  <CheckCircle2 className="w-4 h-4 shrink-0 mt-0.5 text-emerald-600" aria-hidden="true" />
                  <span>{successMsg}</span>
                </div>
              )}

              {/* Document list */}
              <div>
                <div className="flex items-center justify-between mb-2">
                  <h3 className="text-xs font-semibold text-slate-700 uppercase tracking-wider">
                    Danh sách tài liệu của bạn
                  </h3>
                  {loadingList && (
                    <Loader2 className="w-3.5 h-3.5 animate-spin text-slate-400" aria-hidden="true" />
                  )}
                </div>

                {documents.length === 0 && !loadingList ? (
                  <div className="rounded-2xl border border-dashed border-slate-200 px-4 py-8 text-center">
                    <FileText className="w-7 h-7 text-slate-300 mx-auto mb-2" aria-hidden="true" />
                    <p className="text-xs font-medium text-slate-600">
                      Chưa có tài liệu cá nhân nào
                    </p>
                    <p className="text-[11px] text-slate-400 mt-1">
                      Tải lên quy trình canh tác, tài liệu hợp tác xã hoặc ghi chú bệnh cây để AI tham khảo song song cùng Kho Lõi.
                    </p>
                  </div>
                ) : (
                  <ul className="space-y-2.5">
                    {documents.map((doc) => {
                      const isBusy = busyDocId === doc.doc_id;
                      return (
                        <li
                          key={doc.doc_id}
                          className={`rounded-xl border p-3 transition-colors ${
                            doc.is_enabled
                              ? 'bg-white border-slate-200'
                              : 'bg-slate-50 border-slate-200/80 opacity-70'
                          }`}
                        >
                          <div className="flex items-start justify-between gap-2">
                            <div className="min-w-0 flex-1">
                              <div className="flex items-center gap-1.5">
                                <FileText
                                  className="w-4 h-4 shrink-0 text-violet-600"
                                  aria-hidden="true"
                                />
                                <span
                                  className="text-xs font-semibold text-slate-900 truncate"
                                  title={doc.original_filename}
                                >
                                  {doc.original_filename}
                                </span>
                              </div>
                              <div className="mt-1.5 flex flex-wrap items-center gap-1.5 text-[11px]">
                                <span className="px-1.5 py-0.5 rounded bg-slate-100 text-slate-700 font-medium uppercase">
                                  {doc.file_type.replace('.', '')}
                                </span>
                                <span className="px-1.5 py-0.5 rounded bg-violet-50 text-violet-800 font-medium">
                                  {getScopeLabel(doc.crop_scope)}
                                </span>
                                <span className="text-slate-500 tabular-nums">
                                  {formatBytes(doc.file_size_bytes)} • {doc.chunk_count} đoạn
                                </span>
                                <span
                                  className={`px-1.5 py-0.5 rounded font-medium ${
                                    doc.is_enabled
                                      ? 'bg-emerald-100 text-emerald-800'
                                      : 'bg-slate-200 text-slate-600'
                                  }`}
                                >
                                  {doc.is_enabled ? 'Đang bật' : 'Đang tắt'}
                                </span>
                              </div>
                            </div>

                            <div className="flex items-center gap-1 shrink-0">
                              <button
                                type="button"
                                disabled={isBusy}
                                onClick={() => handleToggle(doc)}
                                title={doc.is_enabled ? 'Tạm tắt khỏi RAG' : 'Bật lại trong RAG'}
                                aria-label={
                                  doc.is_enabled
                                    ? `Tắt tài liệu ${doc.original_filename}`
                                    : `Bật tài liệu ${doc.original_filename}`
                                }
                                className={`cursor-pointer p-1.5 rounded-lg border text-xs transition-colors disabled:opacity-50 ${
                                  doc.is_enabled
                                    ? 'border-emerald-200 bg-emerald-50 text-emerald-700 hover:bg-emerald-100'
                                    : 'border-slate-200 bg-white text-slate-500 hover:bg-slate-100'
                                }`}
                              >
                                <Power className="w-3.5 h-3.5" aria-hidden="true" />
                              </button>

                              <button
                                type="button"
                                disabled={isBusy}
                                onClick={() => handleDelete(doc)}
                                title="Xóa hoàn toàn tài liệu"
                                aria-label={`Xóa tài liệu ${doc.original_filename}`}
                                className="cursor-pointer p-1.5 rounded-lg border border-rose-200 bg-rose-50 text-rose-700 hover:bg-rose-100 transition-colors disabled:opacity-50"
                              >
                                <Trash2 className="w-3.5 h-3.5" aria-hidden="true" />
                              </button>
                            </div>
                          </div>
                        </li>
                      );
                    })}
                  </ul>
                )}
              </div>
            </div>
          </>
        )}
      </div>
    </div>
  );
};
