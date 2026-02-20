from pathlib import Path

import yaml
from pydantic import BaseModel
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str = "postgresql://llmgw:llmgw@localhost:5434/llmgw"
    jwt_secret: str = "change-me"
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
    tasks: dict[str, str] = {}
    fallbacks: dict[str, list[str]] = {}
    retry: RetryConfig = RetryConfig()

    def resolve_model(self, task_type: str | None = None, model: str | None = None) -> str:
        if model:
            return model
        if task_type and task_type in self.tasks:
            return self.tasks[task_type]
        return self.default_model


def load_config(path: Path = Path("models.yaml")) -> GatewayConfig:
    data = yaml.safe_load(path.read_text())
    return GatewayConfig.model_validate(data)


settings = Settings()
