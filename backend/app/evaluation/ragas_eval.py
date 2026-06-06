"""
backend/app/evaluation/ragas_eval.py
──────────────────────────────────────
Phase 6 — RAGAS Evaluation Pipeline

Runs automated evaluation of all 12 RAG strategies.
Metrics: faithfulness, answer_relevancy, context_precision, context_recall

Usage:
  from app.evaluation.ragas_eval import run_full_evaluation
  results = run_full_evaluation(exam="NEET", n_questions=20)
  
  # Or via API:
  POST /api/agents/run-eval?exam=NEET&n_questions=20

The eval pipeline:
  1. Load test questions from PostgreSQL (or use built-in test set)
  2. Run each strategy on all questions
  3. Score with RAGAS metrics using GPT-4o-mini as judge
  4. Log results to MLflow
  5. Return comparison table + per-strategy scores

Schedule: Run after every major code change, once a week minimum.
Target scores: faithfulness > 0.85, answer_relevancy > 0.80
"""
from __future__ import annotations
import json
from typing import Optional
from loguru import logger
from app.core.config import settings


# ── Built-in test questions (fallback if DB is empty) ────────────────────────

DEFAULT_TEST_QUESTIONS = [
    {"question": "What is the role of ATP synthase in oxidative phosphorylation?",
     "ground_truth": "ATP synthase uses the proton gradient across the inner mitochondrial membrane to synthesize ATP from ADP and Pi through chemiosmosis. Protons flow through its F0 subunit, driving rotation of the F1 subunit which catalyzes ATP synthesis.",
     "type": "factual", "exam": "NEET"},
    {"question": "Explain DNA replication in detail.",
     "ground_truth": "DNA replication is semi-conservative. Helicase unwinds the double helix. Primase adds RNA primers. DNA polymerase III synthesizes the leading strand continuously and lagging strand in Okazaki fragments. DNA ligase joins fragments. The result is two identical DNA molecules.",
     "type": "conceptual", "exam": "NEET"},
    {"question": "How does glycolysis connect to the Krebs cycle?",
     "ground_truth": "Glycolysis converts glucose to two pyruvate molecules in the cytoplasm. Pyruvate decarboxylation converts pyruvate to Acetyl-CoA, releasing CO2 and producing NADH. Acetyl-CoA enters the Krebs cycle in the mitochondrial matrix where it is oxidised to CO2, generating NADH, FADH2, and ATP.",
     "type": "multi_hop", "exam": "NEET"},
    {"question": "What is Newton's second law?",
     "ground_truth": "Newton's second law states Force = mass × acceleration (F = ma). The net force on an object equals its mass times its acceleration. Doubling force doubles acceleration for the same mass.",
     "type": "factual", "exam": "JEE"},
    {"question": "Explain the concept of hybridisation.",
     "ground_truth": "Hybridisation is the mixing of atomic orbitals to form new hybrid orbitals of equivalent energy. sp hybridisation gives 2 hybrid orbitals (linear), sp2 gives 3 (trigonal planar), sp3 gives 4 (tetrahedral). It explains molecular geometry and bond angles.",
     "type": "conceptual", "exam": "JEE"},
]


def run_full_evaluation(
    exam:        str = "NEET",
    n_questions: int = 20,
    strategies:  Optional[list[str]] = None,
    log_mlflow:  bool = True,
) -> dict:
    """
    Run RAGAS evaluation across all strategies.
    
    Args:
        exam:        Target exam to evaluate
        n_questions: Number of test questions
        strategies:  List of strategy names (default: all)
        log_mlflow:  Whether to log to MLflow
    
    Returns:
        {strategy_name: {metric: score}, "best_strategy": name, "summary": text}
    """
    from app.rag.basic_rag import basic_rag
    from app.rag.hybrid_rag import hybrid_rag
    from app.rag.hyde_rag import hyde_rag
    from app.rag.self_rag import self_rag
    from app.rag.fusion_rag import fusion_rag
    from app.rag.crag import crag

    ALL_STRATEGIES = {
        "basic_rag":  lambda q: basic_rag(q,  exam=exam),
        "hybrid_rag": lambda q: hybrid_rag(q, exam=exam),
        "hyde_rag":   lambda q: hyde_rag(q,   exam=exam),
        "self_rag":   lambda q: self_rag(q,   exam=exam),
        "fusion_rag": lambda q: fusion_rag(q, exam=exam),
        "crag":       lambda q: crag(q,       exam=exam),
    }

    to_eval = {k: v for k, v in ALL_STRATEGIES.items()
               if strategies is None or k in strategies}

    # Load test questions
    test_qs = _load_test_questions(exam, n_questions)

    # Run inference for each strategy
    all_results: dict[str, list[dict]] = {name: [] for name in to_eval}
    for i, item in enumerate(test_qs):
        logger.info(f"Eval [{i+1}/{len(test_qs)}]: {item['question'][:60]}")
        for name, fn in to_eval.items():
            try:
                r = fn(item["question"])
                all_results[name].append({
                    "question":     item["question"],
                    "answer":       r.answer,
                    "contexts":     [s.content for s in r.sources],
                    "ground_truth": item["ground_truth"],
                })
            except Exception as e:
                logger.warning(f"  {name} failed: {e}")
                all_results[name].append({
                    "question": item["question"], "answer": "ERROR",
                    "contexts": [], "ground_truth": item["ground_truth"],
                })

    # RAGAS scoring
    strategy_scores = {}
    METRIC_NAMES    = ["faithfulness","answer_relevancy","context_precision","context_recall"]

    try:
        from ragas import evaluate
        from ragas.metrics import faithfulness, answer_relevancy, context_precision, context_recall
        from ragas.llms import LangchainLLMWrapper
        from ragas.embeddings import LangchainEmbeddingsWrapper
        from langchain_openai import ChatOpenAI, OpenAIEmbeddings
        from datasets import Dataset

        judge_llm = LangchainLLMWrapper(ChatOpenAI(model="gpt-4o-mini", temperature=0,
                                                    openai_api_key=settings.openai_api_key))
        judge_emb = LangchainEmbeddingsWrapper(OpenAIEmbeddings(model="text-embedding-3-small",
                                                                  openai_api_key=settings.openai_api_key))
        metrics = [faithfulness, answer_relevancy, context_precision, context_recall]

        for name, results in all_results.items():
            valid = [r for r in results if r["answer"] != "ERROR" and r["contexts"]]
            if not valid:
                strategy_scores[name] = {m: 0.0 for m in METRIC_NAMES}
                continue
            logger.info(f"RAGAS scoring {name} ({len(valid)} samples)...")
            ds  = Dataset.from_list(valid)
            res = evaluate(dataset=ds, metrics=metrics, llm=judge_llm, embeddings=judge_emb)
            df  = res.to_pandas()
            strategy_scores[name] = {m: round(float(df[m].mean()), 3) for m in METRIC_NAMES}

    except ImportError:
        logger.warning("ragas not installed — returning mock scores")
        strategy_scores = {name: {m: 0.0 for m in METRIC_NAMES} for name in to_eval}

    # Find best strategy per metric
    best = {}
    for m in METRIC_NAMES:
        best[m] = max(strategy_scores, key=lambda s: strategy_scores[s].get(m, 0))

    # Log to MLflow
    if log_mlflow:
        try:
            _log_to_mlflow(strategy_scores, exam, n_questions)
        except Exception as e:
            logger.warning(f"MLflow logging failed: {e}")

    summary = "\n".join(
        f"  {name:<18} F={s.get('faithfulness',0):.3f} "
        f"AR={s.get('answer_relevancy',0):.3f} "
        f"CP={s.get('context_precision',0):.3f} "
        f"CR={s.get('context_recall',0):.3f}"
        for name, s in strategy_scores.items()
    )
    logger.info(f"\n=== RAGAS Results ({exam}) ===\n{summary}")

    return {
        "exam":             exam,
        "n_questions":      len(test_qs),
        "strategy_scores":  strategy_scores,
        "best_per_metric":  best,
        "summary":          summary,
    }


def _load_test_questions(exam: str, n: int) -> list[dict]:
    """Load test questions from DB or use defaults."""
    try:
        from app.models.database import get_sync_db
        from sqlalchemy import text
        with get_sync_db() as db:
            rows = db.execute(text("""
                SELECT question_text AS question, explanation AS ground_truth
                FROM questions WHERE exam=:exam AND approved=true LIMIT :n
            """), {"exam": exam, "n": n}).fetchall()
            if rows:
                return [{"question": r.question, "ground_truth": r.ground_truth or "",
                         "type": "factual", "exam": exam} for r in rows]
    except Exception:
        pass

    # Fallback: use built-in test questions filtered by exam
    qs = [q for q in DEFAULT_TEST_QUESTIONS if q.get("exam") == exam or True]
    return qs[:n]


def _log_to_mlflow(scores: dict, exam: str, n_questions: int):
    """Log evaluation results to MLflow."""
    import mlflow
    from datetime import datetime

    with mlflow.start_run(run_name=f"ragas_eval_{exam}_{datetime.now().strftime('%Y%m%d_%H%M')}"):
        mlflow.log_params({"exam": exam, "n_questions": n_questions})
        for strategy, metrics in scores.items():
            for metric, value in metrics.items():
                mlflow.log_metric(f"{strategy}_{metric}", value)
