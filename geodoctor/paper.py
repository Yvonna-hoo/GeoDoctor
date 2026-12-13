# -*- coding: utf-8 -*-
"""组卷：基于薄弱采分维度的贪心覆盖。

目标函数（每题得分）：
    Σ 薄弱权重 × √该维度分值 / 用时^0.3
约束：模块≤2题、同设问类型≤2题、总时长≤目标×1.2、同一题不重复。
贪心每选一题就把已覆盖维度的边际收益打折，保证“补短板”而不是“重复刷已会的”。
"""
from __future__ import annotations

import datetime as _dt
import math
import uuid

from .mastery import MasteryTracker
from .models import Question
from .store import Store
from .taxonomy import Taxonomy

MAX_PER_MODULE = 2
MAX_PER_TYPE = 2
TIME_TOLERANCE = 1.2


class PaperAssembler:
    def __init__(self, taxonomy: Taxonomy, store: Store):
        self.taxonomy = taxonomy
        self.store = store
        self.tracker = MasteryTracker(store)

    # ---------- 权重 ----------
    def dimension_weights(self, student_id: str, questions: list[Question]) -> dict[str, dict]:
        snapshot = {row["dimension"]: row for row in self.tracker.snapshot(student_id)}
        weights: dict[str, dict] = {}
        for question in questions:
            for point in question.scoring_points():
                dimension = self.taxonomy.normalize_dimension(point.dimension)
                if dimension in weights:
                    continue
                row = snapshot.get(dimension)
                if row:
                    weight = (
                        0.5 * (1 - row["mastery"])
                        + 0.3 * row["miss_rate"]
                        + 0.2 * min(row["streak"], 3) / 3
                    )
                    weights[dimension] = {
                        "weight": round(weight, 4),
                        "mastery": row["mastery"],
                        "attempts": row["attempts"],
                        "reason": f"掌握度{row['mastery']:.0%}，遗漏率{row['miss_rate']:.0%}",
                    }
                else:
                    weights[dimension] = {
                        "weight": 0.6,
                        "mastery": None,
                        "attempts": 0,
                        "reason": "未测维度（探索性覆盖）",
                    }
        return weights

    # ---------- 组卷 ----------
    def assemble(
        self,
        student_id: str,
        n: int = 6,
        minutes: int = 45,
        exclude_recent_days: int = 3,
        regions: list[str] | None = None,
        kinds: list[str] | None = None,
        origins: list[str] | None = None,
    ) -> dict:
        questions = self.store.questions()
        if origins:
            questions = [q for q in questions if q.origin in origins]
        if regions:
            questions = [q for q in questions if q.region in regions]
        if kinds:
            questions = [q for q in questions if q.kind in kinds]
        if not questions:
            raise ValueError("题库为空，请先 seed")
        weights = self.dimension_weights(student_id, questions)
        candidates = [
            q for q in questions if not self._recently_mastered(student_id, q, exclude_recent_days)
        ]
        if len(candidates) < n:
            candidates = questions

        selected: list[Question] = []
        covered: set[str] = set()
        module_count: dict[str, int] = {}
        type_count: dict[str, int] = {}
        total_minutes = 0
        time_cap = minutes * TIME_TOLERANCE

        while len(selected) < n:
            best: tuple[float, Question, list[str]] | None = None
            for question in candidates:
                if question in selected:
                    continue
                modules = list(question.modules)
                if any(module_count.get(m, 0) >= MAX_PER_MODULE for m in modules):
                    continue
                if type_count.get(question.type, 0) >= MAX_PER_TYPE:
                    continue
                if total_minutes + question.estimated_minutes > time_cap:
                    continue
                value, fresh = self._value_of(question, weights, covered, selected)
                if best is None or value > best[0]:
                    best = (value, question, fresh)
            if best is None:
                break
            _, question, fresh = best
            selected.append(question)
            covered.update(fresh)
            for module in question.modules:
                module_count[module] = module_count.get(module, 0) + 1
            type_count[question.type] = type_count.get(question.type, 0) + 1
            total_minutes += question.estimated_minutes

        items = [self._item(question, weights, covered) for question in selected]
        paper = {
            "id": f"P-{uuid.uuid4().hex[:10]}",
            "student_id": student_id,
            "created_at": _dt.datetime.now().isoformat(timespec="seconds"),
            "strategy": "greedy-weighted-coverage",
            "target": {"questions": n, "minutes": minutes},
            "items": items,
            "weights": weights,
            "summary": self._summary(items, selected, weights, covered),
        }
        return paper

    # ---------- 内部 ----------
    def _value_of(
        self,
        question: Question,
        weights: dict[str, dict],
        covered: set[str],
        selected: list[Question],
    ) -> tuple[float, list[str]]:
        dimension_value: dict[str, float] = {}
        for point in question.scoring_points():
            dimension = self.taxonomy.normalize_dimension(point.dimension)
            dimension_value[dimension] = dimension_value.get(dimension, 0) + point.weight

        fresh = [d for d in dimension_value if d not in covered]
        if fresh:
            value = sum(
                weights.get(d, {"weight": 0.5})["weight"] * math.sqrt(dimension_value[d])
                for d in fresh
            )
        else:
            value = 0.15 * sum(
                weights.get(d, {"weight": 0.5})["weight"] for d in dimension_value
            )

        selected_types = {q.type for q in selected}
        selected_modules = {m for q in selected for m in q.modules}
        if question.type not in selected_types:
            value += 0.18
        if not (set(question.modules) & selected_modules):
            value += 0.12
        value += max(0.0, 0.12 - abs(question.difficulty - 3.5) * 0.04)
        return value / (question.estimated_minutes ** 0.3), fresh

    def _item(self, question: Question, weights: dict[str, dict], covered: set[str]) -> dict:
        dims = []
        for raw_dimension in question.dimension_codes:
            dimension = self.taxonomy.normalize_dimension(raw_dimension)
            row = weights.get(dimension, {})
            mastery = row.get("mastery")
            if mastery is None:
                status = "未测"
            elif mastery < 0.45:
                status = "薄弱"
            else:
                status = "巩固"
            dims.append(
                {
                    "dimension": dimension,
                    "weight": row.get("weight"),
                    "mastery": mastery,
                    "status": status,
                }
            )
        dims.sort(key=lambda item: item.get("weight") or 0, reverse=True)
        reason = "；".join(
            f"{d['dimension']}（{d['mastery']:.0%}）" if d["mastery"] is not None else f"{d['dimension']}（未测）"
            for d in dims[:3]
        )
        return {
            "question_id": question.id,
            "title": question.title,
            "module": self.taxonomy.module_names(question.modules),
            "type": question.type,
            "kind": question.kind,
            "difficulty": question.difficulty,
            "minutes": question.estimated_minutes,
            "score": question.total_score,
            "dimensions": dims,
            "reason": f"覆盖待补维度：{reason}",
        }

    def _summary(
        self,
        items: list[dict],
        selected: list[Question],
        weights: dict[str, dict],
        covered: set[str],
    ) -> dict:
        weak = [d for d, row in weights.items() if (row.get("mastery") is None or row["mastery"] < 0.6)]
        covered_weak = [d for d in weak if d in covered]
        return {
            "questions": len(items),
            "total_score": round(sum(item["score"] for item in items), 1),
            "total_minutes": sum(item["minutes"] for item in items),
            "dimensions_covered": len(covered),
            "weak_dimensions": len(weak),
            "weak_covered": len(covered_weak),
            "weak_coverage_rate": round(len(covered_weak) / len(weak), 3) if weak else 1.0,
            "modules": sorted({m for q in selected for m in q.modules}),
        }

    def _recently_mastered(self, student_id: str, question: Question, days: int) -> bool:
        latest = self.store.latest_attempt(student_id, question.id)
        if not latest:
            return False
        try:
            seen = _dt.datetime.fromisoformat(latest["created_at"])
        except (KeyError, ValueError):
            return False
        if (_dt.datetime.now() - seen).days > days:
            return False
        return float(latest.get("rate", 0)) >= 0.85


def assemble_paper(
    student_id: str, taxonomy: Taxonomy, store: Store, n: int = 6, minutes: int = 45
) -> dict:
    return PaperAssembler(taxonomy, store).assemble(student_id, n=n, minutes=minutes)
