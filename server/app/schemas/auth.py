from typing import List, Literal, Optional
from pydantic import BaseModel, Field


UserRole = Literal["user", "admin"]


class UserRegisterRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=120)
    username: str = Field(..., min_length=3, max_length=40)
    password: str = Field(..., min_length=6, max_length=128)
    full_name: str = Field("", max_length=120)


class UserLoginRequest(BaseModel):
    identifier: str = Field(..., min_length=3, max_length=120, description="Email hoặc tên đăng nhập (username)")
    password: str = Field(..., min_length=1, max_length=128)


class UserProfile(BaseModel):
    id: str
    email: str
    username: str
    full_name: str
    role: UserRole = "user"
    max_storage_mb: int = 50
    max_files: int = 10
    is_active: bool = True
    created_at: str
    used_files: int = 0
    used_storage_mb: float = 0.0
    used_chunks: int = 0


class AuthTokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in_minutes: int
    user: UserProfile


class AdminUserUpdateRequest(BaseModel):
    is_active: Optional[bool] = None
    role: Optional[UserRole] = None
    max_storage_mb: Optional[int] = Field(default=None, ge=1, le=2048)
    max_files: Optional[int] = Field(default=None, ge=1, le=500)


class AdminUserListResponse(BaseModel):
    total_users: int
    active_users: int
    core_chunks: int
    users: List[UserProfile] = Field(default_factory=list)
