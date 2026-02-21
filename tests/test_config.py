import yaml
from pathlib import Path


def test_load_config_parses_models(tmp_path):
    cfg_file = tmp_path / "models.yaml"
    cfg_file.write_text(yaml.dump({
        "default_model": "deepseek-chat",
        "models": [{"name": "deepseek-chat", "deployments": [
            {"provider": "deepseek", "model": "deepseek/deepseek-chat", "api_key_env": "DEEPSEEK_API_KEY"}
        ]}],
        "fallbacks": {},
        "retry": {"max_retries": 3, "retry_after": 1},
    }))
    from app.config import load_config
    cfg = load_config(cfg_file)
    assert cfg.default_model == "deepseek-chat"
    assert len(cfg.models) == 1
    assert cfg.retry.max_retries == 3


def test_resolve_model_known(tmp_path):
    cfg_file = tmp_path / "models.yaml"
    cfg_file.write_text(yaml.dump({
        "default_model": "deepseek-chat",
        "models": [
            {"name": "deepseek-chat", "deployments": [
                {"provider": "deepseek", "model": "deepseek/deepseek-chat", "api_key_env": "DEEPSEEK_API_KEY"}
            ]},
            {"name": "gemini-flash", "deployments": [
                {"provider": "openrouter", "model": "openrouter/google/gemini-3-flash-preview", "api_key_env": "OPENROUTER_API_KEY"}
            ]},
        ],
    }))
    from app.config import load_config
    cfg = load_config(cfg_file)
    assert cfg.resolve_model(model="gemini-flash") == "gemini-flash"
    assert cfg.resolve_model() == "deepseek-chat"


def test_resolve_model_unknown_falls_back(tmp_path):
    cfg_file = tmp_path / "models.yaml"
    cfg_file.write_text(yaml.dump({
        "default_model": "deepseek-chat",
        "models": [{"name": "deepseek-chat", "deployments": [
            {"provider": "deepseek", "model": "deepseek/deepseek-chat", "api_key_env": "DEEPSEEK_API_KEY"}
        ]}],
    }))
    from app.config import load_config
    cfg = load_config(cfg_file)
    assert cfg.resolve_model(model="nonexistent") == "deepseek-chat"
