from fastapi import APIRouter

from app.api import admin, admin_assessment, assessment, assistant, auth, billing, execution, learning, me, projects

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(me.router)
api_router.include_router(learning.router)
api_router.include_router(assessment.router)
api_router.include_router(execution.router)
api_router.include_router(assistant.router)
api_router.include_router(admin.router)
api_router.include_router(admin_assessment.router)
api_router.include_router(projects.router)
api_router.include_router(projects.admin)
api_router.include_router(billing.router)
api_router.include_router(billing.admin)
