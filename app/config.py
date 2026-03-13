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

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


class Deployment(BaseModel):
    provider: str
    model: str
    api_key_env: str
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
    fallbacks: dict[str, list[str]] = {}
    retry: RetryConfig = RetryConfig()

    @property
    def model_names(self) -> set[str]:
        return {m.name for m in self.models}

    def resolve_model(self, model: str | None = None) -> str:
        if model:
            if model in self.model_names:
                return model
            logger.warning("Model not found, using default", requested=model, fallback=self.default_model)
            return self.default_model
        return self.default_model


def load_config(path: Path = Path("models.yaml")) -> GatewayConfig:
    data = yaml.safe_load(path.read_text())
    return GatewayConfig.model_validate(data)


settings = Settings()
