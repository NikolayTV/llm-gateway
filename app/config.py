import logging
from pathlib import Path

import yaml
from pydantic import BaseModel
from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger(__name__)


class Settings(BaseSettings):
    database_url: str = "postgresql://cortex:cortex@localhost:5433/cortex"
    jwt_secret: str = "change-me"
    admin_secret: str | None = None
    host: str = "0.0.0.0"
    port: int = 8090

    model_config = SettingsConfigDict(env_file=".env")


class Deployment(BaseModel):
    provider: str
    model: str
    api_key_env: str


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
            if model not in self.model_names:
                logger.warning(f"Model '{model}' not found in config, falling back to '{self.default_model}'")
                return self.default_model
            return model
        return self.default_model


def load_config(path: Path = Path("models.yaml")) -> GatewayConfig:
    data = yaml.safe_load(path.read_text())
    return GatewayConfig.model_validate(data)


settings = Settings()
