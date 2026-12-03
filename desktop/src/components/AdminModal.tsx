import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  AlertCircle,
  CheckCircle2,
  Database,
  FolderUp,
  Loader2,
  Lock,
  Save,
  Shield,
  Unlock,
  Upload,
  Users,
  X,
} from 'lucide-react';
import { AuthUserProfile } from './AuthModal';

interface AdminUserListResponse {
  total_users: number;
  active_users: number;
  core_chunks: number;
  users: AuthUserProfile[];
}

interface AdminModalProps {
  open: boolean;
  onClose: () => void;
  apiBaseUrl: string;
  authToken: string | null;
  currentUserId: string;
}

export const AdminModal: React.FC<AdminModalProps> = ({
  open,
  onClose,
  apiBaseUrl,
  authToken,
  currentUserId,
}) => {
  const [users, setUsers] = useState<AuthUserProfile[]>([]);
  const [coreChunks, setCoreChunks] = useState(0);
  const [loading, setLoading] = useState(false);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [quotaDrafts, setQuotaDrafts] = useState<
    Record<string, { max_files: number; max_storage_mb: number }>
  >({});
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  // Admin Upload thẳng vào Kho Lõi
  const [coreFile, setCoreFile] = useState<File | null>(null);
  const [coreScope, setCoreScope] = useState<string>('general');
  const [coreRegion, setCoreRegion] = useState<string>('VN');
  const [uploadingCore, setUploadingCore] = useState<boolean>(false);
  const coreFileRef = useRef<HTMLInputElement | null>(null);

  const fetchUsers = useCallback(async () => {
    if (!authToken) return;
    setLoading(true);
    setErrorMsg(null);
    try {
      const res = await fetch(`${apiBaseUrl}/admin/users`, {
        headers: { Authorization: `Bearer ${authToken}` },
      });
      const data: AdminUserListResponse & { detail?: string } = await res
        .json()
        .catch(() => ({} as any));
      if (!res.ok) {
        throw new Error(data?.detail || `HTTP ${res.status}`);
      }
      setUsers(data.users || []);
      setCoreChunks(data.core_chunks ?? 0);
      const drafts: Record<string, { max_files: number; max_storage_mb: number }> = {};
      for (const u of data.users || []) {
        drafts[u.id] = {
          max_files: u.max_files,
          max_storage_mb: u.max_storage_mb,
        };
      }
      setQuotaDrafts(drafts);
    } catch (err: any) {
      setErrorMsg(err?.message || 'Không tải được danh sách người dùng.');
    } finally {
      setLoading(false);
    }
  }, [apiBaseUrl, authToken]);

  useEffect(() => {
    if (open) {
      fetchUsers();
    }
  }, [open, fetchUsers]);

  if (!open) return null;

  const updateUser = async (
    userId: string,
    payload: { is_active?: boolean; max_files?: number; max_storage_mb?: number }
  ) => {
    if (!authToken) return;
    setBusyId(userId);
    setErrorMsg(null);
    setSuccessMsg(null);
    try {
      const res = await fetch(`${apiBaseUrl}/admin/users/${userId}`, {
        method: 'PATCH',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${authToken}`,
        },
        body: JSON.stringify(payload),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        throw new Error(data?.detail || `Cập nhật thất bại (HTTP ${res.status}).`);
      }
      setUsers((prev) => prev.map((u) => (u.id === userId ? data : u)));
      setSuccessMsg(`Đã cập nhật tài khoản '${data.username}'.`);
    } catch (err: any) {
      setErrorMsg(err?.message || 'Không thể cập nhật người dùng.');
    } finally {
      setBusyId(null);
    }
  };

  const handleUploadCore = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!authToken || !coreFile) return;
    setUploadingCore(true);
    setErrorMsg(null);
    setSuccessMsg(null);
    try {
      const formData = new FormData();
      formData.append('file', coreFile);
      formData.append('crop_scope', coreScope);
      formData.append('region', coreRegion);

      const res = await fetch(`${apiBaseUrl}/admin/knowledge/upload-core`, {
        method: 'POST',
        headers: { Authorization: `Bearer ${authToken}` },
        body: formData,
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        throw new Error(data?.detail || `Nạp vào Kho Lõi thất bại (HTTP ${res.status}).`);
      }
      setCoreChunks(data.total_core_chunks ?? coreChunks);
      setSuccessMsg(data.message || `Đã bổ sung '${coreFile.name}' vào Kho Tri thức Lõi.`);
      setCoreFile(null);
      if (coreFileRef.current) coreFileRef.current.value = '';
    } catch (err: any) {
      setErrorMsg(err?.message || 'Không thể nạp tài liệu vào Kho Lõi.');
    } finally {
      setUploadingCore(false);
    }
  };

  const activeCount = users.filter((u) => u.is_active).length;

  return (
    <div
      className="fixed inset-0 z-50 flex justify-end bg-slate-900/40 backdrop-blur-[1px]"
      role="dialog"
      aria-modal="true"
      aria-label="Quản trị hệ thống và người dùng"
    >
      <div className="w-full max-w-2xl bg-white h-full shadow-2xl border-l border-slate-200 flex flex-col">
        <div className="px-5 py-4 border-b border-slate-200 flex items-center justify-between bg-slate-50/80">
          <div className="flex items-center gap-2.5">
            <div className="w-9 h-9 rounded-xl bg-amber-100 text-amber-800 flex items-center justify-center">
              <Shield className="w-5 h-5" aria-hidden="true" />
            </div>
            <div>
              <h2 className="text-sm font-bold text-slate-900">
                Quản trị Người dùng &amp; Hạn mức (Admin)
              </h2>
              <p className="text-[11px] text-slate-500">
                Phân quyền RBAC, khóa/mở tài khoản và quản lý Quota lưu trữ từng người dùng
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Đóng bảng quản trị"
            className="cursor-pointer p-1.5 rounded-lg text-slate-500 hover:text-slate-800 hover:bg-slate-200/70"
          >
            <X className="w-4 h-4" aria-hidden="true" />
          </button>
        </div>

        {/* Summary cards */}
        <div className="px-5 py-3 border-b border-slate-200 bg-slate-50/40 grid grid-cols-3 gap-2.5">
          <div className="rounded-xl border border-slate-200 bg-white px-3 py-2">
            <div className="text-[11px] text-slate-500 flex items-center gap-1">
              <Users className="w-3.5 h-3.5 text-slate-600" aria-hidden="true" />
              <span>Tổng tài khoản</span>
            </div>
            <div className="text-sm font-bold text-slate-900 tabular-nums mt-0.5">
              {users.length} ({activeCount} mở)
            </div>
          </div>
          <div className="rounded-xl border border-emerald-200 bg-emerald-50/50 px-3 py-2">
            <div className="text-[11px] text-emerald-800 flex items-center gap-1">
              <Database className="w-3.5 h-3.5" aria-hidden="true" />
              <span>Kho Lõi (ChromaDB)</span>
            </div>
            <div className="text-sm font-bold text-emerald-950 tabular-nums mt-0.5">
              {coreChunks.toLocaleString('vi-VN')} đoạn
            </div>
          </div>
          <div className="rounded-xl border border-violet-200 bg-violet-50/50 px-3 py-2">
            <div className="text-[11px] text-violet-800">Tổng tệp người dùng</div>
            <div className="text-sm font-bold text-violet-950 tabular-nums mt-0.5">
              {users.reduce((acc, u) => acc + u.used_files, 0)} tệp
            </div>
          </div>
        </div>

        <div className="flex-1 overflow-y-auto px-5 py-4 space-y-4">
          {/* Admin Upload thẳng vào Kho Tri thức Lõi */}
          <form
            onSubmit={handleUploadCore}
            className="rounded-2xl border border-emerald-200 bg-emerald-50/40 p-4 space-y-3"
          >
            <div className="flex items-center justify-between gap-2">
              <span className="text-xs font-bold text-emerald-950 flex items-center gap-1.5">
                <FolderUp className="w-4 h-4 text-emerald-700" aria-hidden="true" />
                Bổ sung tài liệu chuẩn vào Kho Lõi (Toàn hệ thống dùng chung)
              </span>
              <span className="text-[11px] text-emerald-700">.PDF, .DOCX, .MD, .TXT</span>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-12 gap-2 items-center">
              <div className="sm:col-span-5">
                <input
                  ref={coreFileRef}
                  type="file"
                  accept=".pdf,.docx,.md,.txt"
                  aria-label="Chọn tài liệu bổ sung vào Kho Lõi"
                  onChange={(e) => setCoreFile(e.target.files?.[0] || null)}
                  className="block w-full text-[11px] text-slate-700 file:mr-2 file:py-1.5 file:px-2.5 file:rounded-lg file:border-0 file:text-[11px] file:font-semibold file:bg-emerald-700 file:text-white hover:file:bg-emerald-800 cursor-pointer"
                />
              </div>
              <div className="sm:col-span-3">
                <select
                  aria-label="Phân vùng loài cây Kho Lõi"
                  value={coreScope}
                  onChange={(e) => setCoreScope(e.target.value)}
                  className="w-full text-xs px-2 py-1.5 rounded-lg border border-emerald-200 bg-white text-slate-800"
                >
                  <option value="general">Chung (General)</option>
                  <option value="tomato">Cà chua</option>
                  <option value="potato">Khoai tây</option>
                  <option value="corn">Ngô / Bắp</option>
                  <option value="pepper">Ớt chuông</option>
                  <option value="apple">Táo</option>
                  <option value="grape">Nho</option>
                  <option value="orange">Cam / Có múi</option>
                  <option value="strawberry">Dâu tây</option>
                  <option value="cherry">Anh đào</option>
                  <option value="peach">Đào</option>
                  <option value="soybean">Đậu tương</option>
                </select>
              </div>
              <div className="sm:col-span-2">
                <select
                  aria-label="Nguồn vùng Kho Lõi"
                  value={coreRegion}
                  onChange={(e) => setCoreRegion(e.target.value)}
                  className="w-full text-xs px-2 py-1.5 rounded-lg border border-emerald-200 bg-white text-slate-800"
                >
                  <option value="VN">VN</option>
                  <option value="US-CA">US-CA</option>
                  <option value="Global">Global</option>
                </select>
              </div>
              <div className="sm:col-span-2">
                <button
                  type="submit"
                  disabled={!coreFile || uploadingCore}
                  className="w-full cursor-pointer inline-flex items-center justify-center gap-1 text-xs font-semibold px-2.5 py-1.5 rounded-lg bg-emerald-700 hover:bg-emerald-800 text-white disabled:opacity-50"
                >
                  {uploadingCore ? (
                    <Loader2 className="w-3.5 h-3.5 animate-spin" aria-hidden="true" />
                  ) : (
                    <Upload className="w-3.5 h-3.5" aria-hidden="true" />
                  )}
                  <span>Nạp Lõi</span>
                </button>
              </div>
            </div>
          </form>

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

          {loading ? (
            <div className="py-10 flex items-center justify-center gap-2 text-xs text-slate-500">
              <Loader2 className="w-4 h-4 animate-spin" aria-hidden="true" />
              <span>Đang tải danh sách người dùng...</span>
            </div>
          ) : (
            <ul className="space-y-3">
              {users.map((u) => {
                const isSelf = u.id === currentUserId;
                const isBusy = busyId === u.id;
                const draft = quotaDrafts[u.id] || {
                  max_files: u.max_files,
                  max_storage_mb: u.max_storage_mb,
                };
                return (
                  <li
                    key={u.id}
                    className={`rounded-xl border p-3.5 space-y-2.5 ${
                      u.is_active ? 'bg-white border-slate-200' : 'bg-slate-50 border-rose-200/70 opacity-80'
                    }`}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <div className="flex items-center gap-1.5 flex-wrap">
                          <span className="text-xs font-bold text-slate-900">{u.full_name}</span>
                          <span className="text-[11px] text-slate-500">@{u.username}</span>
                          <span
                            className={`px-1.5 py-0.5 rounded text-[10px] font-semibold uppercase ${
                              u.role === 'admin'
                                ? 'bg-amber-100 text-amber-800'
                                : 'bg-slate-100 text-slate-700'
                            }`}
                          >
                            {u.role}
                          </span>
                          <span
                            className={`px-1.5 py-0.5 rounded text-[10px] font-semibold ${
                              u.is_active
                                ? 'bg-emerald-100 text-emerald-800'
                                : 'bg-rose-100 text-rose-800'
                            }`}
                          >
                            {u.is_active ? 'Hoạt động' : 'Đã khóa'}
                          </span>
                        </div>
                        <p className="text-[11px] text-slate-500 mt-0.5">{u.email}</p>
                        <p className="text-[11px] text-slate-600 mt-1 tabular-nums">
                          Đã dùng: <strong>{u.used_files}/{u.max_files}</strong> tệp •{' '}
                          <strong>{u.used_storage_mb.toFixed(2)}/{u.max_storage_mb} MB</strong> •{' '}
                          <strong>{u.used_chunks}</strong> đoạn vector
                        </p>
                      </div>

                      {!isSelf && (
                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={() => updateUser(u.id, { is_active: !u.is_active })}
                          className={`cursor-pointer inline-flex items-center gap-1 text-[11px] font-semibold px-2.5 py-1.5 rounded-lg border transition-colors disabled:opacity-50 ${
                            u.is_active
                              ? 'border-rose-200 bg-rose-50 text-rose-700 hover:bg-rose-100'
                              : 'border-emerald-200 bg-emerald-50 text-emerald-700 hover:bg-emerald-100'
                          }`}
                        >
                          {u.is_active ? (
                            <>
                              <Lock className="w-3 h-3" aria-hidden="true" />
                              <span>Khóa</span>
                            </>
                          ) : (
                            <>
                              <Unlock className="w-3 h-3" aria-hidden="true" />
                              <span>Mở khóa</span>
                            </>
                          )}
                        </button>
                      )}
                    </div>

                    {/* Inline Quota editor */}
                    <div className="flex flex-wrap items-center gap-2 pt-2 border-t border-slate-100 text-[11px]">
                      <label className="flex items-center gap-1 text-slate-600">
                        <span>Tối đa tệp:</span>
                        <input
                          type="number"
                          min={1}
                          max={500}
                          value={draft.max_files}
                          onChange={(e) =>
                            setQuotaDrafts((prev) => ({
                              ...prev,
                              [u.id]: { ...draft, max_files: Number(e.target.value) || 1 },
                            }))
                          }
                          className="w-16 px-2 py-1 rounded border border-slate-300 text-slate-800 tabular-nums"
                        />
                      </label>
                      <label className="flex items-center gap-1 text-slate-600">
                        <span>Tối đa MB:</span>
                        <input
                          type="number"
                          min={1}
                          max={2048}
                          value={draft.max_storage_mb}
                          onChange={(e) =>
                            setQuotaDrafts((prev) => ({
                              ...prev,
                              [u.id]: { ...draft, max_storage_mb: Number(e.target.value) || 1 },
                            }))
                          }
                          className="w-20 px-2 py-1 rounded border border-slate-300 text-slate-800 tabular-nums"
                        />
                      </label>
                      <button
                        type="button"
                        disabled={isBusy}
                        onClick={() =>
                          updateUser(u.id, {
                            max_files: draft.max_files,
                            max_storage_mb: draft.max_storage_mb,
                          })
                        }
                        className="cursor-pointer inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-900 text-white font-semibold disabled:opacity-50"
                      >
                        <Save className="w-3 h-3" aria-hidden="true" />
                        <span>Lưu Quota</span>
                      </button>
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
        </div>
      </div>
    </div>
  );
};
