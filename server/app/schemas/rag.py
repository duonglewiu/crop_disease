from typing import List, Optional
from pydantic import BaseModel, Field


class TreatmentRequest(BaseModel):
    crop_name: str = Field(..., example="Tomato")
    disease_name: str = Field(..., example="Late blight")
    severity_percentage: float = Field(
        ...,
        example=34.5,
        description="Mức độ tổn thương tính theo % diện tích lá từ U-Net",
    )
    user_notes: Optional[str] = Field(
        None, example="Trồng trong nhà màng, thời tiết mưa ẩm kéo dài"
    )
    temperature: Optional[float] = Field(
        None,
        ge=0.0,
        le=2.0,
        description="Ghi đè TREATMENT_TEMPERATURE trong .env cho riêng request này (để trống = dùng mặc định)",
    )


class ChemicalTreatment(BaseModel):
    active_ingredient: str = Field(..., description="Tên hoạt chất BVTV")
    product_name: str = Field(..., description="Tên thương phẩm phổ biến")
    dosage: str = Field(..., description="Liều lượng pha và cách phun")
    pre_harvest_interval_days: int = Field(
        ..., description="Thời gian cách ly trước thu hoạch (ngày PHI)"
    )


class BiologicalTreatment(BaseModel):
    method: str = Field(..., description="Tên phương pháp hoặc chủng vi sinh")
    description: str = Field(..., description="Hướng dẫn áp dụng chi tiết")


class TreatmentResponse(BaseModel):
    crop_name: str
    disease_name: str
    severity_level: str = Field(
        ..., description="Khỏe mạnh (0%), Nhẹ (<15%), Trung bình (15-40%), Nghiêm trọng (>40%)"
    )
    immediate_actions: List[str]
    chemical_treatments: List[ChemicalTreatment]
    biological_treatments: List[BiologicalTreatment]
    prevention_guidelines: List[str]
    source_documents: List[str]


class DiagnosisContext(BaseModel):
    crop_name: Optional[str] = Field(None, example="Potato")
    disease_name: Optional[str] = Field(None, example="Late blight")
    disease_vi: Optional[str] = Field(None, example="Bệnh mốc sương khoai tây")
    severity_percentage: Optional[float] = Field(None, example=28.4)
    confidence: Optional[float] = Field(None, example=0.948)


class ChatMessageItem(BaseModel):
    role: str = Field(..., description="user | assistant")
    content: str


class ChatRequest(BaseModel):
    session_id: str = Field(
        ...,
        example="leaf-session-001",
        description="Mã phiên hội thoại dùng cho SQLChatMessageHistory",
    )
    question: str = Field(
        ...,
        min_length=1,
        example="Thuốc này phun vào thời điểm nào trong ngày là hiệu quả nhất và cách ly mấy ngày?",
    )
    diagnosis_context: Optional[DiagnosisContext] = Field(
        None,
        description="Ngữ cảnh kết quả chẩn đoán từ Edge AI (SwinV2 + U-Net) gắn kèm vào hội thoại",
    )
    temperature: Optional[float] = Field(
        None,
        ge=0.0,
        le=2.0,
        description="Ghi đè CHAT_TEMPERATURE trong .env cho riêng lượt chat này (để trống = dùng mặc định)",
    )


class ChatResponse(BaseModel):
    session_id: str
    answer: str
    rewritten_query: str
    source_documents: List[str]
    model_used: str


class ChatHistoryResponse(BaseModel):
    session_id: str
    messages: List[ChatMessageItem]
