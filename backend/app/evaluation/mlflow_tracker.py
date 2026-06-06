"""
backend/app/evaluation/mlflow_tracker.py
──────────────────────────────────────────
Phase 6 — MLflow Experiment Tracking

Tracks:
  - IRT model calibration runs (ability_theta convergence)
  - DKT training epochs (loss, accuracy)
  - RAGAS evaluation runs (all 12 strategy metrics)
  - LangSmith trace summaries (latency, token cost)

MLflow UI:
  Run: mlflow ui --host 0.0.0.0 --port 5001
  Open: http://localhost:5001

Experiment hierarchy:
  examai/
    ├── ragas_evaluations/      ← strategy comparison runs
    ├── irt_calibration/        ← student ability estimation
    ├── dkt_training/           ← DKT model training runs
    └── production_metrics/     ← daily latency/cost tracking
"""
from __future__ import annotations
import os
from typing import Optional
from loguru import logger


def get_mlflow():
    """Lazy import mlflow — don't fail if not installed."""
    try:
        import mlflow
        # Configure tracking URI (default: local ./mlruns, or MLflow server)
        tracking_uri = os.getenv("MLFLOW_TRACKING_URI", "http://localhost:5001")
        mlflow.set_tracking_uri(tracking_uri)
        return mlflow
    except ImportError:
        logger.warning("mlflow not installed — experiment tracking disabled")
        return None


class ExamAITracker:
    """
    Wrapper for MLflow tracking with ExamAI-specific helpers.
    
    Usage:
        tracker = ExamAITracker("ragas_evaluations")
        with tracker.start_run("hybrid_rag_eval"):
            tracker.log_ragas_scores("hybrid_rag", scores)
            tracker.log_rag_latency("hybrid_rag", latency_ms)
    """

    def __init__(self, experiment_name: str = "examai"):
        self.mlflow = get_mlflow()
        self.experiment_name = experiment_name
        if self.mlflow:
            self.mlflow.set_experiment(experiment_name)

    def start_run(self, run_name: str):
        if self.mlflow:
            return self.mlflow.start_run(run_name=run_name)
        return _NoOpContext()

    def log_ragas_scores(self, strategy: str, scores: dict):
        """Log RAGAS metrics for a strategy."""
        if not self.mlflow:
            return
        for metric, value in scores.items():
            self.mlflow.log_metric(f"{strategy}/{metric}", value)

        # Check against targets
        targets = {
            "faithfulness":     0.85,
            "answer_relevancy": 0.80,
            "context_precision":0.78,
            "context_recall":   0.75,
        }
        for metric, target in targets.items():
            score = scores.get(metric, 0)
            self.mlflow.log_metric(f"{strategy}/passes_{metric}", float(score >= target))

    def log_rag_latency(self, strategy: str, latency_ms: float, token_cost: float = 0.0):
        """Log retrieval latency and token cost."""
        if not self.mlflow:
            return
        self.mlflow.log_metric(f"{strategy}/latency_ms",   latency_ms)
        self.mlflow.log_metric(f"{strategy}/token_cost_usd", token_cost)

    def log_irt_update(self, student_id: str, old_theta: float,
                        new_theta: float, n_responses: int):
        """Log IRT ability estimate convergence."""
        if not self.mlflow:
            return
        self.mlflow.log_metrics({
            "irt/theta_delta":    abs(new_theta - old_theta),
            "irt/new_theta":      new_theta,
            "irt/n_responses":    n_responses,
        })

    def log_dkt_epoch(self, epoch: int, loss: float, accuracy: float):
        """Log DKT training progress."""
        if not self.mlflow:
            return
        self.mlflow.log_metrics({"dkt/loss": loss, "dkt/accuracy": accuracy}, step=epoch)

    def log_system_metrics(self):
        """Log Qdrant query latency, API response time, token usage."""
        if not self.mlflow:
            return
        # These would normally come from Prometheus metrics
        # Placeholder for production integration
        pass


class _NoOpContext:
    def __enter__(self): return self
    def __exit__(self, *args): pass


# ── Decorator for automatic latency tracking ─────────────────────────────────

def track_rag_call(strategy_name: str):
    """
    Decorator to automatically track RAG call latency and token cost.
    
    Usage:
        @track_rag_call("hybrid_rag")
        def hybrid_rag(question, exam, subject):
            ...
    """
    import functools
    import time

    tracker = ExamAITracker("production_metrics")

    def decorator(fn):
        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            start = time.time()
            result = fn(*args, **kwargs)
            elapsed_ms = (time.time() - start) * 1000
            try:
                with tracker.start_run(f"{strategy_name}_call"):
                    tracker.log_rag_latency(strategy_name, elapsed_ms)
            except Exception:
                pass
            return result
        return wrapper
    return decorator
