from fastapi import APIRouter

from app.api.routes import health, observability
from app.modules.analytics.routes import router as analytics_router
from app.modules.auth.routes import router as auth_router
from app.modules.auth.routes import users_router
from app.modules.chat.routes import router as chat_router
from app.modules.ev_charging.routes import router as ev_charging_router
from app.modules.ingestion.routes import router as ingestion_router
from app.modules.parts.routes import router as parts_router
from app.modules.recommendations.routes import router as recommendations_router
from app.modules.settings.routes import router as settings_router
from app.modules.vehicles.routes import router as vehicles_router

api_router = APIRouter()
api_router.include_router(health.router, prefix="/utils")
api_router.include_router(observability.router, prefix="/utils")
api_router.include_router(ingestion_router)
api_router.include_router(analytics_router)
api_router.include_router(parts_router)
api_router.include_router(recommendations_router)
api_router.include_router(settings_router)
api_router.include_router(vehicles_router)
api_router.include_router(chat_router)
api_router.include_router(ev_charging_router)
api_router.include_router(auth_router)
# users_router is returned by fastapi-users without prefix/tags; apply
# them here so the existing custom_generate_unique_id (reads
# ``route.tags[0]``) sees a populated tag list for every /users/* route.
api_router.include_router(users_router, prefix="/users", tags=["users"])
