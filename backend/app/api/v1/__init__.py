"""Version one HTTP routes."""

from fastapi import APIRouter

from app.actions.api import router as actions_router
from app.agents.api import router as investigations_router
from app.api.v1.auth import router as auth_router
from app.api.v1.simulations import router as simulations_router
from app.api.v1.users import router as users_router
from app.conversations.api import router as conversations_router
from app.dashboard.api import router as dashboard_router
from app.memory.api import router as incident_memory_router

router = APIRouter(prefix="/api/v1")
router.include_router(auth_router)
router.include_router(users_router)
router.include_router(investigations_router)
router.include_router(actions_router)
router.include_router(simulations_router)
router.include_router(conversations_router)
router.include_router(dashboard_router)
router.include_router(incident_memory_router)
