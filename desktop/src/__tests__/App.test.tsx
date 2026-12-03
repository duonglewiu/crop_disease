import React from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import App from '../App';
import { DiagnoseE2EResponse } from '../types/diagnosis';

const MOCK_SUCCESS_RESPONSE: DiagnoseE2EResponse = {
  status: 'success',
  workflow_steps_completed: 10,
  inference_time_ms: 42.3,
  network_mode_requested: 'hybrid',
  active_treatment_source: 'Online FastAPI RAG + ChromaDB Vectorstore',
  blur_check: {
    is_blurry: false,
    laplacian_variance: 8603.76,
    threshold: 100,
    message: 'Độ sắc nét đạt chuẩn.',
  },
  classification: {
    raw_label: 'Potato___Late_blight',
    crop_name: 'Potato',
    disease_name: 'Late blight',
    disease_vi: 'Bệnh mốc sương khoai tây (Late Blight)',
    confidence: 0.948,
    tta_applied: true,
    user_crop_filter: 'Potato',
    top_predictions: [
      {
        label: 'Potato___Late_blight',
        crop_name: 'Potato',
        disease_name: 'Late blight',
        disease_vi: 'Bệnh mốc sương khoai tây (Late Blight)',
        confidence: 0.948,
      },
      {
        label: 'Potato___Early_blight',
        crop_name: 'Potato',
        disease_name: 'Early blight',
        disease_vi: 'Bệnh đốm vòng khoai tây (Early Blight)',
        confidence: 0.041,
      },
    ],
  },
  segmentation: {
    severity_percentage: 28.4,
    severity_level: 'Trung bình (15% - 40%)',
    lesion_pixels: 14210,
    total_pixels: 50035,
    mask_overlay_base64: 'data:image/png;base64,MOCK_UNET_OVERLAY',
  },
  offline_treatment: {
    found: true,
    source: 'Offline SQLite Database (disease_treatments.db)',
    crop_name: 'Potato',
    disease_name: 'Late blight',
    disease_vi: 'Bệnh mốc sương khoai tây (Phytophthora infestans)',
    severity_threshold: 15,
    chemical_treatment: 'Phun Metalaxyl-M + Mancozeb (Ridomil Gold 68WG) liều 50g/16L.',
    biological_treatment: 'Nấm đối kháng Trichoderma viride kết hợp Bacillus subtilis.',
    preventive_measures: 'Vun luống cao thoát nước, tiêu hủy tàn dư bệnh.',
    pre_harvest_interval_days: 7,
  },
  online_rag_treatment: {
    crop_name: 'Potato',
    disease_name: 'Late blight',
    severity_level: 'Trung bình (15% - 40%)',
    immediate_actions: [
      'Cắt tỉa ngay các lá nhiễm bệnh nặng.',
      'Ngưng tưới phun mưa lên tán lá.',
    ],
    chemical_treatments: [
      {
        active_ingredient: 'Metalaxyl-M + Mancozeb',
        product_name: 'Ridomil Gold 68WG',
        dosage: '50g / bình 16L',
        pre_harvest_interval_days: 14,
      },
    ],
    biological_treatments: [
      {
        method: 'Trichoderma spp.',
        description: 'Phun định kỳ 7 ngày/lần để ức chế bào tử nấm.',
      },
    ],
    prevention_guidelines: ['Luân canh khác họ Cà tối thiểu 2 vụ.'],
    source_documents: ['agricultural_guidelines.md (chunk #2)'],
  },
};

const MOCK_BLURRY_RESPONSE: DiagnoseE2EResponse = {
  status: 'rejected_blurry',
  workflow_steps_completed: 2,
  inference_time_ms: 4.1,
  network_mode_requested: 'hybrid',
  active_treatment_source: 'Rejected at Step 2 (Laplacian Blur Filter)',
  blur_check: {
    is_blurry: true,
    laplacian_variance: 0.0,
    threshold: 100,
    message: 'Ảnh bị mờ hoặc rung tay.',
  },
  classification: null,
  segmentation: null,
};

describe('AgroScan AI Redesigned UI/UX & E2E Flows', () => {
  let fetchMock: ReturnType<typeof vi.fn>;

  beforeEach(() => {
    fetchMock = vi.fn();
    globalThis.fetch = fetchMock as any;
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it('hiển thị màn hình khởi đầu tối giản, ít chữ, không emoji và ẩn tùy chọn nâng cao mặc định', () => {
    const { container } = render(<App />);

    expect(
      screen.getByRole('heading', { name: /Kiểm tra sức khỏe lá cây trong vài giây/i })
    ).toBeInTheDocument();
    expect(screen.getByText('Tự động nhận diện')).toBeInTheDocument();

    // Có sẵn 3 nút mẫu thử 1-Click gọn nhẹ
    expect(screen.getByRole('button', { name: 'Lá bệnh' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Ảnh mờ' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Lá khỏe' })).toBeInTheDocument();

    // Không hiển thị sẵn kết quả giả hay bảng thông số dài khi chưa quét
    expect(screen.queryByText(/Phác đồ điều trị khuyến nghị/i)).not.toBeInTheDocument();
    expect(screen.queryByLabelText(/Ngưỡng lọc mờ/i)).not.toBeInTheDocument();

    // Tuân thủ anti-pattern UI/UX Pro Max: không dùng emoji làm icon UI
    const emojiRegex = /[\u{1F300}-\u{1FAFF}]/u;
    expect(emojiRegex.test(container.textContent || '')).toBe(false);

    // Ô ghi chú thời tiết gọn gàng đặt trực tiếp dưới khung chọn ảnh, không có nút Tùy chỉnh/10-10 rườm rà
    expect(screen.getByLabelText(/Ghi chú thời tiết/i)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Mở tùy chỉnh nâng cao/i })).not.toBeInTheDocument();
  });

  it('thực hiện chẩn đoán chỉ với 1 lần nhấn mẫu thử và hiển thị đầy đủ kết quả + chi tiết mở rộng', async () => {
    fetchMock.mockResolvedValue({
      ok: true,
      json: async () => MOCK_SUCCESS_RESPONSE,
    });

    render(<App />);

    // Chỉ cần 1 click nút "Lá bệnh"
    fireEvent.click(screen.getByRole('button', { name: 'Lá bệnh' }));

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledTimes(1);
    });

    // Kiểm tra payload FormData gửi lên /api/v1/diagnose
    const [url, options] = fetchMock.mock.calls[0];
    expect(url).toContain('/diagnose');
    const body = options.body as FormData;
    expect(body.get('crop_filter')).toBe('');
    expect(body.get('network_mode')).toBe('hybrid');
    expect(body.get('force_analyze')).toBe('false');

    // Chuyển sang màn hình kết quả gọn gàng
    expect(
      await screen.findByRole('heading', { name: /Bệnh mốc sương khoai tây/i })
    ).toBeInTheDocument();
    expect(screen.getByText('94.8%')).toBeInTheDocument();
    expect(screen.getAllByText('28.4%').length).toBeGreaterThan(0);
    expect(screen.getByAltText('Bản đồ phân đoạn vùng bệnh U-Net')).toBeInTheDocument();

    // Phác đồ RAG mặc định hiển thị rõ ràng
    expect(screen.getByText(/Ridomil Gold 68WG/i)).toBeInTheDocument();
    expect(screen.getByText(/Cách ly 14 ngày/i)).toBeInTheDocument();

    // Mở rộng Progressive Disclosure: Top-3 xác suất, Nguồn RAG, Tiến trình 10/10 bước
    fireEvent.click(screen.getByRole('button', { name: /Chi tiết mô hình AI/i }));
    expect(screen.getByText(/Bệnh đốm vòng khoai tây/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /Nguồn trích dẫn Vector DB/i }));
    expect(screen.getByText(/agricultural_guidelines\.md/i)).toBeInTheDocument();

    // Có đủ 2 nút Xuất PDF và Xuất ảnh PNG trong TreatmentPanel
    expect(screen.getByRole('button', { name: /Xuất phác đồ PDF/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Xuất phác đồ ảnh PNG/i })).toBeInTheDocument();
  });

  it('từ chối ảnh mờ ở bước 2 và hỗ trợ nút Vẫn tiếp tục phân tích', async () => {
    fetchMock
      .mockResolvedValueOnce({
        ok: true,
        json: async () => MOCK_BLURRY_RESPONSE,
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => MOCK_SUCCESS_RESPONSE,
      });

    render(<App />);
    fireEvent.click(screen.getByRole('button', { name: 'Ảnh mờ' }));

    expect(
      await screen.findByText(/Ảnh chưa đủ độ nét để chẩn đoán/i)
    ).toBeInTheDocument();
    expect(screen.queryByText(/Phác đồ điều trị khuyến nghị/i)).not.toBeInTheDocument();

    // Bấm "Vẫn tiếp tục phân tích" -> gửi force_analyze = true
    fireEvent.click(screen.getByRole('button', { name: /Vẫn tiếp tục phân tích/i }));

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledTimes(2);
    });
    const secondBody = fetchMock.mock.calls[1][1].body as FormData;
    expect(secondBody.get('force_analyze')).toBe('true');
    expect(
      await screen.findByRole('heading', { name: /Bệnh mốc sương khoai tây/i })
    ).toBeInTheDocument();
  });

  it('tự động chẩn đoán lại ngay khi đổi loài cây hoặc chuyển chế độ Offline và hỗ trợ Quét mới', async () => {
    const offlineResponse: DiagnoseE2EResponse = {
      ...MOCK_SUCCESS_RESPONSE,
      network_mode_requested: 'offline',
      active_treatment_source: 'Offline SQLite Database',
      online_rag_treatment: null,
    };

    fetchMock
      .mockResolvedValueOnce({ ok: true, json: async () => MOCK_SUCCESS_RESPONSE })
      .mockResolvedValueOnce({ ok: true, json: async () => MOCK_SUCCESS_RESPONSE })
      .mockResolvedValueOnce({ ok: true, json: async () => offlineResponse });

    render(<App />);

    // Upload file trực tiếp vào input -> tự động chẩn đoán luôn
    const fileInput = document.getElementById('leaf-file-upload') as HTMLInputElement;
    const leafFile = new File(['leaf-bytes'], 'field_potato.png', { type: 'image/png' });
    fireEvent.change(fileInput, { target: { files: [leafFile] } });

    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1));

    // Chọn loài cây "Khoai tây" -> tự động chạy lại với crop_filter=Potato
    fireEvent.click(screen.getByRole('button', { name: 'Khoai tây' }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2));
    expect((fetchMock.mock.calls[1][1].body as FormData).get('crop_filter')).toBe('Potato');

    // Chuyển sang Offline -> tự động chạy lại với network_mode=offline và mở SQLite
    const offlineModeBtn = screen.getByRole('button', { name: 'Offline' });
    fireEvent.click(offlineModeBtn);
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(3));
    expect(offlineModeBtn).toHaveAttribute('aria-pressed', 'true');
    expect((fetchMock.mock.calls[2][1].body as FormData).get('network_mode')).toBe('offline');
    expect(await screen.findByText(/Cách ly 7 ngày/i)).toBeInTheDocument();

    // Bấm Quét mới -> quay lại trạng thái khởi đầu sạch sẽ
    fireEvent.click(screen.getByRole('button', { name: 'Quét mới' }));
    expect(
      await screen.findByRole('heading', { name: /Kiểm tra sức khỏe lá cây trong vài giây/i })
    ).toBeInTheDocument();
  });

  it('mở ngăn kéo Trợ lý Nông học AI kèm ngữ cảnh bệnh, gửi câu hỏi nhanh và xóa lịch sử SQLite', async () => {
    fetchMock
      .mockResolvedValueOnce({
        ok: true,
        json: async () => MOCK_SUCCESS_RESPONSE,
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({
          session_id: 'agro-session-test',
          answer:
            'Với Ridomil Gold 68WG (Metalaxyl-M + Mancozeb) trên khoai tây bị mốc sương, thời gian cách ly (PHI) là 14 ngày trước thu hoạch.',
          rewritten_query:
            'Thời gian cách ly thu hoạch thuốc điều trị bệnh mốc sương khoai tây Late blight',
          source_documents: [
            'agricultural_guidelines.md — 2.1. Bệnh Mốc Sương Khoai Tây',
            '[tomato | US-CA] uc_ipm_late-blight.md — Late Blight (https://ipm.ucanr.edu/agriculture/tomato/late-blight/)',
          ],
          model_used: 'gemini-3.8-flash',
        }),
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({ status: 'cleared' }),
      });

    render(<App />);

    // Quét lá bệnh trước
    fireEvent.click(screen.getByRole('button', { name: 'Lá bệnh' }));
    expect(
      await screen.findByRole('heading', { name: /Bệnh mốc sương khoai tây/i })
    ).toBeInTheDocument();

    // Mở ngăn kéo Chatbot từ nút "Hỏi chuyên gia AI" trong TreatmentPanel
    fireEvent.click(screen.getByRole('button', { name: /Hỏi chuyên gia AI/i }));
    expect(
      screen.getByRole('dialog', { name: /Trợ lý Chuyên gia Nông học AI/i })
    ).toBeInTheDocument();

    // Bấm 1-click câu hỏi gợi ý nhanh
    fireEvent.click(
      screen.getByRole('button', { name: /Thời gian cách ly thu hoạch bao lâu\?/i })
    );

    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2));

    // Xác minh payload JSON gửi lên /api/v1/rag/chat có gắn ngữ cảnh chẩn đoán lá
    const [chatUrl, chatOpts] = fetchMock.mock.calls[1];
    expect(chatUrl).toContain('/rag/chat');
    const chatPayload = JSON.parse(chatOpts.body as string);
    expect(chatPayload.diagnosis_context.crop_name).toBe('Potato');
    expect(chatPayload.diagnosis_context.disease_name).toBe('Late blight');

    // Hiển thị câu trả lời và nguồn trích dẫn (kèm thẻ link bấm trực tiếp tới UC IPM)
    expect(await screen.findByText(/thời gian cách ly \(PHI\) là 14 ngày/i)).toBeInTheDocument();
    expect(screen.getByText(/2\.1\. Bệnh Mốc Sương Khoai Tây/i)).toBeInTheDocument();
    const ucIpmLink = screen.getByRole('link', { name: /UC IPM — Late Blight/i });
    expect(ucIpmLink).toHaveAttribute('href', 'https://ipm.ucanr.edu/agriculture/tomato/late-blight/');
    expect(ucIpmLink).toHaveAttribute('target', '_blank');

    // Xóa lịch sử hội thoại
    fireEvent.click(screen.getByRole('button', { name: /Xóa lịch sử hội thoại/i }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(3));
    expect(fetchMock.mock.calls[2][0]).toContain('/rag/chat/history/');
  });

  it('đăng nhập JWT, mở ngăn kéo Kho tài liệu người dùng, tải lên, bật/tắt và xóa tài liệu tách biệt với Kho Lõi', async () => {
    localStorage.clear();
    const mockUser = {
      id: 'u_test_farmer',
      email: 'farmer@example.com',
      username: 'farmer1',
      full_name: 'Nông dân A',
      role: 'user' as const,
      max_storage_mb: 50,
      max_files: 10,
      is_active: true,
      created_at: '2026-12-03T00:00:00Z',
      used_files: 0,
      used_storage_mb: 0,
      used_chunks: 0,
    };
    const mockDoc = {
      doc_id: 'doc_test_123',
      original_filename: 'quy_trinh_ca_chua_htx.md',
      file_type: 'md',
      file_size_bytes: 2048,
      crop_scope: 'tomato',
      chunk_count: 3,
      is_enabled: true,
      sha256_hash: 'abc123',
      uploaded_at: '2026-12-02T10:00:00Z',
    };

    let currentDocs: any[] = [];
    fetchMock.mockImplementation(async (url: string, opts?: any) => {
      const method = (opts?.method || 'GET').toUpperCase();
      if (url.includes('/auth/login')) {
        return {
          ok: true,
          json: async () => ({
            access_token: 'mock-jwt-token',
            token_type: 'bearer',
            expires_in_minutes: 1440,
            user: mockUser,
          }),
        };
      }
      if (url.includes('/auth/me')) {
        return { ok: true, json: async () => mockUser };
      }
      if (url.includes('/knowledge/upload') && method === 'POST') {
        currentDocs = [mockDoc];
        return {
          ok: true,
          json: async () => ({
            status: 'success',
            message: "Đã nạp thành công 'quy_trinh_ca_chua_htx.md' (3 đoạn tri thức).",
            document: mockDoc,
          }),
        };
      }
      if (url.includes('/knowledge/documents/') && method === 'PATCH') {
        currentDocs = [{ ...mockDoc, is_enabled: false }];
        return { ok: true, json: async () => currentDocs[0] };
      }
      if (url.includes('/knowledge/documents/') && method === 'DELETE') {
        currentDocs = [];
        return {
          ok: true,
          json: async () => ({
            status: 'deleted',
            doc_id: 'doc_test_123',
            original_filename: 'quy_trinh_ca_chua_htx.md',
            deleted_chunks: 3,
          }),
        };
      }
      return {
        ok: true,
        json: async () => ({
          documents: currentDocs,
          total_documents: currentDocs.length,
          enabled_documents: currentDocs.filter((d) => d.is_enabled).length,
          total_user_chunks: currentDocs.reduce((a, d) => a + d.chunk_count, 0),
          core_chunks: 3672,
          user_collection: 'crop_disease_user_uploads_v1',
        }),
      };
    });

    render(<App />);

    // 1. Chưa đăng nhập -> mở Kho tài liệu thấy màn hình yêu cầu đăng nhập
    fireEvent.click(screen.getByRole('button', { name: /Mở Kho tài liệu/i }));
    expect(
      screen.getByText(/Cần đăng nhập để quản lý Kho tài liệu riêng/i)
    ).toBeInTheDocument();

    // 2. Đăng nhập qua AuthModal
    fireEvent.click(screen.getByRole('button', { name: /Đăng nhập \/ Đăng ký ngay/i }));
    fireEvent.change(screen.getByLabelText(/Email hoặc tên đăng nhập/i), {
      target: { value: 'farmer1' },
    });
    fireEvent.change(screen.getByLabelText(/Mật khẩu/i), {
      target: { value: 'secret123' },
    });
    fireEvent.submit(screen.getByLabelText(/Mật khẩu/i).closest('form')!);

    // 3. Sau đăng nhập -> hiển thị thống kê Kho Lõi (3.672 đoạn) & Hạn mức
    expect(await screen.findByText(/3\.672 đoạn/i)).toBeInTheDocument();

    // 4. Chọn file .md và tải lên
    const fileInput = document.getElementById('user-knowledge-file-input') as HTMLInputElement;
    const sampleFile = new File(['# Quy trinh ca chua'], 'quy_trinh_ca_chua_htx.md', {
      type: 'text/markdown',
    });
    fireEvent.change(fileInput, { target: { files: [sampleFile] } });
    fireEvent.change(screen.getByLabelText(/Phân vùng loài cây áp dụng/i), {
      target: { value: 'tomato' },
    });

    fireEvent.click(screen.getByRole('button', { name: /Tải lên & Nhúng/i }));
    expect(await screen.findByText('Đang bật')).toBeInTheDocument();
    expect(screen.getByText('quy_trinh_ca_chua_htx.md')).toBeInTheDocument();

    // 5. Tạm tắt tài liệu
    fireEvent.click(screen.getByRole('button', { name: /Tắt tài liệu quy_trinh_ca_chua_htx\.md/i }));
    expect(await screen.findByText('Đang tắt')).toBeInTheDocument();

    // 6. Xóa tài liệu
    fireEvent.click(screen.getByRole('button', { name: /Xóa tài liệu quy_trinh_ca_chua_htx\.md/i }));
    expect(await screen.findByText(/Chưa có tài liệu cá nhân nào/i)).toBeInTheDocument();
    localStorage.clear();
  });
});
