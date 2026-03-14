"""
Tracing utilities for debugging and monitoring.
"""

import asyncio
import functools
import logging
import time
from typing import Any, Callable, Optional

from src.monitoring.logging import get_trace_id, set_trace_id
from src.monitoring.metrics import get_metrics_collector

logger = logging.getLogger(__name__)


class Span:
    """
    A span represents a unit of work being traced.
    """

    def __init__(
        self,
        name: str,
        trace_id: Optional[str] = None,
        parent_span: Optional["Span"] = None,
    ):
        self.name = name
        self.trace_id = trace_id or get_trace_id()
        self.parent_span = parent_span
        self.start_time = time.time()
        self.end_time: Optional[float] = None
        self.attributes: dict[str, Any] = {}
        self.events: list[dict] = []
        self.status = "ok"
        self.error: Optional[str] = None

    def set_attribute(self, key: str, value: Any):
        """Set a span attribute."""
        self.attributes[key] = value

    def add_event(self, name: str, **attributes):
        """Add an event to the span."""
        self.events.append({
            "name": name,
            "timestamp": time.time(),
            "attributes": attributes,
        })

    def set_error(self, error: str):
        """Mark the span as errored."""
        self.status = "error"
        self.error = error

    def finish(self):
        """Finish the span."""
        self.end_time = time.time()

    @property
    def duration_ms(self) -> float:
        """Get span duration in milliseconds."""
        end = self.end_time or time.time()
        return (end - self.start_time) * 1000

    def to_dict(self) -> dict:
        """Convert span to dictionary."""
        return {
            "name": self.name,
            "trace_id": self.trace_id,
            "start_time": self.start_time,
            "end_time": self.end_time,
            "duration_ms": self.duration_ms,
            "attributes": self.attributes,
            "events": self.events,
            "status": self.status,
            "error": self.error,
        }


class Tracer:
    """
    Simple tracer for tracking spans.
    """

    def __init__(self):
        self._spans: list[Span] = []
        self._current_span: Optional[Span] = None

    def start_span(self, name: str, trace_id: Optional[str] = None) -> Span:
        """Start a new span."""
        span = Span(name, trace_id, self._current_span)
        self._spans.append(span)
        self._current_span = span
        return span

    def end_span(self, span: Span):
        """End a span."""
        span.finish()
        if self._current_span == span:
            self._current_span = span.parent_span

    def get_spans(self, trace_id: Optional[str] = None) -> list[Span]:
        """Get all spans, optionally filtered by trace ID."""
        if trace_id:
            return [s for s in self._spans if s.trace_id == trace_id]
        return self._spans

    def clear(self):
        """Clear all spans."""
        self._spans = []
        self._current_span = None


# Global tracer
_tracer: Optional[Tracer] = None


def get_tracer() -> Tracer:
    """Get the global tracer."""
    global _tracer
    if _tracer is None:
        _tracer = Tracer()
    return _tracer


def trace_function(name: Optional[str] = None):
    """
    Decorator to trace a function.
    """

    def decorator(func: Callable) -> Callable:
        span_name = name or func.__name__

        @functools.wraps(func)
        async def async_wrapper(*args, **kwargs):
            tracer = get_tracer()
            span = tracer.start_span(span_name)

            try:
                result = await func(*args, **kwargs)
                return result
            except Exception as e:
                span.set_error(str(e))
                raise
            finally:
                tracer.end_span(span)
                logger.debug(
                    f"Span {span_name} completed in {span.duration_ms:.2f}ms"
                )

        @functools.wraps(func)
        def sync_wrapper(*args, **kwargs):
            tracer = get_tracer()
            span = tracer.start_span(span_name)

            try:
                result = func(*args, **kwargs)
                return result
            except Exception as e:
                span.set_error(str(e))
                raise
            finally:
                tracer.end_span(span)
                logger.debug(
                    f"Span {span_name} completed in {span.duration_ms:.2f}ms"
                )

        # Return appropriate wrapper
        if asyncio.iscoroutinefunction(func):
            return async_wrapper
        return sync_wrapper

    return decorator


class SpanContext:
    """
    Context manager for creating spans.
    """

    def __init__(self, name: str, trace_id: Optional[str] = None):
        self.name = name
        self.trace_id = trace_id
        self.span: Optional[Span] = None

    def __enter__(self) -> Span:
        tracer = get_tracer()
        self.span = tracer.start_span(self.name, self.trace_id)
        return self.span

    def __exit__(self, exc_type, exc_val, exc_tb):
        if self.span:
            if exc_type:
                self.span.set_error(str(exc_val))
            get_tracer().end_span(self.span)


def record_node_timing(trace_id: str, node: str, duration_ms: float):
    """Record timing for a graph node."""
    collector = get_metrics_collector()
    metrics = collector.get_request(trace_id)
    if metrics:
        metrics.record_node_timing(node, duration_ms)

