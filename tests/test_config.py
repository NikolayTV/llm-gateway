import yaml


def test_load_production_models_yaml():
    from pathlib import Path
    from app.config import load_config

    cfg = load_config(Path(__file__).resolve().parents[1] / "models.yaml")
    assert cfg.default_model == "deepseek/deepseek-v4-flash"
    assert "deepseek/deepseek-v4-flash" in cfg.model_names
    assert "deepseek/deepseek-v4-pro" in cfg.model_names
    assert "deepseek/deepseek-chat" in cfg.model_names
    assert "openai/gpt-5-mini" in cfg.model_names
    assert "openai/gpt-5.4-mini" in cfg.model_names
    assert "openai/gpt-4.1-mini" in cfg.model_names
    assert "openai/o4-mini" in cfg.model_names

    thinking = next(m for m in cfg.models if m.name == "deepseek/deepseek-v4-flash-thinking")
    assert thinking.deployments[0].extra_body == {"thinking": {"type": "enabled"}}

    m3 = next(m for m in cfg.models if m.name == "minimax/MiniMax-M3")
    assert m3.deployments[0].api_base == "https://api.minimax.io/v1"
    assert m3.deployments[0].extra_body == {"thinking": {"type": "adaptive"}}
    assert cfg.tasks["multimodal"] == "minimax/MiniMax-M3"
    assert cfg.tasks["image_generation"] == "minimax/image-01"
    assert cfg.tasks["tts"] == "minimax/speech-2.8-turbo"

    flash = next(m for m in cfg.models if m.name == "deepseek/deepseek-v4-flash")
    assert flash.deployments[0].extra_body == {"thinking": {"type": "disabled"}}

    assert cfg.fallbacks["deepseek/deepseek-v4-flash"] == ["openai/gpt-5.4-mini"]
    assert cfg.fallbacks["minimax/MiniMax-M3"] == ["openai/gpt-5.4-mini"]


def test_load_config_parses_models(tmp_path):
    cfg_file = tmp_path / "models.yaml"
    cfg_file.write_text(yaml.dump({
        "default_model": "deepseek/deepseek-chat",
        "models": [{"name": "deepseek/deepseek-chat", "deployments": [
            {"provider": "deepseek", "model": "deepseek/deepseek-chat", "api_key_env": "DEEPSEEK_API_KEY"}
        ]}],
        "fallbacks": {},
        "retry": {"max_retries": 3, "retry_after": 1},
    }))
    from app.config import load_config
    cfg = load_config(cfg_file)
    assert cfg.default_model == "deepseek/deepseek-chat"
    assert len(cfg.models) == 1
    assert cfg.retry.max_retries == 3


def test_resolve_model_known(tmp_path):
    cfg_file = tmp_path / "models.yaml"
    cfg_file.write_text(yaml.dump({
        "default_model": "deepseek/deepseek-chat",
        "models": [
            {"name": "deepseek/deepseek-chat", "deployments": [
                {"provider": "deepseek", "model": "deepseek/deepseek-chat", "api_key_env": "DEEPSEEK_API_KEY"}
            ]},
            {"name": "openrouter/google/gemini-3-flash-preview", "deployments": [
                {"provider": "openrouter", "model": "openrouter/google/gemini-3-flash-preview", "api_key_env": "OPENROUTER_API_KEY"}
            ]},
        ],
    }))
    from app.config import load_config
    cfg = load_config(cfg_file)
    assert cfg.resolve_model(model="openrouter/google/gemini-3-flash-preview") == "openrouter/google/gemini-3-flash-preview"
    assert cfg.resolve_model() == "deepseek/deepseek-chat"


def test_resolve_model_unknown_falls_back(tmp_path):
    cfg_file = tmp_path / "models.yaml"
    cfg_file.write_text(yaml.dump({
        "default_model": "deepseek/deepseek-chat",
        "models": [{"name": "deepseek/deepseek-chat", "deployments": [
            {"provider": "deepseek", "model": "deepseek/deepseek-chat", "api_key_env": "DEEPSEEK_API_KEY"}
        ]}],
    }))
    from app.config import load_config
    cfg = load_config(cfg_file)
    assert cfg.resolve_model(model="nonexistent") == "deepseek/deepseek-chat"


def test_resolve_model_task_type(tmp_path):
    cfg_file = tmp_path / "models.yaml"
    cfg_file.write_text(yaml.dump({
        "default_model": "deepseek/deepseek-chat",
        "tasks": {"multimodal_describe": "openrouter/google/gemini-3-flash-preview"},
        "models": [
            {"name": "deepseek/deepseek-chat", "deployments": [
                {"provider": "deepseek", "model": "deepseek/deepseek-chat", "api_key_env": "DEEPSEEK_API_KEY"}
            ]},
            {"name": "openrouter/google/gemini-3-flash-preview", "deployments": [
                {"provider": "openrouter", "model": "openrouter/google/gemini-3-flash-preview", "api_key_env": "OPENROUTER_API_KEY"}
            ]},
        ],
    }))
    from app.config import load_config
    cfg = load_config(cfg_file)
    assert cfg.resolve_model(task_type="multimodal_describe") == "openrouter/google/gemini-3-flash-preview"
    assert cfg.resolve_model(task_type="unknown") == "deepseek/deepseek-chat"


def test_resolve_model_vision_content(tmp_path):
    cfg_file = tmp_path / "models.yaml"
    cfg_file.write_text(yaml.dump({
        "default_model": "deepseek/deepseek-chat",
        "tasks": {"multimodal": "openrouter/google/gemini-3-flash-preview"},
        "models": [
            {"name": "deepseek/deepseek-chat", "deployments": [
                {"provider": "deepseek", "model": "deepseek/deepseek-chat", "api_key_env": "DEEPSEEK_API_KEY"}
            ]},
            {"name": "openrouter/google/gemini-3-flash-preview", "deployments": [
                {"provider": "openrouter", "model": "openrouter/google/gemini-3-flash-preview", "api_key_env": "OPENROUTER_API_KEY"}
            ]},
        ],
    }))
    from app.config import load_config
    cfg = load_config(cfg_file)
    messages = [{
        "role": "user",
        "content": [
            {"type": "text", "text": "what is this?"},
            {"type": "image_url", "image_url": {"url": "data:image/png;base64,abc"}},
        ],
    }]
    assert cfg.resolve_model(model="deepseek/deepseek-chat", messages=messages) == "openrouter/google/gemini-3-flash-preview"


def test_messages_have_multimodal_content():
    from app.config import messages_have_multimodal_content, messages_have_vision_content
    assert messages_have_multimodal_content([{"role": "user", "content": "hello"}]) is False
    assert messages_have_multimodal_content([{
        "role": "user",
        "content": [{"type": "image_url", "image_url": {"url": "data:image/png;base64,x"}}],
    }]) is True
    assert messages_have_multimodal_content([{
        "role": "user",
        "content": [{"type": "video_url", "video_url": {"url": "https://example.com/a.mp4"}}],
    }]) is True
    assert messages_have_vision_content([{
        "role": "user",
        "content": [{"type": "image_url", "image_url": {"url": "data:image/png;base64,x"}}],
    }]) is True


def test_messages_have_vision_content():
    from app.config import messages_have_vision_content
    assert messages_have_vision_content([{"role": "user", "content": "hello"}]) is False
    assert messages_have_vision_content([{
        "role": "user",
        "content": [{"type": "image_url", "image_url": {"url": "data:image/png;base64,x"}}],
    }]) is True


def test_load_config_parses_deployment_extra_body(tmp_path):
    cfg_file = tmp_path / "models.yaml"
    cfg_file.write_text(yaml.dump({
        "default_model": "openrouter/qwen/qwen3-embedding-4b",
        "models": [{"name": "openrouter/qwen/qwen3-embedding-4b", "deployments": [
            {
                "provider": "openrouter",
                "model": "openrouter/qwen/qwen3-embedding-4b",
                "api_key_env": "OPENROUTER_API_KEY",
                "extra_body": {"provider": {"order": ["nebius"]}},
            }
        ]}],
    }))
    from app.config import load_config
    cfg = load_config(cfg_file)
    assert cfg.models[0].deployments[0].extra_body == {"provider": {"order": ["nebius"]}}
