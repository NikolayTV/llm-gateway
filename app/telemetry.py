import logging

import httpx

from app import config
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource, SERVICE_NAME
from opentelemetry.propagate import set_global_textmap, inject
from opentelemetry.propagators.composite import CompositePropagator
from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator
from opentelemetry.baggage.propagation import W3CBaggagePropagator

logger = logging.getLogger(__name__)


def init_tracing() -> None:
    endpoint = config.settings.otel_exporter_otlp_endpoint.strip()
    if not endpoint:
        return
    service_name = config.settings.otel_service_name

    resource = Resource.create({SERVICE_NAME: service_name})
    provider = TracerProvider(resource=resource)

    exporter = OTLPSpanExporter(endpoint=endpoint, insecure=True)
    provider.add_span_processor(BatchSpanProcessor(exporter))

    trace.set_tracer_provider(provider)
    set_global_textmap(CompositePropagator([
        TraceContextTextMapPropagator(),
        W3CBaggagePropagator(),
    ]))

    try:
        from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
        HTTPXClientInstrumentor().instrument()
    except ImportError:
        logger.warning("opentelemetry-instrumentation-httpx not installed, skipping httpx instrumentation")

    logger.info("OpenTelemetry tracing initialized (endpoint=%s)", endpoint)


async def _inject_trace_context(request: httpx.Request) -> None:
    inject(request.headers)


def traced_async_client(**kwargs) -> httpx.AsyncClient:
    event_hooks = kwargs.pop("event_hooks", {})
    request_hooks = list(event_hooks.get("request", []))
    request_hooks.insert(0, _inject_trace_context)
    event_hooks["request"] = request_hooks
    kwargs["event_hooks"] = event_hooks
    return httpx.AsyncClient(**kwargs)
