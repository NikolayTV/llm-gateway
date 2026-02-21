import yaml

from app.config import GatewayConfig, load_config


def test_load_config(tmp_path):
    cfg_file = tmp_path / "models.yaml"
    cfg_file.write_text(yaml.dump({
        "default_model": "deepseek/deepseek-chat",
        "fallbacks": {"deepseek/deepseek-chat": ["openrouter/deepseek/deepseek-chat"]},
        "retry": {"max_retries": 3, "retry_after": 1},
    }))
    cfg = load_config(cfg_file)
    assert cfg.default_model == "deepseek/deepseek-chat"
    assert cfg.fallbacks["deepseek/deepseek-chat"] == ["openrouter/deepseek/deepseek-chat"]
    assert cfg.retry.max_retries == 3


def test_get_fallbacks():
    cfg = GatewayConfig(
        default_model="deepseek/deepseek-chat",
        fallbacks={"deepseek/deepseek-chat": ["openrouter/deepseek/deepseek-chat"]},
    )
    assert cfg.get_fallbacks("deepseek/deepseek-chat") == [
        "deepseek/deepseek-chat",
        "openrouter/deepseek/deepseek-chat",
    ]
    assert cfg.get_fallbacks("openrouter/some/model") == ["openrouter/some/model"]


def test_api_key_env():
    assert GatewayConfig.api_key_env("deepseek/deepseek-chat") == "DEEPSEEK_API_KEY"
    assert GatewayConfig.api_key_env("openrouter/google/gemini-3-flash") == "OPENROUTER_API_KEY"
    assert GatewayConfig.api_key_env("groq/llama-3") == "GROQ_API_KEY"
