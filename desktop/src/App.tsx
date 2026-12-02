import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  BookOpen,
  Cloud,
  HardDrive,
  History,
  Leaf,
  LogIn,
  LogOut,
  MessageSquare,
  Shield,
  User,
  X,
  Zap,
} from 'lucide-react';
import { CropFilter } from './components/CropFilter';
import { CameraCapture } from './components/CameraCapture';
import { DiagnosisCard } from './components/DiagnosisCard';
import { TreatmentPanel } from './components/TreatmentPanel';
import { ChatAssistant } from './components/ChatAssistant';
import { KnowledgeDrawer } from './components/KnowledgeDrawer';
import { AuthModal, AuthUserProfile } from './components/AuthModal';
import { AdminModal } from './components/AdminModal';
import { HistoryDrawer, SavedDiagnosisRecord } from './components/HistoryDrawer';
import { exportTreatmentToImage, exportTreatmentToPDF } from './utils/exportTreatment';
import { DiagnoseE2EResponse, NetworkMode } from './types/diagnosis';

declare global {
  interface Window {
    electronAPI?: {
      diagnoseE2E: (payload: any) => Promise<DiagnoseE2EResponse>;
    };
  }
}

const BLUR_THRESHOLD = 100;

const RAW_API_URL =
  ((import.meta as any).env?.VITE_API_BASE_URL || 'http://localhost:8000/api/v1').replace(
    /\/+$/,
    ''
  );
const API_BASE_URL = RAW_API_URL.endsWith('/api/v1')
  ? RAW_API_URL
  : `${RAW_API_URL}/api/v1`;

export const App: React.FC = () => {
  // Mặc định Tự động (không ép người dùng chọn loài cây trước)
  const [selectedCrop, setSelectedCrop] = useState<string>('');
  const [networkMode, setNetworkMode] = useState<NetworkMode>('hybrid');
  const [userNotes, setUserNotes] = useState<string>('');

  // Các ngăn kéo & hộp thoại
  const [showChat, setShowChat] = useState<boolean>(false);
  const [showKnowledge, setShowKnowledge] = useState<boolean>(false);
  const [showHistory, setShowHistory] = useState<boolean>(false);
  const [showAuth, setShowAuth] = useState<boolean>(false);
  const [showAdmin, setShowAdmin] = useState<boolean>(false);
  const [historySaved, setHistorySaved] = useState<boolean>(false);
  const [authToken, setAuthToken] = useState<string | null>(() => {
    try {
      return localStorage.getItem('agroscan_auth_token');
    } catch {
      return null;
    }
  });
  const [currentUser, setCurrentUser] = useState<AuthUserProfile | null>(null);
  const [chatSessionId, setChatSessionId] = useState<string>(
    () => `agro-session-${Date.now()}`
  );

  const fetchMyProfile = useCallback(async (token: string | null) => {
    if (!token) {
      setCurrentUser(null);
      return;
    }
    try {
      const res = await fetch(`${API_BASE_URL}/auth/me`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (!res.ok) {
        if (res.status === 401 || res.status === 403) {
          setAuthToken(null);
          setCurrentUser(null);
          try {
            localStorage.removeItem('agroscan_auth_token');
          } catch {
            // ignore
          }
        }
        return;
      }
      const profile: AuthUserProfile = await res.json();
      setCurrentUser(profile);
    } catch {
      // Giữ trạng thái hiện tại nếu mạng tạm mất
    }
  }, []);

  useEffect(() => {
    if (authToken) {
      fetchMyProfile(authToken);
    }
  }, [authToken, fetchMyProfile]);

  const handleAuthenticated = (token: string, user: AuthUserProfile) => {
    setAuthToken(token);
    setCurrentUser(user);
    setChatSessionId(`agro-${user.id}-${Date.now()}`);
    try {
      localStorage.setItem('agroscan_auth_token', token);
    } catch {
      // ignore
    }
  };

  const handleLogout = () => {
    setAuthToken(null);
    setCurrentUser(null);
    setShowAdmin(false);
    setChatSessionId(`agro-session-${Date.now()}`);
    try {
      localStorage.removeItem('agroscan_auth_token');
    } catch {
      // ignore
    }
  };

  const [loading, setLoading] = useState<boolean>(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [currentFile, setCurrentFile] = useState<File | null>(null);
  const [fileName, setFileName] = useState<string>('');
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [e2eResult, setE2eResult] = useState<DiagnoseE2EResponse | null>(null);
  const [ragLoading, setRagLoading] = useState<boolean>(false);
  const diagnosisReqIdRef = useRef<number>(0);

  const saveToUserHistory = async (
    visionData: DiagnoseE2EResponse,
    ragPlan: any,
    activeSource: string
  ) => {
    if (!authToken || !visionData.classification) return;
    try {
      const res = await fetch(`${API_BASE_URL}/history`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${authToken}`,
        },
        body: JSON.stringify({
          crop_name: visionData.classification.crop_name,
          disease_name: visionData.classification.disease_name,
          disease_vi: visionData.classification.disease_vi,
          raw_label: visionData.classification.raw_label,
          confidence: visionData.classification.confidence,
          severity_percentage: visionData.segmentation?.severity_percentage ?? 0,
          severity_level: visionData.segmentation?.severity_level ?? '',
          active_treatment_source: activeSource,
          user_notes: userNotes || '',
          mask_overlay_base64: visionData.segmentation?.mask_overlay_base64 ?? null,
          offline_treatment: visionData.offline_treatment ?? null,
          online_rag_treatment: ragPlan ?? null,
        }),
      });
      if (res.ok) {
        setHistorySaved(true);
      }
    } catch {
      // Không làm gián đoạn trải nghiệm quét lá nếu lưu lịch sử tạm lỗi
    }
  };

  const handleLoadHistoryRecord = (rec: SavedDiagnosisRecord) => {
    setPreviewUrl(rec.mask_overlay_base64 || null);
    setFileName(`${rec.crop_name} (${rec.disease_name})`);
    setHistorySaved(true);
    setE2eResult({
      status: 'success',
      workflow_steps_completed: 10,
      inference_time_ms: 0,
      network_mode_requested: networkMode,
      active_treatment_source: rec.active_treatment_source,
      blur_check: {
        is_blurry: false,
        laplacian_variance: 200,
        threshold: BLUR_THRESHOLD,
        message: 'Bản ghi được khôi phục từ Lịch sử chẩn đoán.',
      },
      classification: {
        raw_label: rec.raw_label || rec.disease_name,
        crop_name: rec.crop_name,
        disease_name: rec.disease_name,
        disease_vi: rec.disease_vi,
        confidence: rec.confidence,
        tta_applied: true,
        user_crop_filter: rec.crop_name,
        top_predictions: [
          {
            label: rec.raw_label || rec.disease_name,
            crop_name: rec.crop_name,
            disease_name: rec.disease_name,
            disease_vi: rec.disease_vi,
            confidence: rec.confidence,
          },
        ],
      },
      segmentation: {
        severity_percentage: rec.severity_percentage,
        severity_level: rec.severity_level,
        lesion_pixels: 0,
        total_pixels: 65536,
        mask_overlay_base64: rec.mask_overlay_base64 || '',
      },
      offline_treatment: rec.offline_treatment ?? undefined,
      online_rag_treatment: rec.online_rag_treatment ?? undefined,
    });
  };

  const fetchTreatmentPhase2 = async (
    reqId: number,
    visionData: DiagnoseE2EResponse,
    modeOverride: NetworkMode
  ) => {
    const cls = visionData.classification;
    if (!cls) return;

    setRagLoading(true);
    const payload = {
      crop_name: cls.crop_name,
      disease_name: cls.disease_name,
      severity_percentage: visionData.segmentation?.severity_percentage ?? 0,
      user_notes: userNotes || 'Chẩn đoán trực tiếp từ ảnh lá cây qua luồng End-to-End',
    };

    try {
      let ragPlan = null;
      let nextSource = visionData.active_treatment_source;

      if (modeOverride === 'hybrid' || modeOverride === 'online') {
        try {
          const ragHeaders: Record<string, string> = {
            'Content-Type': 'application/json',
          };
          if (authToken) {
            ragHeaders.Authorization = `Bearer ${authToken}`;
          }
          const res = await fetch(`${API_BASE_URL}/rag/treatment`, {
            method: 'POST',
            headers: ragHeaders,
            body: JSON.stringify(payload),
          });
          if (res.ok) {
            ragPlan = await res.json();
            nextSource = 'Online FastAPI RAG + ChromaDB Vectorstore';
          }
        } catch {
          // Rơi xuống tầng dự phòng Offline SLM bên dưới nếu Hybrid
        }
      }

      if (!ragPlan && (modeOverride === 'offline' || modeOverride === 'hybrid')) {
        try {
          const offRes = await fetch(`${API_BASE_URL}/rag/treatment/offline`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload),
          });
          if (offRes.ok) {
            ragPlan = await offRes.json();
            nextSource = 'Offline Local SLM (Ollama + SQLite)';
          }
        } catch {
          // Giữ nguyên phác đồ SQLite tĩnh đã có sẵn từ Pha 1
        }
      }

      if (diagnosisReqIdRef.current !== reqId) return;
      if (ragPlan) {
        setE2eResult((prev) =>
          prev
            ? {
                ...prev,
                online_rag_treatment: ragPlan,
                active_treatment_source: nextSource,
              }
            : prev
        );
      }
      // Tự động lưu phác đồ hoàn chỉnh vào lịch sử cá nhân nếu đã đăng nhập
      void saveToUserHistory(visionData, ragPlan, nextSource);
    } finally {
      if (diagnosisReqIdRef.current === reqId) {
        setRagLoading(false);
      }
    }
  };

  const runFullDiagnosis = async (
    fileToUse: File | null = currentFile,
    modeOverride: NetworkMode = networkMode,
    forceAnalyze: boolean = false,
    cropOverride: string = selectedCrop
  ) => {
    if (!fileToUse) return;

    const reqId = ++diagnosisReqIdRef.current;
    setLoading(true);
    setRagLoading(false);
    setHistorySaved(false);
    setErrorMsg(null);

    try {
      // Pha 1 (~2 giây): Chạy nhanh Vision ONNX (SwinV2 38 lớp + U-Net) + SQLite Offline
      const formData = new FormData();
      formData.append('file', fileToUse);
      formData.append('crop_filter', cropOverride);
      formData.append('network_mode', modeOverride);
      formData.append('blur_threshold', String(BLUR_THRESHOLD));
      formData.append('user_notes', userNotes);
      formData.append('force_analyze', String(forceAnalyze));
      formData.append('skip_rag', 'true');

      const diagHeaders: Record<string, string> = {};
      if (authToken) {
        diagHeaders.Authorization = `Bearer ${authToken}`;
      }
      const response = await fetch(`${API_BASE_URL}/diagnose`, {
        method: 'POST',
        headers: diagHeaders,
        body: formData,
      });

      if (!response.ok) {
        throw new Error(`HTTP ${response.status}`);
      }

      const data: DiagnoseE2EResponse = await response.json();
      if (diagnosisReqIdRef.current !== reqId) return;

      setE2eResult(data);
      setLoading(false);

      // Pha 2 (nền, không chặn màn hình): Tự động gọi RAG Online hoặc Ollama Offline để làm giàu phác đồ
      if (data.status === 'success' && data.classification && !data.online_rag_treatment) {
        void fetchTreatmentPhase2(reqId, data, modeOverride);
      } else if (data.status === 'success' && data.classification && data.online_rag_treatment) {
        void saveToUserHistory(data, data.online_rag_treatment, data.active_treatment_source);
      }
      return;
    } catch (apiErr: any) {
      if (window.electronAPI?.diagnoseE2E) {
        try {
          const arrayBuffer = await fileToUse.arrayBuffer();
          const ipcData = await window.electronAPI.diagnoseE2E({
            imageBuffer: arrayBuffer,
            cropFilter: cropOverride,
            networkMode: modeOverride,
            blurThreshold: BLUR_THRESHOLD,
            userNotes,
            forceAnalyze,
          });
          setE2eResult(ipcData);
          return;
        } catch (ipcErr: any) {
          setErrorMsg(`Lỗi Electron IPC: ${ipcErr?.message || ipcErr}`);
        }
      } else {
        setErrorMsg(
          `Không kết nối được Backend (${API_BASE_URL}/diagnose). Hãy kiểm tra container Docker hoặc Uvicorn.`
        );
      }
    } finally {
      if (diagnosisReqIdRef.current === reqId) {
        setLoading(false);
      }
    }
  };

  const handleImageSelected = (file: File, url: string) => {
    setCurrentFile(file);
    setFileName(file.name);
    setPreviewUrl(url);
    runFullDiagnosis(file, networkMode, false, selectedCrop);
  };

  const handleCropChange = (crop: string) => {
    setSelectedCrop(crop);
    if (currentFile) {
      runFullDiagnosis(currentFile, networkMode, false, crop);
    }
  };

  const handleModeChange = (mode: NetworkMode) => {
    setNetworkMode(mode);
    if (currentFile) {
      runFullDiagnosis(currentFile, mode, false, selectedCrop);
    }
  };

  const handleReset = () => {
    setCurrentFile(null);
    setFileName('');
    setPreviewUrl(null);
    setE2eResult(null);
    setErrorMsg(null);
    setChatSessionId(`agro-session-${Date.now()}`);
  };

  return (
    <div className="min-h-screen bg-[#F6FAF7] text-slate-900">
      {/* Sticky Minimal Top Navigation Bar */}
      <header className="sticky top-0 z-30 bg-white/90 backdrop-blur-md border-b border-slate-200/80">
        <div className="max-w-6xl mx-auto px-4 md:px-6 h-14 flex items-center justify-between gap-3">
          <div className="flex items-center gap-2.5 min-w-0">
            <div className="w-8 h-8 rounded-xl bg-emerald-700 text-white flex items-center justify-center shrink-0">
              <Leaf className="w-4 h-4" aria-hidden="true" />
            </div>
            <span className="font-bold text-sm md:text-base text-slate-900 truncate">
              AgroScan AI
            </span>
          </div>

          <div className="flex items-center gap-2">
            {/* Bộ chuyển mạch Hybrid Network 1-Click */}
            <div
              role="group"
              aria-label="Chế độ định tuyến mạng"
              className="inline-flex rounded-xl bg-slate-100 p-0.5 border border-slate-200"
            >
              <button
                type="button"
                aria-pressed={networkMode === 'hybrid'}
                onClick={() => handleModeChange('hybrid')}
                className={`cursor-pointer inline-flex items-center gap-1 text-xs font-medium px-2.5 py-1.5 rounded-lg transition-colors duration-200 ${networkMode === 'hybrid'
                  ? 'bg-emerald-700 text-white shadow-sm'
                  : 'text-slate-700 hover:text-slate-900'
                  }`}
              >
                <Zap className="w-3.5 h-3.5" aria-hidden="true" />
                <span className="hidden sm:inline">Auto</span>
              </button>
              <button
                type="button"
                aria-pressed={networkMode === 'online'}
                onClick={() => handleModeChange('online')}
                className={`cursor-pointer inline-flex items-center gap-1 text-xs font-medium px-2.5 py-1.5 rounded-lg transition-colors duration-200 ${networkMode === 'online'
                  ? 'bg-cyan-700 text-white shadow-sm'
                  : 'text-slate-700 hover:text-slate-900'
                  }`}
              >
                <Cloud className="w-3.5 h-3.5" aria-hidden="true" />
                <span className="hidden sm:inline">Cloud RAG</span>
              </button>
              <button
                type="button"
                aria-pressed={networkMode === 'offline'}
                onClick={() => handleModeChange('offline')}
                className={`cursor-pointer inline-flex items-center gap-1 text-xs font-medium px-2.5 py-1.5 rounded-lg transition-colors duration-200 ${networkMode === 'offline'
                  ? 'bg-slate-800 text-white shadow-sm'
                  : 'text-slate-700 hover:text-slate-900'
                  }`}
              >
                <HardDrive className="w-3.5 h-3.5" aria-hidden="true" />
                <span className="hidden sm:inline">Offline</span>
              </button>
            </div>

            {/* Nút mở Lịch sử phác đồ đã lưu */}
            <button
              type="button"
              onClick={() => setShowHistory(true)}
              aria-label="Mở Lịch sử phác đồ"
              className="cursor-pointer inline-flex items-center gap-1.5 text-xs font-semibold px-2.5 py-1.5 rounded-xl bg-white hover:bg-slate-50 border border-slate-200 text-slate-700 transition-colors duration-200"
            >
              <History className="w-3.5 h-3.5 text-emerald-700" aria-hidden="true" />
              <span className="hidden md:inline">Lịch sử</span>
            </button>

            {/* Nút mở Kho tài liệu người dùng tách biệt */}
            <button
              type="button"
              onClick={() => setShowKnowledge(true)}
              aria-label="Mở Kho tài liệu"
              className="cursor-pointer inline-flex items-center gap-1.5 text-xs font-semibold px-2.5 py-1.5 rounded-xl bg-violet-50 hover:bg-violet-100 border border-violet-200 text-violet-900 transition-colors duration-200"
            >
              <BookOpen className="w-3.5 h-3.5 text-violet-700" aria-hidden="true" />
              <span className="hidden sm:inline">Kho tài liệu</span>
            </button>

            {/* Nút Đăng nhập / Tài khoản + Quản trị Admin */}
            {currentUser ? (
              <div className="inline-flex items-center gap-1">
                {currentUser.role === 'admin' && (
                  <button
                    type="button"
                    onClick={() => setShowAdmin(true)}
                    aria-label="Mở Quản trị Admin"
                    className="cursor-pointer inline-flex items-center gap-1 text-xs font-semibold px-2.5 py-1.5 rounded-xl bg-amber-50 hover:bg-amber-100 border border-amber-200 text-amber-900 transition-colors duration-200"
                  >
                    <Shield className="w-3.5 h-3.5 text-amber-700" aria-hidden="true" />
                    <span className="hidden md:inline">Quản trị</span>
                  </button>
                )}
                <span
                  title={`${currentUser.full_name} (${currentUser.email})`}
                  className="hidden lg:inline-flex items-center gap-1 text-xs font-medium px-2.5 py-1.5 rounded-xl bg-slate-100 border border-slate-200 text-slate-700"
                >
                  <User className="w-3.5 h-3.5 text-slate-500" aria-hidden="true" />
                  <span className="max-w-[90px] truncate">{currentUser.username}</span>
                </span>
                <button
                  type="button"
                  onClick={handleLogout}
                  title="Đăng xuất"
                  aria-label="Đăng xuất"
                  className="cursor-pointer p-1.5 rounded-xl border border-slate-200 bg-white text-slate-600 hover:bg-rose-50 hover:text-rose-700 hover:border-rose-200 transition-colors duration-200"
                >
                  <LogOut className="w-3.5 h-3.5" aria-hidden="true" />
                </button>
              </div>
            ) : (
              <button
                type="button"
                onClick={() => setShowAuth(true)}
                aria-label="Đăng nhập"
                className="cursor-pointer inline-flex items-center gap-1.5 text-xs font-semibold px-2.5 py-1.5 rounded-xl bg-white hover:bg-slate-50 border border-slate-200 text-slate-700 transition-colors duration-200"
              >
                <LogIn className="w-3.5 h-3.5 text-emerald-700" aria-hidden="true" />
                <span className="hidden sm:inline">Đăng nhập</span>
              </button>
            )}

            {/* Nút mở Trợ lý Chatbot Nông học (LangChain + Gemini) */}
            <button
              type="button"
              onClick={() => setShowChat(true)}
              aria-label="Mở Trợ lý AI"
              className="cursor-pointer inline-flex items-center gap-1.5 text-xs font-semibold px-2.5 py-1.5 rounded-xl bg-emerald-50 hover:bg-emerald-100 border border-emerald-200 text-emerald-900 transition-colors duration-200"
            >
              <MessageSquare className="w-3.5 h-3.5 text-emerald-700" aria-hidden="true" />
              <span className="hidden sm:inline">Trợ lý AI</span>
            </button>
          </div>
        </div>
      </header>

      {/* Main Content */}
      <main className="max-w-6xl mx-auto px-4 md:px-6 py-6 md:py-8">
        {errorMsg && (
          <div
            role="alert"
            className="mb-5 p-3.5 bg-rose-50 border border-rose-200 text-rose-900 rounded-xl text-xs font-medium flex items-center justify-between gap-2"
          >
            <span>{errorMsg}</span>
            <button
              type="button"
              onClick={() => setErrorMsg(null)}
              aria-label="Đóng cảnh báo"
              className="cursor-pointer p-1 hover:bg-rose-100 rounded-lg"
            >
              <X className="w-4 h-4" aria-hidden="true" />
            </button>
          </div>
        )}

        {!e2eResult ? (
          /* Trạng thái Khởi đầu: Minimal Single Column tập trung tuyệt đối vào 1 hành động quét ảnh */
          <div className="max-w-xl mx-auto mt-2 md:mt-6 space-y-5">
            <div className="text-center space-y-1.5">
              <h1 className="text-2xl md:text-3xl font-bold tracking-tight text-slate-900">
                Kiểm tra sức khỏe lá cây trong vài giây
              </h1>
              <p className="text-sm text-slate-600">
                Tải ảnh hoặc chụp lá để nhận chẩn đoán bệnh và phác đồ xử lý tức thì.
              </p>
            </div>

            <div className="bg-white p-5 md:p-6 rounded-2xl border border-slate-200/90 shadow-sm space-y-5">
              <CropFilter
                selectedCrop={selectedCrop}
                onSelectCrop={handleCropChange}
              />

              <CameraCapture
                onImageSelected={handleImageSelected}
                previewUrl={previewUrl}
                fileName={fileName}
                loading={loading}
              />

              <div className="pt-2 border-t border-slate-100">
                <label
                  htmlFor="user-notes-input"
                  className="block text-xs font-medium text-slate-600 mb-1.5"
                >
                  Ghi chú thời tiết / canh tác (tùy chọn)
                </label>
                <input
                  id="user-notes-input"
                  type="text"
                  value={userNotes}
                  onChange={(e) => setUserNotes(e.target.value)}
                  placeholder="VD: Trồng nhà màng, mưa ẩm kéo dài..."
                  className="w-full text-xs px-3 py-2 rounded-xl border border-slate-200 bg-slate-50 focus:bg-white focus:outline-none focus:ring-2 focus:ring-emerald-600"
                />
              </div>
            </div>
          </div>
        ) : (
          /* Trạng thái Kết quả: Grid 2 cột cân bằng Input/Preview <-> Diagnosis & Treatment */
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
            <div className="lg:col-span-5 bg-white p-5 rounded-2xl border border-slate-200/90 shadow-sm space-y-4">
              <CameraCapture
                onImageSelected={handleImageSelected}
                previewUrl={previewUrl}
                fileName={fileName}
                loading={loading}
                compact
                onReset={handleReset}
              />

              <div className="pt-2 border-t border-slate-100">
                <CropFilter
                  selectedCrop={selectedCrop}
                  onSelectCrop={handleCropChange}
                  compact
                />
              </div>

              <div className="pt-2 border-t border-slate-100">
                <label
                  htmlFor="user-notes-input"
                  className="block text-xs font-medium text-slate-600 mb-1.5"
                >
                  Ghi chú thời tiết / canh tác
                </label>
                <div className="flex items-center gap-2">
                  <input
                    id="user-notes-input"
                    type="text"
                    value={userNotes}
                    onChange={(e) => setUserNotes(e.target.value)}
                    placeholder="VD: Trồng nhà màng, mưa ẩm kéo dài..."
                    className="flex-1 text-xs px-3 py-1.5 rounded-xl border border-slate-200 bg-slate-50 focus:bg-white focus:outline-none focus:ring-2 focus:ring-emerald-600"
                  />
                  {currentFile && (
                    <button
                      type="button"
                      disabled={loading}
                      onClick={() =>
                        runFullDiagnosis(currentFile, networkMode, false, selectedCrop)
                      }
                      className="cursor-pointer text-xs font-semibold px-3 py-1.5 rounded-xl bg-emerald-700 hover:bg-emerald-800 text-white transition-colors duration-200 disabled:opacity-50 shrink-0"
                    >
                      Áp dụng
                    </button>
                  )}
                </div>
              </div>
            </div>

            <div className="lg:col-span-7 space-y-4">
              <DiagnosisCard
                status={e2eResult.status}
                inferenceTimeMs={e2eResult.inference_time_ms}
                originalPreviewUrl={previewUrl}
                blurCheck={e2eResult.blur_check}
                classification={e2eResult.classification}
                segmentation={e2eResult.segmentation}
                onForceAnalyze={() =>
                  runFullDiagnosis(currentFile, networkMode, true, selectedCrop)
                }
              />

              {e2eResult.status === 'success' && (
                <TreatmentPanel
                  activeSource={e2eResult.active_treatment_source}
                  networkMode={networkMode}
                  offlineTreatment={e2eResult.offline_treatment}
                  onlineRagTreatment={e2eResult.online_rag_treatment}
                  loading={loading}
                  ragLoading={ragLoading}
                  historySaved={historySaved}
                  onRefreshRAG={() =>
                    runFullDiagnosis(currentFile, networkMode, false, selectedCrop)
                  }
                  onOpenChat={() => setShowChat(true)}
                  onExportPDF={() => {
                    if (!e2eResult.classification) return;
                    try {
                      exportTreatmentToPDF({
                        cropName: e2eResult.classification.crop_name,
                        diseaseName: e2eResult.classification.disease_name,
                        diseaseVi: e2eResult.classification.disease_vi,
                        confidence: e2eResult.classification.confidence,
                        severityPercentage: e2eResult.segmentation?.severity_percentage ?? 0,
                        severityLevel: e2eResult.segmentation?.severity_level ?? '',
                        activeSource: e2eResult.active_treatment_source,
                        userNotes,
                        maskOverlayBase64: e2eResult.segmentation?.mask_overlay_base64,
                        onlineRagTreatment: e2eResult.online_rag_treatment,
                        offlineTreatment: e2eResult.offline_treatment,
                      });
                    } catch (err: any) {
                      setErrorMsg(err?.message || 'Không thể xuất file PDF.');
                    }
                  }}
                  onExportImage={() => {
                    if (!e2eResult.classification) return;
                    exportTreatmentToImage({
                      cropName: e2eResult.classification.crop_name,
                      diseaseName: e2eResult.classification.disease_name,
                      diseaseVi: e2eResult.classification.disease_vi,
                      confidence: e2eResult.classification.confidence,
                      severityPercentage: e2eResult.segmentation?.severity_percentage ?? 0,
                      severityLevel: e2eResult.segmentation?.severity_level ?? '',
                      activeSource: e2eResult.active_treatment_source,
                      userNotes,
                      maskOverlayBase64: e2eResult.segmentation?.mask_overlay_base64,
                      onlineRagTreatment: e2eResult.online_rag_treatment,
                      offlineTreatment: e2eResult.offline_treatment,
                    }).catch((err: any) =>
                      setErrorMsg(err?.message || 'Không thể xuất hình ảnh PNG.')
                    );
                  }}
                />
              )}
            </div>
          </div>
        )}
      </main>

      <AuthModal
        open={showAuth}
        onClose={() => setShowAuth(false)}
        apiBaseUrl={API_BASE_URL}
        onAuthenticated={handleAuthenticated}
      />

      {currentUser?.role === 'admin' && (
        <AdminModal
          open={showAdmin}
          onClose={() => setShowAdmin(false)}
          apiBaseUrl={API_BASE_URL}
          authToken={authToken}
          currentUserId={currentUser.id}
        />
      )}

      <HistoryDrawer
        open={showHistory}
        onClose={() => setShowHistory(false)}
        apiBaseUrl={API_BASE_URL}
        authToken={authToken}
        currentUser={currentUser}
        onRequireAuth={() => setShowAuth(true)}
        onLoadRecord={handleLoadHistoryRecord}
      />

      <KnowledgeDrawer
        open={showKnowledge}
        onClose={() => setShowKnowledge(false)}
        apiBaseUrl={API_BASE_URL}
        authToken={authToken}
        currentUser={currentUser}
        onRequireAuth={() => setShowAuth(true)}
        onRefreshProfile={() => fetchMyProfile(authToken)}
      />

      <ChatAssistant
        open={showChat}
        onClose={() => setShowChat(false)}
        apiBaseUrl={API_BASE_URL}
        sessionId={chatSessionId}
        authToken={authToken}
        networkMode={networkMode}
        onSwitchToOnline={() => handleModeChange('hybrid')}
        diagnosisContext={
          e2eResult?.classification
            ? {
                crop_name: e2eResult.classification.crop_name,
                disease_name: e2eResult.classification.disease_name,
                disease_vi: e2eResult.classification.disease_vi,
                severity_percentage: e2eResult.segmentation?.severity_percentage ?? null,
                confidence: e2eResult.classification.confidence,
              }
            : null
        }
      />
    </div>
  );
};

export default App;
