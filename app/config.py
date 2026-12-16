import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()
ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Settings:
    backend: str
    model: str
    base_url: str
    timeout: float
    model_version: str
    prompt_version: str
    api_key: str
    record: bool
    fixtures_path: Path


def get_settings() -> Settings:
    # функция, а не константа: тесты могут менять переменные окружения
    return Settings(
        backend=os.getenv("LLM_BACKEND", "fake"),
        model=os.getenv("LLM_MODEL", "ai-sage/GigaChat3-10B-A1.8B"),
        base_url=os.getenv("LLM_BASE_URL", "https://foundation-models.api.cloud.ru/v1"),
        timeout=float(os.getenv("LLM_TIMEOUT", "20")),
        model_version=os.getenv("MODEL_VERSION", "candidate-v1"),
        prompt_version=os.getenv("PROMPT_VERSION", "extract-v2"),
        api_key=os.getenv("GIGACHAT_CREDENTIALS", ""),
        record=os.getenv("LLM_RECORD", "0") == "1",
        fixtures_path=ROOT / "eval" / "fixtures" / "llm_responses.json",
    )
