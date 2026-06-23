from unittest.mock import patch

from app.config import Deployment, GatewayConfig, ModelConfig
from app.llm import init_router, prepare_completion


def test_init_router_passes_deployment_extra_body():
    config = GatewayConfig(
        default_model="openrouter/qwen/qwen3-embedding-4b",
        models=[
            ModelConfig(
                name="openrouter/qwen/qwen3-embedding-4b",
                deployments=[
                    Deployment(
                        provider="openrouter",
                        model="openrouter/qwen/qwen3-embedding-4b",
                        api_key_env="OPENROUTER_API_KEY",
                        extra_body={"provider": {"order": ["nebius"]}},
                    )
                ],
            )
        ],
    )

    with patch("litellm.router.Router") as router_cls:
        init_router(config)

    kwargs = router_cls.call_args.kwargs
    assert kwargs["model_list"][0]["litellm_params"]["extra_body"] == {"provider": {"order": ["nebius"]}}


def test_init_router_passes_api_base():
    config = GatewayConfig(
        default_model="minimax/MiniMax-M3",
        models=[
            ModelConfig(
                name="minimax/MiniMax-M3",
                deployments=[
                    Deployment(
                        provider="minimax",
                        model="minimax/MiniMax-M3",
                        api_key_env="MINMAX_API_KEY",
                        api_base="https://api.minimax.io/v1",
                    )
                ],
            )
        ],
    )

    with patch("litellm.router.Router") as router_cls:
        init_router(config)

    kwargs = router_cls.call_args.kwargs
    assert kwargs["model_list"][0]["litellm_params"]["api_base"] == "https://api.minimax.io/v1"


def test_init_router_skips_non_litellm_deployments():
    config = GatewayConfig(
        default_model="minimax/MiniMax-M3",
        models=[
            ModelConfig(
                name="minimax/MiniMax-M3",
                deployments=[
                    Deployment(
                        provider="minimax",
                        model="minimax/MiniMax-M3",
                        api_key_env="MINMAX_API_KEY",
                        api_base="https://api.minimax.io/v1",
                    )
                ],
            ),
            ModelConfig(
                name="minimax/image-01",
                deployments=[
                    Deployment(provider="minimax", model="image-01", api_key_env="MINMAX_API_KEY")
                ],
            ),
            ModelConfig(
                name="minimax/speech-2.8-turbo",
                deployments=[
                    Deployment(provider="minimax", model="speech-2.8-turbo", api_key_env="MINMAX_API_KEY")
                ],
            ),
        ],
    )

    with patch("litellm.router.Router") as router_cls:
        init_router(config)

    model_names = [entry["model_name"] for entry in router_cls.call_args.kwargs["model_list"]]
    assert model_names == ["minimax/MiniMax-M3"]


def test_init_router_loads_production_models_yaml():
    from pathlib import Path
    from app.config import load_config

    config = load_config(Path(__file__).resolve().parents[1] / "models.yaml")
    with patch.dict("os.environ", {
        "MINMAX_API_KEY": "x",
        "DEEPSEEK_API_KEY": "x",
        "OPENROUTER_API_KEY": "x",
        "OPENAI_API_KEY": "x",
    }):
        router = init_router(config)
    assert router


def test_prepare_completion_maps_json_schema_to_json_object_for_deepseek():
    messages = [{"role": "user", "content": "Hello"}]
    kwargs = {
        "response_format": {
            "type": "json_schema",
            "json_schema": {
                "name": "ReasonedResponse",
                "schema": {"type": "object", "properties": {"message": {"type": "string"}}},
            },
        }
    }

    adapted_messages, adapted_kwargs = prepare_completion("deepseek/deepseek-v4-flash", messages, kwargs)

    assert adapted_kwargs["response_format"] == {"type": "json_object"}
    assert adapted_messages[0]["role"] == "system"
    assert "json schema" in adapted_messages[0]["content"].lower()
    assert '"message"' in adapted_messages[0]["content"]
    assert adapted_messages[1] == messages[0]


def test_prepare_completion_keeps_json_schema_for_non_deepseek():
    messages = [{"role": "system", "content": "You are helpful"}, {"role": "user", "content": "Hi"}]
    kwargs = {
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": "Out", "schema": {"type": "object"}},
        }
    }

    adapted_messages, adapted_kwargs = prepare_completion(
        "openrouter/google/gemini-3-flash-preview", messages, kwargs
    )

    assert adapted_kwargs == kwargs
    assert adapted_messages == messages


def test_prepare_completion_appends_schema_to_existing_system_prompt():
    messages = [{"role": "system", "content": "Base prompt"}, {"role": "user", "content": "Hi"}]
    kwargs = {
        "response_format": {
            "type": "json_schema",
            "json_schema": {"schema": {"type": "object", "properties": {"answer": {"type": "string"}}}},
        }
    }

    adapted_messages, adapted_kwargs = prepare_completion("deepseek/deepseek-v4-flash-thinking", messages, kwargs)

    assert adapted_kwargs["response_format"] == {"type": "json_object"}
    assert adapted_messages[0]["content"].startswith("Base prompt")
    assert "json schema" in adapted_messages[0]["content"].lower()
    assert adapted_messages[1:] == messages[1:]
