"""
API Xác thực Người dùng (FastAPI + JWT + SQLite Users + bcrypt):
- POST /api/v1/auth/register : Đăng ký tài khoản mới (mặc định role='user', quota 10 tệp / 50 MB)
- POST /api/v1/auth/login    : Đăng nhập bằng email hoặc username, trả về JWT Access Token
- GET  /api/v1/auth/me       : Lấy thông tin hồ sơ + thống kê Quota đang sử dụng
"""

from fastapi import APIRouter, Depends
from fastapi.concurrency import run_in_threadpool

from app.core.auth import (
    create_access_token,
    get_current_user,
    user_auth_manager,
)
from app.core.config import settings
from app.schemas.auth import (
    AuthTokenResponse,
    UserLoginRequest,
    UserProfile,
    UserRegisterRequest,
)

router = APIRouter(tags=["Authentication"])


@router.post("/register", response_model=AuthTokenResponse)
async def register_user(payload: UserRegisterRequest):
    """Đăng ký tài khoản nông dân/kỹ sư mới và tự động cấp JWT Access Token."""
    user = await run_in_threadpool(
        user_auth_manager.register_user,
        payload.email,
        payload.username,
        payload.password,
        payload.full_name,
    )
    token = create_access_token(user_id=user.id, role=user.role)
    return AuthTokenResponse(
        access_token=token,
        expires_in_minutes=settings.JWT_EXPIRE_MINUTES,
        user=user,
    )


@router.post("/login", response_model=AuthTokenResponse)
async def login_user(payload: UserLoginRequest):
    """Đăng nhập bằng email hoặc tên đăng nhập, xác thực mật khẩu bcrypt và trả về JWT."""
    user = await run_in_threadpool(
        user_auth_manager.authenticate,
        payload.identifier,
        payload.password,
    )
    token = create_access_token(user_id=user.id, role=user.role)
    return AuthTokenResponse(
        access_token=token,
        expires_in_minutes=settings.JWT_EXPIRE_MINUTES,
        user=user,
    )


@router.get("/me", response_model=UserProfile)
async def get_my_profile(current_user: UserProfile = Depends(get_current_user)):
    """Trả về thông tin tài khoản hiện tại kèm dung lượng/số tệp đã dùng."""
    return current_user
