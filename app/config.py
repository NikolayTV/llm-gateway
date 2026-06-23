from pathlib import Path

import structlog
import yaml
from pydantic import BaseModel
from pydantic_settings import BaseSettings, SettingsConfigDict

logger = structlog.get_logger()


class Settings(BaseSettings):
    database_url: str = "postgresql://llmgw:llmgw@localhost:5434/llmgw"
    api_token: str = "change-me"
    admin_secret: str | None = None
    groq_api_key: str = ""
    host: str = "0.0.0.0"
    port: int = 8090
    log_level: str = "INFO"
    log_format: str = "console"
    otel_exporter_otlp_endpoint: str = ""
    otel_service_name: str = "llm-gateway"

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


class Deployment(BaseModel):
    provider: str
    model: str
    api_key_env: str
    api_base: str | None = None
    extra_body: dict = {}


class ModelConfig(BaseModel):
    name: str
    deployments: list[Deployment]


class RetryConfig(BaseModel):
    max_retries: int = 3
    retry_after: int = 1


class GatewayConfig(BaseModel):
    default_model: str
    models: list[ModelConfig]
    tasks: dict[str, str] = {}
    fallbacks: dict[str, list[str]] = {}
    retry: RetryConfig = RetryConfig()

    @property
    def model_names(self) -> set[str]:
        return {m.name for m in self.models}

    def get_deployment(self, model: str) -> Deployment | None:
        for entry in self.models:
            if entry.name == model and entry.deployments:
                return entry.deployments[0]
        return None

    def resolve_model(
        self,
        model: str | None = None,
        task_type: str | None = None,
        messages: list[dict] | None = None,
    ) -> str:
        if messages and messages_have_multimodal_content(messages):
            vision_model = self.tasks.get("multimodal") or self.tasks.get("vision")
            if vision_model and vision_model in self.model_names:
                return vision_model

        if model:
            if model in self.model_names:
                return model
            logger.warning("Model not found, falling back to routing rules", requested=model)

        if task_type and task_type in self.tasks:
            task_model = self.tasks[task_type]
            if task_model in self.model_names:
                return task_model
            logger.warning("Task model not found", task_type=task_type, requested=task_model)

        return self.default_model


MULTIMODAL_CONTENT_TYPES = ("image_url", "image", "video_url", "video")


def messages_have_multimodal_content(messages: list[dict]) -> bool:
    for msg in messages:
        content = msg.get("content")
        if not isinstance(content, list):
            continue
        for part in content:
            if isinstance(part, dict) and part.get("type") in MULTIMODAL_CONTENT_TYPES:
                return True
    return False


def messages_have_vision_content(messages: list[dict]) -> bool:
    return messages_have_multimodal_content(messages)


def load_config(path: Path = Path("models.yaml")) -> GatewayConfig:
    data = yaml.safe_load(path.read_text())
    return GatewayConfig.model_validate(data)


settings = Settings()
