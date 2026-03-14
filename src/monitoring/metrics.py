import time
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Optional

from prometheus_client import Counter, Histogram, Gauge


@dataclass
class RequestMetrics:
    """Metrics for a single request/plan generation."""

    trace_id: str
    start_time: float = field(default_factory=time.time)
    end_time: Optional[float] = None

    # Timing
    node_timings: dict[str, float] = field(default_factory=dict)
    total_duration_ms: int = 0

    # Counts
    iterations: int = 0
    tool_calls: int = 0
    llm_calls: int = 0
    cache_hits: int = 0
    cache_misses: int = 0

    # Tokens (for LLM-based agents)
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0

    # API calls
    external_api_calls: dict[str, int] = field(default_factory=lambda: defaultdict(int))

    # Status
    success: bool = False
    error_message: Optional[str] = None

    def record_node_timing(self, node: str, duration_ms: float):
        """Record timing for a graph node."""
        self.node_timings[node] = duration_ms

    def record_api_call(self, api_name: str):
        """Record an external API call."""
        self.external_api_calls[api_name] += 1

    def finish(self, success: bool, error: Optional[str] = None):
        """Mark the request as finished."""
        self.end_time = time.time()
        self.total_duration_ms = int((self.end_time - self.start_time) * 1000)
        self.success = success
        self.error_message = error

    def to_dict(self) -> dict:
        """Convert to dictionary for logging/export."""
        return {
            "trace_id": self.trace_id,
            "duration_ms": self.total_duration_ms,
            "iterations": self.iterations,
            "tool_calls": self.tool_calls,
            "llm_calls": self.llm_calls,
            "cache_hits": self.cache_hits,
            "cache_misses": self.cache_misses,
            "total_tokens": self.total_tokens,
            "external_api_calls": dict(self.external_api_calls),
            "node_timings": self.node_timings,
            "success": self.success,
            "error": self.error_message,
        }


class MetricsCollector:
    """
    Collects and aggregates metrics across requests.
    """

    def __init__(self):
        self._requests: dict[str, RequestMetrics] = {}
        self._aggregates = {
            "total_requests": 0,
            "successful_requests": 0,
            "failed_requests": 0,
            "total_duration_ms": 0,
            "total_iterations": 0,
            "total_tool_calls": 0,
            "total_llm_calls": 0,
            "total_tokens": 0,
        }

    def start_request(self, trace_id: str) -> RequestMetrics:
        """Start tracking a new request."""
        metrics = RequestMetrics(trace_id=trace_id)
        self._requests[trace_id] = metrics
        self._aggregates["total_requests"] += 1

        # Update active requests gauge
        try:
            active_plan_requests.inc()
        except Exception:
            pass

        return metrics

    def get_request(self, trace_id: str) -> Optional[RequestMetrics]:
        """Get metrics for a request."""
        return self._requests.get(trace_id)

    def finish_request(self, trace_id: str, success: bool, error: Optional[str] = None):
        """Finish tracking a request and update aggregates."""
        metrics = self._requests.get(trace_id)
        if not metrics:
            return

        metrics.finish(success, error)

        # Update Prometheus metrics
        try:
            update_prometheus_metrics(metrics)
        except Exception:
            # Don't fail if Prometheus metrics fail
            pass

        # Update aggregates
        if success:
            self._aggregates["successful_requests"] += 1
        else:
            self._aggregates["failed_requests"] += 1

        self._aggregates["total_duration_ms"] += metrics.total_duration_ms
        self._aggregates["total_iterations"] += metrics.iterations
        self._aggregates["total_tool_calls"] += metrics.tool_calls
        self._aggregates["total_llm_calls"] += metrics.llm_calls
        self._aggregates["total_tokens"] += metrics.total_tokens

        # Decrement active requests gauge
        try:
            active_plan_requests.dec()
        except Exception:
            pass

    def get_aggregates(self) -> dict:
        """Get aggregate metrics."""
        total = self._aggregates["total_requests"]
        if total == 0:
            return self._aggregates

        return {
            **self._aggregates,
            "avg_duration_ms": self._aggregates["total_duration_ms"] / total,
            "avg_iterations": self._aggregates["total_iterations"] / total,
            "success_rate": self._aggregates["successful_requests"] / total,
        }

    def get_recent_requests(self, limit: int = 10) -> list[dict]:
        """Get metrics for recent requests."""
        requests = sorted(
            self._requests.values(),
            key=lambda x: x.start_time,
            reverse=True,
        )
        return [r.to_dict() for r in requests[:limit]]


# Global metrics collector
_collector: Optional[MetricsCollector] = None


def get_metrics_collector() -> MetricsCollector:
    """Get the global metrics collector."""
    global _collector
    if _collector is None:
        _collector = MetricsCollector()
    return _collector


def record_metric(trace_id: str, metric_name: str, value: float):
    """Record a metric value."""
    collector = get_metrics_collector()
    metrics = collector.get_request(trace_id)
    if metrics:
        if metric_name == "tool_calls":
            metrics.tool_calls += int(value)
        elif metric_name == "llm_calls":
            metrics.llm_calls += int(value)
        elif metric_name == "cache_hit":
            metrics.cache_hits += int(value)
        elif metric_name == "cache_miss":
            metrics.cache_misses += int(value)
        elif metric_name == "tokens":
            metrics.total_tokens += int(value)


# Plan generation metrics
plan_requests_total = Counter(
    "meal_planner_plan_requests_total",
    "Total number of plan generation requests",
    ["status"]  # status: pending, running, completed, failed
)

plan_generation_duration_seconds = Histogram(
    "meal_planner_plan_generation_duration_seconds",
    "Time spent generating meal plans",
    buckets=(1, 5, 10, 30, 60, 120, 300, 600)
)

plan_iterations = Histogram(
    "meal_planner_plan_iterations",
    "Number of iterations used to generate a plan",
    buckets=(1, 2, 3, 4, 5, 10, 15, 20)
)

plan_tool_calls_total = Counter(
    "meal_planner_tool_calls_total",
    "Total number of tool calls during plan generation",
    ["tool_name"]
)

plan_llm_calls_total = Counter(
    "meal_planner_llm_calls_total",
    "Total number of LLM calls during plan generation"
)

plan_tokens_total = Counter(
    "meal_planner_tokens_total",
    "Total number of tokens used",
    ["type"]  # type: input, output, total
)

plan_cache_operations_total = Counter(
    "meal_planner_cache_operations_total",
    "Total cache operations",
    ["operation"]  # operation: hit, miss
)

plan_external_api_calls_total = Counter(
    "meal_planner_external_api_calls_total",
    "Total external API calls",
    ["api_name"]
)

# Active requests gauge
active_plan_requests = Gauge(
    "meal_planner_active_plan_requests",
    "Number of currently active plan generation requests"
)


def update_prometheus_metrics(metrics: RequestMetrics):
    """Update Prometheus metrics from RequestMetrics."""
    # Update status counter
    status = "completed" if metrics.success else "failed"
    plan_requests_total.labels(status=status).inc()

    if metrics.total_duration_ms > 0:
        plan_generation_duration_seconds.observe(metrics.total_duration_ms / 1000.0)

    if metrics.iterations > 0:
        plan_iterations.observe(metrics.iterations)

    # Update LLM calls
    if metrics.llm_calls > 0:
        plan_llm_calls_total.inc(metrics.llm_calls)

    # Update tokens
    if metrics.input_tokens > 0:
        plan_tokens_total.labels(type="input").inc(metrics.input_tokens)
    if metrics.output_tokens > 0:
        plan_tokens_total.labels(type="output").inc(metrics.output_tokens)
    if metrics.total_tokens > 0:
        plan_tokens_total.labels(type="total").inc(metrics.total_tokens)

    # Update cache operations
    if metrics.cache_hits > 0:
        plan_cache_operations_total.labels(operation="hit").inc(metrics.cache_hits)
    if metrics.cache_misses > 0:
        plan_cache_operations_total.labels(operation="miss").inc(metrics.cache_misses)

    # Update external API calls
    for api_name, count in metrics.external_api_calls.items():
        plan_external_api_calls_total.labels(api_name=api_name).inc(count)
