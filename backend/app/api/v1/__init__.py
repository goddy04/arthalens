"""Version 1 of the ArthaLens API (all routes live under /api/v1)."""

from fastapi import APIRouter

from app.api.v1 import health
from app.modules.ai_manager.router import router as ai_router
from app.modules.auth.router import router as auth_router
from app.modules.goals.router import router as goals_router
from app.modules.mf_intelligence.router import router as mf_router
from app.modules.monitoring.router import router as monitoring_router
from app.modules.planner.router import router as planner_router
from app.modules.portfolio.router import router as portfolio_router
from app.modules.profile.router import router as profile_router
from app.modules.stock_intelligence.router import router as stock_router

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(health.router)
api_router.include_router(auth_router)
api_router.include_router(profile_router)
api_router.include_router(goals_router)
api_router.include_router(mf_router)
api_router.include_router(planner_router)
api_router.include_router(portfolio_router)
api_router.include_router(stock_router)
api_router.include_router(monitoring_router)
api_router.include_router(ai_router)
