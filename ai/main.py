from __future__ import annotations

import os

# Clean up empty PORT if passed by environment/Render UI to avoid Pydantic int validation errors
if os.environ.get("PORT") == "":
    os.environ.pop("PORT", None)

from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from peak_hour_prediction.app.api.forecast import router as forecast_router
from peak_hour_prediction.app.core.config import settings as forecast_settings
from peak_hour_prediction.app.ml.model_loader import (
    model_container as forecast_model_container,
)
from process_input_data.app.config import settings as routing_settings
from process_input_data.app.model import (
    model_container as routing_model_container,
)
from process_input_data.app.routing_service import RoutingService
from process_input_data.app.schemas import RoutingRequest, RoutingResponse
from wait_time_module.app.main import app as wait_time_app
from wait_time_module.app.predict_router import router as wait_prediction_router
from service_routing_optimization.router import router as routing_optimization_router


def _cors_origin(value: str) -> str:
    value = value.strip().rstrip("/")
    if value.startswith(("http://", "https://")):
        return value
    if value.startswith(("localhost", "127.0.0.1")):
        return f"http://{value}"
    return f"https://{value}"


@asynccontextmanager
async def lifespan(app: FastAPI):
    forecast_model_container.load()
    routing_model_container.load(
        routing_settings.model_file,
        routing_settings.metadata_file,
    )

    # Forecast router giữ contract cũ qua app.state.model_container.
    app.state.model_container = forecast_model_container
    app.state.routing_service = RoutingService(
        container=routing_model_container,
        departments_path=routing_settings.departments_file,
        confidence_threshold=routing_settings.confidence_threshold,
    )
    yield


app = FastAPI(
    title="Smart Hospital Unified AI API",
    version="1.0.0",
    description=(
        "Một service chung cho dự báo khung giờ cao điểm và "
        "phân loại khoa tiếp nhận từ triệu chứng."
    ),
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[_cors_origin(origin) for origin in forecast_settings.cors_origin_list],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.api_route("/health", methods=["GET", "HEAD"], tags=["System"])
@app.api_route("/health/live", methods=["GET", "HEAD"], tags=["System"])
def health() -> dict:
    return {"status": "ok", "service": "medflow-ai"}


app.include_router(forecast_router)
app.include_router(wait_prediction_router, tags=["Wait Time & Queue"])
app.include_router(wait_time_app.router, tags=["Wait Time & Queue"])
app.include_router(
    routing_optimization_router,
    prefix="/api/v1/routing",
    tags=["Service Routing Optimization"],
)


@app.api_route("/", methods=["GET", "HEAD"], tags=["System"])
def root() -> dict:
    return {
        "message": "Smart Hospital Unified AI API",
        "docs": "/docs",
        "services": [
            "peak_hour_prediction",
            "symptom_routing",
            "wait_time_and_queue",
            "service_routing_optimization",
        ],
    }


@app.post(
    "/api/v1/symptom-routing",
    response_model=RoutingResponse,
    tags=["Symptom Routing"],
)
@app.post(
    "/api/v1/ai/symptom-routing",
    response_model=RoutingResponse,
    tags=["Symptom Routing"],
    include_in_schema=False,
)
def symptom_routing(payload: RoutingRequest) -> RoutingResponse:
    try:
        service: RoutingService = app.state.routing_service
        return service.route(payload)
    except Exception as error:
        raise HTTPException(
            status_code=500,
            detail=str(error),
        ) from error


if __name__ == "__main__":
    import os
    import uvicorn

    port = int(os.environ.get("PORT", 10000))
    uvicorn.run("main:app", host="0.0.0.0", port=port)

