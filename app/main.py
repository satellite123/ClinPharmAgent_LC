"""FastAPI: POST /check, GET /health, GET /version."""
import logging

from fastapi import FastAPI
from fastapi.responses import JSONResponse

from . import service
from .config import get_settings
from .schemas import CheckRequest, CheckResponse, ErrorResponse

logging.basicConfig(level=logging.INFO)
app = FastAPI(title="ClinPharmAgent", version="1.0")

# контролируемые коды ответа вместо traceback
STATUS_TO_HTTP = {
    "ok": 200,
    "invalid_input": 422,
    "input_too_long": 413,
    "not_recognized": 422,
    "patient_not_found": 404,
    "provider_error": 503,
    "internal_error": 500,
}


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/version")
def version():
    c = get_settings()
    return {"model_version": c.model_version, "prompt_version": c.prompt_version,
            "backend": c.backend, "llm_model": c.model}


@app.post("/check", response_model=CheckResponse,
          responses={404: {"model": ErrorResponse}, 413: {"model": ErrorResponse},
                     422: {"model": ErrorResponse}, 503: {"model": ErrorResponse}})
def check(req: CheckRequest):
    out = service.check(req.patient_id, req.text)
    code = STATUS_TO_HTTP.get(out["status"], 500)
    if code == 200:
        return out
    return JSONResponse(status_code=code, content={
        "request_id": out["request_id"], "status": out["status"], "detail": out["feedback"]})
