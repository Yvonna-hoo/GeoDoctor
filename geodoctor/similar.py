# -*- coding: utf-8 -*-
"""题库检索：给定题目或一段描述，找“采分结构相近”的题。

为什么不是普通相似题推荐：
- 通用检索按文本相似度排序，GeoDoctor 按「设问类型 + 采分维度 + 模块 + 文本」混合排序；
- 返回结果必须解释“为什么像”：共享了哪些采分维度，差异维度是什么；
- 检索是入口：先找同类题，找不到再走同维度变式生成。
"""
from __future__ import annotations

import math
from collections import Counter

from . import text as T
from .models import Question
from .taxonomy import Taxonomy

TEXT_WEIGHT = 0.40
DIM_WEIGHT = 0.30
TYPE_WEIGHT = 0.22
MODULE_WEIGHT = 0.08


def infer_dimensions(text: str, taxonomy: Taxonomy, limit: int = 6) -> list[str]:
    """从自由文本中推断采分维度（用于“学生直接贴题”的检索）。"""
    scores: dict[str, float] = {}
    for code, dim in taxonomy.dimensions.items():
        score = 0.0
        for keyword in dim.get("keywords", []):
            if keyword and T.contains(text, keyword):
                score += 1.0 + min(len(keyword), 4) * 0.1
        for alias in dim.get("aliases", []):
            if alias and T.contains(text, alias):
                score += 0.6
        for term in dim.get("terms", []):
            if term and T.contains(text, term):
                score += 1.2
        if score > 0:
            scores[code] = score
    ranked = sorted(scores.items(), key=lambda item: item[1], reverse=True)
    return [code for code, score in ranked[:limit] if score >= 1.0]


class QuestionIndex:
    def __init__(self, questions: list[Question], taxonomy: Taxonomy):
        self.questions = questions
        self.taxonomy = taxonomy
        self._grams = [T.ngrams(q.stem) for q in questions]
        self._df: Counter[str] = Counter()
        for grams in self._grams:
            self._df.update(set(grams))
        self._n = max(1, len(questions))

    # ---------- 文本相似度 ----------
    def _idf(self, gram: str) -> float:
        return math.log((self._n + 1) / (self._df.get(gram, 0) + 1)) + 1.0

    def _text_similarity(self, query_grams: set[str], doc_index: int) -> float:
        doc_grams = self._grams[doc_index]
        common = query_grams & doc_grams
        if not common:
            return 0.0
        numerator = sum(self._idf(g) ** 2 for g in common)
        q_norm = sum(self._idf(g) ** 2 for g in query_grams) ** 0.5
        d_norm = sum(self._idf(g) ** 2 for g in doc_grams) ** 0.5
        if not q_norm or not d_norm:
            return 0.0
        return numerator / (q_norm * d_norm)

    # ---------- 主检索 ----------
    def search(
        self,
        text: str | None = None,
        question: Question | None = None,
        k: int = 5,
        exclude_id: str | None = None,
    ) -> list[dict]:
        if question is not None:
            query_text = question.stem
            qtype = question.type
            qmodules = set(question.modules)
            qdims = [self.taxonomy.normalize_dimension(d) for d in question.dimension_codes]
            exclude_id = exclude_id or question.id
        elif text:
            query_text = text
            qtype = self.taxonomy.infer_type(text)
            qmodules = {mid for mid, _ in self.taxonomy.infer_modules(text)[:2]}
            qdims = infer_dimensions(text, self.taxonomy)
        else:
            raise ValueError("text 与 question 至少提供一个")

        query_grams = T.ngrams(query_text)
        scored: list[dict] = []
        for index, candidate in enumerate(self.questions):
            if candidate.id == exclude_id:
                continue
            text_score = self._text_similarity(query_grams, index)
            doc_dims = [self.taxonomy.normalize_dimension(d) for d in candidate.dimension_codes]
            shared_dims = [d for d in doc_dims if d in set(qdims)]
            dim_score = len(shared_dims) / max(1, len(qdims)) if qdims else 0.0
            type_score = 1.0 if qtype and candidate.type == qtype else 0.0
            module_score = (
                len(set(candidate.modules) & qmodules) / max(1, len(qmodules)) if qmodules else 0.0
            )

            parts: list[tuple[float, float]] = [(TEXT_WEIGHT, text_score)]
            if qdims:
                parts.append((DIM_WEIGHT, dim_score))
            if qtype:
                parts.append((TYPE_WEIGHT, type_score))
            if qmodules:
                parts.append((MODULE_WEIGHT, module_score))
            total_weight = sum(weight for weight, _ in parts)
            score = sum(weight * value for weight, value in parts) / total_weight if total_weight else 0.0
            structure_weight = DIM_WEIGHT + TYPE_WEIGHT + MODULE_WEIGHT
            structure_score = (
                DIM_WEIGHT * dim_score + TYPE_WEIGHT * type_score + MODULE_WEIGHT * module_score
            ) / structure_weight if qdims or qtype or qmodules else 0.0

            reasons: list[str] = []
            if shared_dims:
                reasons.append("共享采分维度：" + "、".join(shared_dims))
            if type_score:
                reasons.append(f"同设问类型：{candidate.type}")
            same_modules = [self.taxonomy.module_name(m) for m in candidate.modules if m in qmodules]
            if same_modules:
                reasons.append("同属模块：" + "、".join(same_modules))
            if text_score >= 0.25:
                reasons.append(f"文本相似度 {text_score:.2f}")

            scored.append(
                {
                    "question": candidate,
                    "score": round(score, 4),
                    "structure_score": round(structure_score, 4),
                    "text_similarity": round(text_score, 4),
                    "dimension_overlap": round(dim_score, 4),
                    "type_match": bool(type_score),
                    "shared_dimensions": shared_dims,
                    "extra_dimensions": [d for d in doc_dims if d not in set(qdims)],
                    "reasons": reasons,
                }
            )

        scored.sort(key=lambda item: (item["score"], item["text_similarity"]), reverse=True)
        return scored[: max(1, k)]


def search_similar(
    questions: list[Question],
    taxonomy: Taxonomy,
    text: str | None = None,
    question: Question | None = None,
    k: int = 5,
) -> list[dict]:
    return QuestionIndex(questions, taxonomy).search(text=text, question=question, k=k)
