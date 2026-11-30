from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .routers import (
    building_router,
    energy_reading_router,
    traffic_reading_router,
    air_quality_router,
    alert_router,
    prediction_router,
    analytics_router,
    ml_router,
    auth_router,
)

app = FastAPI(
    title="Smart City Analytics API",
    version="1.0.0"
)

# The Vite dev server runs on a different origin (port 5173) from the API
# (port 8000), so the browser treats every call as cross-origin and blocks it
# unless the server opts in. Origins are listed explicitly rather than using
# "*" because allow_credentials=True is incompatible with a wildcard.
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)

app.include_router(auth_router)
app.include_router(building_router)
app.include_router(energy_reading_router)
app.include_router(traffic_reading_router)
app.include_router(air_quality_router)
app.include_router(alert_router)
app.include_router(prediction_router)
app.include_router(analytics_router)
app.include_router(ml_router)

@app.get("/")
def root():
    return {
        "message": "Smart City Analytics Backend Running 🚀"
    }