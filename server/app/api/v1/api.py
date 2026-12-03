from fastapi import APIRouter
from app.api.v1.endpoints import health, rag, diagnose, knowledge, auth, admin, history

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth.router, prefix="/auth")
api_router.include_router(admin.router, prefix="/admin")
api_router.include_router(history.router, prefix="/history")
api_router.include_router(rag.router, prefix="/rag")
api_router.include_router(diagnose.router)
api_router.include_router(knowledge.router, prefix="/knowledge")


