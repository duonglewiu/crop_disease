import React, { useEffect, useRef, useState } from 'react';
import {
  BookOpen,
  Bot,
  Loader2,
  Send,
  Sparkles,
  Trash2,
  User,
  WifiOff,
  X,
} from 'lucide-react';
import {
  ChatDiagnosisContext,
  ChatUIMessage,
  NetworkMode,
} from '../types/diagnosis';

interface ChatAssistantProps {
  open: boolean;
  onClose: () => void;
  apiBaseUrl: string;
  sessionId: string;
  networkMode: NetworkMode;
  onSwitchToOnline: () => void;
  diagnosisContext?: ChatDiagnosisContext | null;
}

const QUICK_QUESTIONS = [
  'Phun thuốc lúc mấy giờ hiệu quả nhất?',
  'Thời gian cách ly thu hoạch bao lâu?',
  'Có biện pháp sinh học thay thế không?',
];

export const ChatAssistant: React.FC<ChatAssistantProps> = ({
  open,
  onClose,
  apiBaseUrl,
  sessionId,
  networkMode,
  onSwitchToOnline,
  diagnosisContext,
}) => {
  const [messages, setMessages] = useState<ChatUIMessage[]>([]);
  const [input, setInput] = useState<string>('');
  const [sending, setSending] = useState<boolean>(false);
  const [chatError, setChatError] = useState<string | null>(null);
  const bottomRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (open && typeof bottomRef.current?.scrollIntoView === 'function') {
      bottomRef.current.scrollIntoView({ behavior: 'smooth' });
    }
  }, [messages, open]);

  if (!open) return null;

  const sendQuestion = async (rawQuestion: string) => {
    const trimmed = rawQuestion.trim();
    if (!trimmed || sending) return;

    const userMsg: ChatUIMessage = {
      id: `u-${Date.now()}`,
      role: 'user',
      content: trimmed,
    };
    const assistantId = `a-${Date.now() + 1}`;

    setMessages((prev) => [...prev, userMsg]);
    setInput('');
    setSending(true);
    setChatError(null);

    const payload = {
      session_id: sessionId,
      question: trimmed,
      diagnosis_context: diagnosisContext || null,
    };

    try {
      const response = await fetch(`${apiBaseUrl}/rag/chat`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });

      if (!response.ok) {
        throw new Error(`HTTP ${response.status}`);
      }

      const data = await response.json();
      setMessages((prev) => [
        ...prev,
        {
          id: assistantId,
          role: 'assistant',
          content: data.answer || '',
          sources: data.source_documents || [],
          rewrittenQuery: data.rewritten_query,
        },
      ]);
    } catch (err: unknown) {
      const errMsg = err instanceof Error ? err.message : 'Network error';
      setChatError(
        `Không thể kết nối Chatbot RAG (${errMsg}). Hãy kiểm tra Backend và GEMINI_API_KEY.`
      );
    } finally {
      setSending(false);
    }
  };

  const handleClearHistory = async () => {
    setMessages([]);
    setChatError(null);
    try {
      await fetch(`${apiBaseUrl}/rag/chat/history/${encodeURIComponent(sessionId)}`, {
        method: 'DELETE',
      });
    } catch {
      // Bỏ qua nếu backend chưa phản hồi khi xóa
    }
  };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    sendQuestion(input);
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="Trợ lý Chuyên gia Nông học AI"
      className="fixed inset-0 z-40 flex justify-end bg-slate-950/30 backdrop-blur-[2px]"
    >
      <div className="w-full max-w-md bg-white h-full shadow-2xl border-l border-slate-200 flex flex-col">
        {/* Header */}
        <div className="px-4 py-3.5 border-b border-slate-200 flex items-center justify-between gap-2 bg-emerald-950 text-white">
          <div className="flex items-center gap-2.5 min-w-0">
            <div className="w-8 h-8 rounded-xl bg-emerald-700 flex items-center justify-center shrink-0">
              <Bot className="w-4 h-4 text-emerald-100" aria-hidden="true" />
            </div>
            <div className="min-w-0">
              <h2 className="text-sm font-bold truncate">Trợ lý Nông học AI</h2>
              <p className="text-[11px] text-emerald-200 truncate">
                {diagnosisContext?.disease_vi
                  ? `${diagnosisContext.disease_vi} (${diagnosisContext.severity_percentage?.toFixed(1) ?? 0}%)`
                  : 'LangChain + Gemini RAG'}
              </p>
            </div>
          </div>

          <div className="flex items-center gap-1">
            {messages.length > 0 && (
              <button
                type="button"
                onClick={handleClearHistory}
                title="Xóa lịch sử hội thoại"
                aria-label="Xóa lịch sử hội thoại"
                className="cursor-pointer p-1.5 rounded-lg text-emerald-200 hover:text-white hover:bg-emerald-800 transition-colors duration-200"
              >
                <Trash2 className="w-4 h-4" aria-hidden="true" />
              </button>
            )}
            <button
              type="button"
              onClick={onClose}
              aria-label="Đóng cửa sổ chat"
              className="cursor-pointer p-1.5 rounded-lg text-emerald-200 hover:text-white hover:bg-emerald-800 transition-colors duration-200"
            >
              <X className="w-4 h-4" aria-hidden="true" />
            </button>
          </div>
        </div>

        {/* Nội dung hội thoại */}
        {networkMode === 'offline' ? (
          <div className="flex-1 p-6 flex flex-col items-center justify-center text-center space-y-3">
            <div className="w-12 h-12 rounded-2xl bg-slate-100 text-slate-600 flex items-center justify-center">
              <WifiOff className="w-6 h-6" aria-hidden="true" />
            </div>
            <h3 className="text-sm font-bold text-slate-900">
              Đang ở chế độ Offline (SQLite)
            </h3>
            <p className="text-xs text-slate-600 max-w-xs leading-relaxed">
              Trợ lý hội thoại LangChain sử dụng mô hình Gemini &amp; ChromaDB trực tuyến.
            </p>
            <button
              type="button"
              onClick={onSwitchToOnline}
              className="cursor-pointer bg-emerald-700 hover:bg-emerald-800 text-white text-xs font-semibold px-4 py-2 rounded-xl transition-colors duration-200"
            >
              Chuyển sang Auto Hybrid để chat
            </button>
          </div>
        ) : (
          <>
            <div className="flex-1 overflow-y-auto p-4 space-y-3 bg-[#F6FAF7]">
              {messages.length === 0 ? (
                <div className="space-y-3 pt-2">
                  <div className="bg-white p-4 rounded-2xl border border-slate-200/80 shadow-sm space-y-1.5">
                    <div className="inline-flex items-center gap-1.5 text-xs font-semibold text-emerald-800">
                      <Sparkles className="w-3.5 h-3.5" aria-hidden="true" />
                      <span>Gợi ý câu hỏi nhanh</span>
                    </div>
                    <p className="text-xs text-slate-600 leading-relaxed">
                      {diagnosisContext?.disease_vi
                        ? `Tôi đã ghi nhận kết quả chẩn đoán "${diagnosisContext.disease_vi}". Bạn cần tư vấn thêm điểm nào?`
                        : 'Hãy chọn một câu hỏi mẫu hoặc nhập thắc mắc về bệnh cây trồng và thuốc BVTV.'}
                    </p>
                  </div>

                  <div className="space-y-2">
                    {QUICK_QUESTIONS.map((q) => (
                      <button
                        key={q}
                        type="button"
                        disabled={sending}
                        onClick={() => sendQuestion(q)}
                        className="cursor-pointer w-full text-left text-xs font-medium text-slate-800 bg-white hover:bg-emerald-50 border border-slate-200 hover:border-emerald-300 px-3.5 py-2.5 rounded-xl transition-colors duration-200"
                      >
                        {q}
                      </button>
                    ))}
                  </div>
                </div>
              ) : (
                messages.map((msg) => (
                  <div
                    key={msg.id}
                    className={`flex gap-2.5 ${
                      msg.role === 'user' ? 'justify-end' : 'justify-start'
                    }`}
                  >
                    {msg.role === 'assistant' && (
                      <div className="w-7 h-7 rounded-lg bg-emerald-700 text-white flex items-center justify-center shrink-0 mt-0.5">
                        <Bot className="w-3.5 h-3.5" aria-hidden="true" />
                      </div>
                    )}

                    <div
                      className={`max-w-[82%] rounded-2xl px-3.5 py-2.5 text-xs leading-relaxed ${
                        msg.role === 'user'
                          ? 'bg-emerald-700 text-white rounded-br-sm'
                          : 'bg-white text-slate-800 border border-slate-200/90 shadow-sm rounded-bl-sm space-y-2'
                      }`}
                    >
                      <p className="whitespace-pre-line">{msg.content}</p>

                      {msg.sources && msg.sources.length > 0 && (
                        <div className="pt-2 border-t border-slate-100 text-[11px] text-slate-500 space-y-0.5">
                          <div className="inline-flex items-center gap-1 font-medium text-emerald-800">
                            <BookOpen className="w-3 h-3" aria-hidden="true" />
                            <span>Nguồn tham khảo:</span>
                          </div>
                          <div className="truncate" title={msg.sources.join(', ')}>
                            {msg.sources[0]}
                          </div>
                        </div>
                      )}
                    </div>

                    {msg.role === 'user' && (
                      <div className="w-7 h-7 rounded-lg bg-slate-200 text-slate-700 flex items-center justify-center shrink-0 mt-0.5">
                        <User className="w-3.5 h-3.5" aria-hidden="true" />
                      </div>
                    )}
                  </div>
                ))
              )}

              {sending && (
                <div className="flex items-center gap-2 text-xs text-slate-600 pl-1">
                  <Loader2 className="w-4 h-4 animate-spin text-emerald-700" aria-hidden="true" />
                  <span>Đang tra cứu tài liệu &amp; phản hồi...</span>
                </div>
              )}

              {chatError && (
                <div
                  role="alert"
                  className="p-3 rounded-xl bg-rose-50 border border-rose-200 text-xs text-rose-800"
                >
                  {chatError}
                </div>
              )}

              <div ref={bottomRef} />
            </div>

            {/* Khung nhập câu hỏi */}
            <form
              onSubmit={handleSubmit}
              className="p-3 bg-white border-t border-slate-200 flex items-center gap-2"
            >
              <label htmlFor="agronomist-chat-input" className="sr-only">
                Nhập câu hỏi cho trợ lý nông học
              </label>
              <input
                id="agronomist-chat-input"
                type="text"
                value={input}
                onChange={(e) => setInput(e.target.value)}
                placeholder="Hỏi cách pha thuốc, thời gian cách ly..."
                disabled={sending}
                className="flex-1 text-xs px-3.5 py-2.5 rounded-xl border border-slate-300 bg-slate-50 focus:bg-white focus:outline-none focus:ring-2 focus:ring-emerald-600"
              />
              <button
                type="submit"
                disabled={sending || !input.trim()}
                aria-label="Gửi câu hỏi"
                className="cursor-pointer inline-flex items-center justify-center w-9 h-9 rounded-xl bg-emerald-700 hover:bg-emerald-800 text-white transition-colors duration-200 disabled:opacity-40"
              >
                <Send className="w-4 h-4" aria-hidden="true" />
              </button>
            </form>
          </>
        )}
      </div>
    </div>
  );
};
