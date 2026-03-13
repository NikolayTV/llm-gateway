from unittest.mock import patch

from app.config import Deployment, GatewayConfig, ModelConfig
from app.llm import init_router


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
