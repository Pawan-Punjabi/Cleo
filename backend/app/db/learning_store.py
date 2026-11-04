"""Prompt-learning store (design-reasoning loop, step 8).

Append-only outcomes from the Vision Critic; advisory reads for the concept
stage. EVERYTHING here is best-effort (D-10, like the manifest): a missing
table, a corrupt row or a locked database never fails a run — writes return
``False`` and reads return ``[]``.

Bias rule (advisory, read-side): only combos with ``score >= MIN_BIAS_SCORE``
may influence seeded generation, so ordinary (or failing) runs never poison
later ones.
"""

from __future__ import annotations

import json
import logging
import uuid
from typing import Any, Optional

from sqlalchemy import desc, select

from app.db.engine import get_session
from app.db.orm import PromptLearning

logger = logging.getLogger(__name__)

MIN_BIAS_SCORE = 80.0


def record_concept_outcome(
    *,
    category_slug: str,
    attributes: dict[str, Any],
    score: float,
    run_id: Optional[str] = None,
) -> bool:
    """Append one outcome. Returns True when stored, False on ANY failure."""
    try:
        row = PromptLearning(
            id=f"learn_{uuid.uuid4().hex[:12]}",
            category_slug=str(category_slug or "default")[:60],
            attributes_json=json.dumps(attributes or {}, ensure_ascii=False),
            score=float(score),
            run_id=str(run_id)[:24] if run_id else None,
        )
        with get_session() as session:
            session.add(row)
        return True
    except Exception:
        logger.warning("Learning store write failed (best-effort); continuing.", exc_info=True)
        return False


def top_attribute_combos(
    category_slug: str,
    *,
    limit: int = 3,
    min_score: float = MIN_BIAS_SCORE,
) -> list[dict[str, Any]]:
    """Top-scoring attribute combos for a category, best first. Never raises."""
    try:
        with get_session() as session:
            rows = session.execute(
                select(PromptLearning)
                .where(PromptLearning.category_slug == str(category_slug or "default")[:60])
                .where(PromptLearning.score >= float(min_score))
                .order_by(desc(PromptLearning.score), desc(PromptLearning.created_at))
                .limit(max(1, int(limit)))
            ).scalars().all()
        out: list[dict[str, Any]] = []
        for row in rows:
            try:
                attributes = json.loads(row.attributes_json or "")
            except (TypeError, ValueError):
                continue
            if isinstance(attributes, dict) and attributes:
                out.append(attributes)
        return out
    except Exception:
        logger.warning("Learning store read failed (advisory); bias skipped.", exc_info=True)
        return []
