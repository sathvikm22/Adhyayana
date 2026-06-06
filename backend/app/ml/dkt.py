"""
backend/app/ml/dkt.py
──────────────────────
Step 21 — Deep Knowledge Tracing (DKT)

DKT models student knowledge as a hidden state updated after every interaction.

vs IRT:
  IRT    = static P(correct) given ability θ and item difficulty b
  DKT    = dynamic P(correct on concept c) after observing response history

  IRT tells you WHERE the student is right now.
  DKT tells you HOW MUCH each concept is known RIGHT NOW given the sequence.

The pykt library provides:
  DKT     — vanilla LSTM-based knowledge tracing
  DKVMN   — memory-augmented with key-value memory
  AKT     — attention-based knowledge tracing (best accuracy)

We use DKT vanilla here as the baseline.
Replace with AKT after collecting 10k+ student responses.

Training data format:
  [(student_id, concept_id, correct), ...]

Use the ASSISTments public dataset for pre-training.
Fine-tune on your exam response data.

Concept ID mapping:
  concept_id = "{exam}:{chapter}:{topic}"
  e.g. "NEET:Cell_Biology:Mitosis"
  
  We use the same concept_ids as the mastery_scores table.
"""
from __future__ import annotations
import os
import numpy as np
from typing import Optional
from loguru import logger

# ── Concept Vocabulary ────────────────────────────────────────────────────────

_concept_vocab: dict[str, int] = {}   # concept_id → integer index
_vocab_size = 0

def get_concept_index(concept_id: str) -> int:
    """Get integer index for concept, adding to vocab if new."""
    global _vocab_size
    if concept_id not in _concept_vocab:
        _concept_vocab[concept_id] = _vocab_size
        _vocab_size += 1
    return _concept_vocab[concept_id]


# ── DKT Inference (Simplified) ────────────────────────────────────────────────

def dkt_predict_mastery(
    response_history: list[dict],   # [{concept_id, correct}] in order
    target_concepts:  list[str],    # concepts to predict mastery for
) -> dict[str, float]:
    """
    Run DKT forward pass on response history.
    Returns P(mastery) for each target concept.
    
    If pykt is installed: uses DKT LSTM model.
    Fallback: uses Bayesian Knowledge Tracing (BKT) approximation.
    """
    if not response_history:
        return {c: 0.5 for c in target_concepts}

    try:
        return _dkt_pykt(response_history, target_concepts)
    except Exception as e:
        logger.debug(f"pykt DKT unavailable ({e}), using BKT fallback")
        return _bkt_fallback(response_history, target_concepts)


def _dkt_pykt(response_history: list[dict], target_concepts: list[str]) -> dict[str, float]:
    """
    DKT via pykt library.
    
    Requires: pip install pykt torch
    First run downloads pre-trained weights (~200MB).
    """
    import torch
    from pykt.models import DKT

    # Build interaction sequence
    # Format: (concept_index * 2 + correct) for each interaction
    interactions = []
    for r in response_history:
        cid = r.get("concept_id", "")
        correct = int(r.get("correct", 0))
        idx = get_concept_index(cid)
        interactions.append(idx * 2 + correct)

    if not interactions:
        return {c: 0.5 for c in target_concepts}

    # Load or create DKT model
    model = _get_dkt_model()
    if model is None:
        return _bkt_fallback(response_history, target_concepts)

    # Run forward pass
    model.eval()
    with torch.no_grad():
        seq = torch.tensor([interactions], dtype=torch.long)
        output = model(seq)    # Shape: [1, seq_len, n_concepts]
        # Get predictions at last timestep
        last_pred = output[0, -1, :].sigmoid().numpy()

    results = {}
    for concept in target_concepts:
        idx = get_concept_index(concept)
        if idx < len(last_pred):
            results[concept] = round(float(last_pred[idx]), 3)
        else:
            results[concept] = 0.5
    return results


def _bkt_fallback(response_history: list[dict], target_concepts: list[str]) -> dict[str, float]:
    """
    Bayesian Knowledge Tracing (BKT) fallback.
    
    BKT parameters (from literature):
      P(learn)   = 0.4  — probability of learning at each correct attempt
      P(forget)  = 0.1  — probability of forgetting
      P(slip)    = 0.2  — P(wrong | knows concept)
      P(guess)   = 0.25 — P(correct | doesn't know concept)
    
    Much simpler than DKT but still better than raw accuracy.
    """
    P_LEARN, P_FORGET, P_SLIP, P_GUESS = 0.4, 0.1, 0.2, 0.25

    # Group responses by concept
    by_concept: dict[str, list[int]] = {}
    for r in response_history:
        cid = r.get("concept_id","")
        if cid:
            by_concept.setdefault(cid, []).append(int(r.get("correct", 0)))

    results = {}
    for concept in target_concepts:
        responses = by_concept.get(concept, [])
        if not responses:
            results[concept] = 0.5
            continue

        # BKT forward pass
        p_know = 0.5   # Prior
        for correct in responses:
            # Update: P(know | response)
            if correct:
                p_correct_know    = 1 - P_SLIP
                p_correct_unknown = P_GUESS
            else:
                p_correct_know    = P_SLIP
                p_correct_unknown = 1 - P_GUESS

            p_obs   = p_know * p_correct_know + (1-p_know) * p_correct_unknown
            p_know  = (p_know * p_correct_know) / max(p_obs, 1e-9)

            # Learning update
            p_know = p_know * (1 - P_FORGET) + (1 - p_know) * P_LEARN

        results[concept] = round(min(0.99, max(0.01, p_know)), 3)

    return results


# ── DKT Model Cache ───────────────────────────────────────────────────────────

_dkt_model = None

def _get_dkt_model():
    """Load DKT model (lazy initialization)."""
    global _dkt_model
    if _dkt_model is not None:
        return _dkt_model

    model_path = os.path.join(os.path.dirname(__file__), "dkt_weights.pt")
    if not os.path.exists(model_path):
        logger.info("DKT weights not found — using BKT fallback until model is trained")
        return None

    try:
        import torch
        from pykt.models import DKT
        model = DKT(n_question=max(500, _vocab_size), n_pid=0, n_blocks=1,
                    d_model=128, dropout=0.1)
        model.load_state_dict(torch.load(model_path, map_location="cpu"))
        model.eval()
        _dkt_model = model
        logger.info("DKT model loaded from checkpoint")
        return model
    except Exception as e:
        logger.warning(f"DKT model load failed: {e}")
        return None


# ── Training Helper ───────────────────────────────────────────────────────────

def prepare_training_data(db) -> list[dict]:
    """
    Pull training data from PostgreSQL for DKT fine-tuning.
    
    Returns list of student sequences for pykt's DKTDataset.
    
    Run after collecting 1000+ student responses:
      from app.ml.dkt import prepare_training_data, train_dkt
      data = prepare_training_data(db)
      train_dkt(data, epochs=50)
    """
    from sqlalchemy import text
    rows = db.execute(text("""
        SELECT student_id, topic, correct, created_at
        FROM quiz_attempts
        WHERE topic IS NOT NULL
        ORDER BY student_id, created_at
    """)).fetchall()

    sequences: dict[str, list] = {}
    for row in rows:
        sid = str(row.student_id)
        sequences.setdefault(sid, []).append({
            "concept_id": row.topic,
            "correct":    int(row.correct),
        })

    return [{"student_id": sid, "responses": seq} for sid, seq in sequences.items()]
