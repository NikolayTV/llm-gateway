import logging
import os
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
    port: int = 8099

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


class RetryConfig(BaseModel):
    max_retries: int = 3
    retry_after: int = 1


class GatewayConfig(BaseModel):
    default_model: str = "deepseek/deepseek-chat"
    fallbacks: dict[str, list[str]] = {}
    retry: RetryConfig = RetryConfig()

    def get_fallbacks(self, model: str) -> list[str]:
        return [model] + self.fallbacks.get(model, [])

    @staticmethod
    def api_key_env(model: str) -> str:
        provider = model.split("/", 1)[0]
        return f"{provider.upper()}_API_KEY"

    @staticmethod
    def get_api_key(model: str) -> str:
        return os.environ.get(GatewayConfig.api_key_env(model), "")


def load_config(path: Path = Path("models.yaml")) -> GatewayConfig:
    data = yaml.safe_load(path.read_text())
    return GatewayConfig.model_validate(data)


settings = Settings()
