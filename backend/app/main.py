from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import auth, companies, platform, users
from app.core.ai_cache import warm_up
from app.core.config import settings
from app.modules.attendance import routes as attendance
from app.modules.attendance.ai.face import get_engine
from app.modules.bookings import routes as bookings
from app.modules.concierge import routes as concierge
from app.modules.concierge.service import get_intents as concierge_intents
from app.modules.finance import routes as finance
from app.modules.inventory import routes as inventory
from app.modules.fleet import geocode as fleet_geocode
from app.modules.fleet import tiles as fleet_tiles
from app.modules.fleet import routes as fleet  # M6: its ETA model loads on first use (trains in under a second)


@asynccontextmanager
async def lifespan(_: FastAPI):
    # Load (or train on first run) the AI models in the background, so the first
    # request that needs one does not have to wait.
    warm_up([bookings.get_reader, inventory.get_predictor, get_engine, concierge_intents,
             finance.get_detector, finance.get_receipt_reader])
    yield


app = FastAPI(
    title="PULSE API",
    description="Predictive Unified Logistics for Smart Events: multi-company backend.",
    version="0.2.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

api = APIRouter(prefix="/api/v1")


@api.get("/health", tags=["health"])
def health() -> dict[str, str]:
    return {"status": "ok"}


api.include_router(auth.router)
api.include_router(companies.router)
api.include_router(users.router)
api.include_router(platform.router)  # PULSE team: approves companies
# Module routers
api.include_router(bookings.router)  # M1, Abdullah
api.include_router(inventory.router)  # M2, Amna
api.include_router(attendance.router)  # M3, Atiqa
api.include_router(fleet.router)  # M6, Atiqa
api.include_router(fleet_geocode.router)  # M6 place search for the route planner
api.include_router(fleet_tiles.router)  # M6 map tiles (fetched and cached by the backend)
api.include_router(concierge.router)  # M4, Abdullah
api.include_router(concierge.webhook_router)  # M4 WhatsApp webhook (public, signed)
api.include_router(finance.router)  # M5, Amna

app.include_router(api)
