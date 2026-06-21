"""OpenTelemetry tracing setup for the Reddit Trend & Sentiment API.

Configures a TracerProvider with an OTLP gRPC exporter and instruments the
libraries the app uses: FastAPI, psycopg 3, redis, and outbound HTTP via
``requests`` (used by PRAW). Each instrumentor call is defensive so a missing
optional dependency does not crash startup.
"""
import logging
import os

from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor

log = logging.getLogger(__name__)

_DEFAULT_ENDPOINT = "http://alloy:4317"

# Guard so repeated calls (e.g. reload) don't stack providers/processors.
_INITIALIZED = False


def setup_tracing(app=None) -> None:
    """Configure the global TracerProvider and instrument known libraries.

    Args:
        app: the FastAPI application instance to instrument (optional).
    """
    global _INITIALIZED
    if _INITIALIZED:
        return

    endpoint = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", _DEFAULT_ENDPOINT)

    resource = Resource.create({"service.name": "reddit-trend-api"})
    provider = TracerProvider(resource=resource)
    exporter = OTLPSpanExporter(endpoint=endpoint, insecure=True)
    provider.add_span_processor(BatchSpanProcessor(exporter))
    trace.set_tracer_provider(provider)

    # Instrument each library defensively: an optional lib being absent or an
    # instrumentor version mismatch must not take down the service.
    if app is not None:
        try:
            from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor

            FastAPIInstrumentor.instrument_app(app)
        except Exception:  # noqa: BLE001
            log.warning("FastAPI instrumentation unavailable", exc_info=True)

    try:
        from opentelemetry.instrumentation.psycopg import PsycopgInstrumentor

        PsycopgInstrumentor().instrument()
    except Exception:  # noqa: BLE001
        log.warning("psycopg instrumentation unavailable", exc_info=True)

    try:
        from opentelemetry.instrumentation.redis import RedisInstrumentor

        RedisInstrumentor().instrument()
    except Exception:  # noqa: BLE001
        log.warning("redis instrumentation unavailable", exc_info=True)

    try:
        from opentelemetry.instrumentation.requests import RequestsInstrumentor

        RequestsInstrumentor().instrument()
    except Exception:  # noqa: BLE001
        log.warning("requests instrumentation unavailable", exc_info=True)

    _INITIALIZED = True


def current_trace_id() -> "str | None":
    """Return the active span's trace id as 32-hex, or None if no valid span."""
    span = trace.get_current_span()
    ctx = span.get_span_context() if span is not None else None
    if ctx is None or not ctx.is_valid:
        return None
    return format(ctx.trace_id, "032x")
