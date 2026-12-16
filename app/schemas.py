from typing import Optional

from pydantic import BaseModel, Field, field_validator


class CheckRequest(BaseModel):
    patient_id: str = Field(min_length=1, max_length=64,
                            description="Идентификатор пациента, например p_ulcer_001")
    text: str = Field(max_length=5000, description="Назначение студента свободным текстом")

    @field_validator("text")
    @classmethod
    def strip_text(cls, v: str) -> str:
        return v.strip()  # пустой остаток обработает сервис (invalid_input)


class CheckResponse(BaseModel):
    request_id: str
    status: str
    verdict: Optional[str] = None
    rules: list[str] = []
    warning_rules: list[str] = []
    explanation: list[str] = []
    prescription: str = ""
    feedback: str = ""
    feedback_source: Optional[str] = None
    model_version: str
    prompt_version: str
    extractor: str
    latency_ms: float


class ErrorResponse(BaseModel):
    request_id: str
    status: str
    detail: str
