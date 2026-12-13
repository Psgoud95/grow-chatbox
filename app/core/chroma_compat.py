"""Import shim for environments where the grpc DLL is blocked by an OS policy.

Chroma imports the OTLP/gRPC telemetry exporter even when telemetry is disabled
(the default). If `grpc` cannot load, we provide an inert stub for that one
module so the vector store still works. Telemetry stays off.
"""

from __future__ import annotations

import sys
import types


def ensure_chroma_importable() -> None:
    try:
        import grpc  # noqa: F401

        return
    except Exception:
        pass

    module_name = "opentelemetry.exporter.otlp.proto.grpc.trace_exporter"
    if module_name in sys.modules:
        return

    try:
        import opentelemetry.exporter.otlp.proto.grpc  # noqa: F401
    except Exception:
        return

    stub = types.ModuleType(module_name)

    class OTLPSpanExporter:  # pragma: no cover - never used with telemetry off
        def __init__(self, *args, **kwargs):
            raise RuntimeError("OTLP/gRPC telemetry is unavailable in this environment")

    stub.OTLPSpanExporter = OTLPSpanExporter  # type: ignore[attr-defined]
    sys.modules[module_name] = stub

    parent_name = "opentelemetry.exporter.otlp.proto.grpc"
    parent = sys.modules.get(parent_name)
    if parent is not None:
        setattr(parent, "trace_exporter", stub)
