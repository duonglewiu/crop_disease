from typing import List, Optional
from pydantic import BaseModel, Field


class UserDocumentItem(BaseModel):
    doc_id: str
    workspace_id: str = "default"
    original_filename: str
    file_type: str
    file_size_bytes: int
    crop_scope: str
    chunk_count: int
    is_enabled: bool = True
    sha256_hash: str
    uploaded_at: str


class UserDocumentListResponse(BaseModel):
    workspace_id: str = "default"
    total_documents: int
    enabled_documents: int
    total_user_chunks: int
    core_chunks: int
    user_collection: str
    documents: List[UserDocumentItem] = Field(default_factory=list)


class WorkspaceSummaryItem(BaseModel):
    workspace_id: str
    document_count: int
    total_chunks: int


class WorkspaceListResponse(BaseModel):
    workspaces: List[WorkspaceSummaryItem] = Field(default_factory=list)


class UserDocumentUploadResponse(BaseModel):
    status: str = "success"
    message: str
    document: UserDocumentItem


class UserDocumentToggleRequest(BaseModel):
    is_enabled: bool


class UserDocumentDeleteResponse(BaseModel):
    status: str = "deleted"
    doc_id: str
    original_filename: Optional[str] = None
    deleted_chunks: int = 0
