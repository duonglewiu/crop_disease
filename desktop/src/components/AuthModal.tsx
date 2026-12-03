import React, { useState } from 'react';
import {
  AlertCircle,
  Loader2,
  Lock,
  LogIn,
  Mail,
  User,
  UserPlus,
  X,
} from 'lucide-react';

export interface AuthUserProfile {
  id: string;
  email: string;
  username: string;
  full_name: string;
  role: 'user' | 'admin';
  max_storage_mb: number;
  max_files: number;
  is_active: boolean;
  created_at: string;
  used_files: number;
  used_storage_mb: number;
  used_chunks: number;
}

interface AuthModalProps {
  open: boolean;
  onClose: () => void;
  apiBaseUrl: string;
  onAuthenticated: (token: string, user: AuthUserProfile) => void;
}

export const AuthModal: React.FC<AuthModalProps> = ({
  open,
  onClose,
  apiBaseUrl,
  onAuthenticated,
}) => {
  const [mode, setMode] = useState<'login' | 'register'>('login');
  const [identifier, setIdentifier] = useState('');
  const [email, setEmail] = useState('');
  const [username, setUsername] = useState('');
  const [fullName, setFullName] = useState('');
  const [password, setPassword] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  if (!open) return null;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    setErrorMsg(null);

    try {
      const endpoint = mode === 'login' ? '/auth/login' : '/auth/register';
      const body =
        mode === 'login'
          ? { identifier: identifier.trim(), password }
          : {
              email: email.trim(),
              username: username.trim(),
              full_name: fullName.trim(),
              password,
            };

      const res = await fetch(`${apiBaseUrl}${endpoint}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        throw new Error(data?.detail || `Xác thực thất bại (HTTP ${res.status}).`);
      }
      onAuthenticated(data.access_token, data.user);
      setPassword('');
      onClose();
    } catch (err: any) {
      setErrorMsg(err?.message || 'Không thể kết nối máy chủ xác thực.');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/45 backdrop-blur-[1px] p-4"
      role="dialog"
      aria-modal="true"
      aria-label="Đăng nhập hoặc đăng ký tài khoản"
    >
      <div className="w-full max-w-md rounded-2xl bg-white shadow-2xl border border-slate-200 overflow-hidden">
        <div className="px-5 py-4 border-b border-slate-200 flex items-center justify-between bg-slate-50/70">
          <div className="flex items-center gap-2">
            <div className="w-8 h-8 rounded-xl bg-emerald-100 text-emerald-700 flex items-center justify-center">
              {mode === 'login' ? (
                <LogIn className="w-4 h-4" aria-hidden="true" />
              ) : (
                <UserPlus className="w-4 h-4" aria-hidden="true" />
              )}
            </div>
            <div>
              <h2 className="text-sm font-bold text-slate-900">
                {mode === 'login' ? 'Đăng nhập AgroScan AI' : 'Đăng ký tài khoản mới'}
              </h2>
              <p className="text-[11px] text-slate-500">
                Sở hữu kho tài liệu nông học riêng biệt &amp; bảo mật JWT
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Đóng hộp thoại đăng nhập"
            className="cursor-pointer p-1.5 rounded-lg text-slate-500 hover:text-slate-800 hover:bg-slate-200/70"
          >
            <X className="w-4 h-4" aria-hidden="true" />
          </button>
        </div>

        {/* Mode switch */}
        <div className="px-5 pt-4">
          <div className="grid grid-cols-2 rounded-xl bg-slate-100 p-1 border border-slate-200">
            <button
              type="button"
              onClick={() => {
                setMode('login');
                setErrorMsg(null);
              }}
              className={`cursor-pointer text-xs font-semibold py-1.5 rounded-lg transition-colors ${
                mode === 'login'
                  ? 'bg-white text-emerald-800 shadow-sm'
                  : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              Đăng nhập
            </button>
            <button
              type="button"
              onClick={() => {
                setMode('register');
                setErrorMsg(null);
              }}
              className={`cursor-pointer text-xs font-semibold py-1.5 rounded-lg transition-colors ${
                mode === 'register'
                  ? 'bg-white text-emerald-800 shadow-sm'
                  : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              Đăng ký
            </button>
          </div>
        </div>

        <form onSubmit={handleSubmit} className="p-5 space-y-3.5">
          {errorMsg && (
            <div className="rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-800 flex items-start gap-2">
              <AlertCircle className="w-4 h-4 shrink-0 mt-0.5 text-rose-600" aria-hidden="true" />
              <span>{errorMsg}</span>
            </div>
          )}

          {mode === 'login' ? (
            <div>
              <label
                htmlFor="auth-identifier"
                className="block text-xs font-medium text-slate-700 mb-1"
              >
                Email hoặc tên đăng nhập
              </label>
              <div className="relative">
                <User
                  className="w-4 h-4 text-slate-400 absolute left-3 top-2.5"
                  aria-hidden="true"
                />
                <input
                  id="auth-identifier"
                  type="text"
                  required
                  value={identifier}
                  onChange={(e) => setIdentifier(e.target.value)}
                  placeholder="vd: admin@agroscan.ai hoặc admin"
                  className="w-full text-xs pl-9 pr-3 py-2 rounded-xl border border-slate-300 focus:outline-none focus:ring-2 focus:ring-emerald-600"
                />
              </div>
            </div>
          ) : (
            <>
              <div>
                <label
                  htmlFor="auth-email"
                  className="block text-xs font-medium text-slate-700 mb-1"
                >
                  Email
                </label>
                <div className="relative">
                  <Mail
                    className="w-4 h-4 text-slate-400 absolute left-3 top-2.5"
                    aria-hidden="true"
                  />
                  <input
                    id="auth-email"
                    type="email"
                    required
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="nongdan@example.com"
                    className="w-full text-xs pl-9 pr-3 py-2 rounded-xl border border-slate-300 focus:outline-none focus:ring-2 focus:ring-emerald-600"
                  />
                </div>
              </div>

              <div className="grid grid-cols-2 gap-2.5">
                <div>
                  <label
                    htmlFor="auth-username"
                    className="block text-xs font-medium text-slate-700 mb-1"
                  >
                    Tên đăng nhập
                  </label>
                  <input
                    id="auth-username"
                    type="text"
                    required
                    minLength={3}
                    value={username}
                    onChange={(e) => setUsername(e.target.value)}
                    placeholder="vd: htx_dalat"
                    className="w-full text-xs px-3 py-2 rounded-xl border border-slate-300 focus:outline-none focus:ring-2 focus:ring-emerald-600"
                  />
                </div>
                <div>
                  <label
                    htmlFor="auth-fullname"
                    className="block text-xs font-medium text-slate-700 mb-1"
                  >
                    Họ và tên
                  </label>
                  <input
                    id="auth-fullname"
                    type="text"
                    value={fullName}
                    onChange={(e) => setFullName(e.target.value)}
                    placeholder="Nguyễn Văn A"
                    className="w-full text-xs px-3 py-2 rounded-xl border border-slate-300 focus:outline-none focus:ring-2 focus:ring-emerald-600"
                  />
                </div>
              </div>
            </>
          )}

          <div>
            <label
              htmlFor="auth-password"
              className="block text-xs font-medium text-slate-700 mb-1"
            >
              Mật khẩu
            </label>
            <div className="relative">
              <Lock
                className="w-4 h-4 text-slate-400 absolute left-3 top-2.5"
                aria-hidden="true"
              />
              <input
                id="auth-password"
                type="password"
                required
                minLength={6}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Tối thiểu 6 ký tự"
                className="w-full text-xs pl-9 pr-3 py-2 rounded-xl border border-slate-300 focus:outline-none focus:ring-2 focus:ring-emerald-600"
              />
            </div>
          </div>

          <button
            type="submit"
            disabled={submitting}
            className="w-full cursor-pointer inline-flex items-center justify-center gap-2 text-xs font-semibold py-2.5 rounded-xl bg-emerald-700 hover:bg-emerald-800 text-white transition-colors disabled:opacity-50"
          >
            {submitting ? (
              <>
                <Loader2 className="w-4 h-4 animate-spin" aria-hidden="true" />
                <span>Đang xử lý...</span>
              </>
            ) : mode === 'login' ? (
              <span>Đăng nhập</span>
            ) : (
              <span>Tạo tài khoản</span>
            )}
          </button>
        </form>
      </div>
    </div>
  );
};
