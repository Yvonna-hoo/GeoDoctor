# -*- coding: utf-8 -*-
"""GeoDoctor 核心数据模型。

设计原则：题目、评分细则、诊断结果都以可序列化的 dataclass 表达，
方便 SQLite 落库、Skill 工具返回 JSON，以及后续导出报告。
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any


def dumps(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


@dataclass
class RubricPoint:
    """一个采分点 = 一个细粒度采分维度 + 分值 + 判定词表。"""

    id: str
    dimension: str
    weight: float
    statement: str
    keywords: list[str] = field(default_factory=list)
    aliases: list[str] = field(default_factory=list)
    terms: list[str] = field(default_factory=list)
    logic: str = ""

    @classmethod
    def from_dict(cls, data: dict) -> "RubricPoint":
        return cls(
            id=str(data["id"]),
            dimension=str(data["dimension"]),
            weight=float(data.get("weight", 1)),
            statement=str(data.get("statement", "")),
            keywords=[str(x) for x in data.get("keywords", [])],
            aliases=[str(x) for x in data.get("aliases", [])],
            terms=[str(x) for x in data.get("terms", [])],
            logic=str(data.get("logic", "")),
        )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "dimension": self.dimension,
            "weight": self.weight,
            "statement": self.statement,
            "keywords": self.keywords,
            "aliases": self.aliases,
            "terms": self.terms,
            "logic": self.logic,
        }


@dataclass
class Question:
    id: str
    title: str
    source: str
    modules: list[str]
    type: str
    difficulty: int
    estimated_minutes: int
    total_score: float
    material: str
    prompt: str
    constraints: dict
    rubric: list[RubricPoint]
    model_answer: str = ""
    variant_spec: dict = field(default_factory=dict)
    kind: str = "constructed"  # constructed / choice
    options: list[dict] = field(default_factory=list)
    answer_key: str = ""
    option_analysis: dict = field(default_factory=dict)
    dimensions: list[str] = field(default_factory=list)
    region: str = ""  # 卷别/省份，如「广东」「上海」「全国乙」
    year: int = 0     # 年份
    origin: str = "exam"  # exam=真题 / generated=AI 生成

    @property
    def stem(self) -> str:
        return f"{self.material}\n{self.prompt}".strip()

    @property
    def dimension_codes(self) -> list[str]:
        if self.rubric:
            seen: list[str] = []
            for point in self.rubric:
                if point.dimension not in seen:
                    seen.append(point.dimension)
            return seen
        return list(self.dimensions)

    def scoring_points(self) -> list[RubricPoint]:
        """统一给诊断/组卷用的采分点。

        综合题直接返回 rubric；选择题按它所考的维度均分分值，
        便于掌握度、组卷与历史统计复用同一套数据结构。
        """
        if self.rubric:
            return self.rubric
        if self.kind == "choice" and self.dimensions:
            weight = self.total_score / len(self.dimensions) if self.dimensions else self.total_score
            return [
                RubricPoint(
                    id=f"{self.id}-D{i + 1}",
                    dimension=dimension,
                    weight=weight,
                    statement=f"选择题所考维度：{dimension}",
                )
                for i, dimension in enumerate(self.dimensions)
            ]
        return []

    def option_map(self) -> dict[str, dict]:
        return {str(option.get("key", "")): option for option in self.options}

    def correct_option(self) -> dict:
        return self.option_map().get(self.answer_key, {})

    def points_of(self, dimension: str) -> list[RubricPoint]:
        return [p for p in self.scoring_points() if p.dimension == dimension]

    @classmethod
    def from_dict(cls, data: dict) -> "Question":
        return cls(
            id=str(data["id"]),
            title=str(data.get("title", "")),
            source=str(data.get("source", "")),
            modules=[str(x) for x in data.get("modules", [])],
            type=str(data.get("type", "")),
            difficulty=int(data.get("difficulty", 3)),
            estimated_minutes=int(data.get("estimated_minutes", 8)),
            total_score=float(data.get("total_score", 0)),
            material=str(data.get("material", "")),
            prompt=str(data.get("prompt", "")),
            constraints=dict(data.get("constraints", {})),
            rubric=[RubricPoint.from_dict(x) for x in data.get("rubric", [])],
            model_answer=str(data.get("model_answer", "")),
            variant_spec=dict(data.get("variant_spec", {})),
            kind=str(data.get("kind", "constructed")),
            options=[dict(x) for x in data.get("options", [])],
            answer_key=str(data.get("answer_key", "")),
            option_analysis=dict(data.get("option_analysis", {})),
            dimensions=[str(x) for x in data.get("dimensions", [])],
            region=str(data.get("region", "")),
            year=int(data.get("year", 0) or 0),
        )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "title": self.title,
            "source": self.source,
            "modules": self.modules,
            "type": self.type,
            "difficulty": self.difficulty,
            "estimated_minutes": self.estimated_minutes,
            "total_score": self.total_score,
            "material": self.material,
            "prompt": self.prompt,
            "constraints": self.constraints,
            "rubric": [p.to_dict() for p in self.rubric],
            "model_answer": self.model_answer,
            "variant_spec": self.variant_spec,
            "kind": self.kind,
            "options": self.options,
            "answer_key": self.answer_key,
            "option_analysis": self.option_analysis,
            "dimensions": self.dimensions,
            "region": self.region,
            "year": self.year,
        }


@dataclass
class PointResult:
    point_id: str
    dimension: str
    weight: float
    statement: str
    credit: float
    status: str  # hit / partial / miss
    evidence: list[dict] = field(default_factory=list)
    best_score: float = 0.0
    role: str = "condition"  # condition / measure / impact

    def to_dict(self) -> dict:
        return {
            "point_id": self.point_id,
            "dimension": self.dimension,
            "weight": self.weight,
            "statement": self.statement,
            "credit": self.credit,
            "status": self.status,
            "evidence": self.evidence,
            "best_score": round(self.best_score, 3),
            "score": round(self.weight * self.credit, 2),
            "role": self.role,
        }


@dataclass
class Diagnosis:
    question_id: str
    student_id: str
    tags: dict
    earned: float
    total: float
    points: list[PointResult]
    misreads: list[dict] = field(default_factory=list)
    term_issues: list[dict] = field(default_factory=list)
    logic_issues: list[dict] = field(default_factory=list)
    next_actions: list[str] = field(default_factory=list)
    created_at: str = ""
    answer: str = ""
    choice: dict | None = None

    @property
    def rate(self) -> float:
        return round(self.earned / self.total, 4) if self.total else 0.0

    @property
    def grade(self) -> str:
        if self.rate >= 0.85:
            return "优秀"
        if self.rate >= 0.7:
            return "良好"
        if self.rate >= 0.5:
            return "合格"
        return "待提升"

    @property
    def hits(self) -> list[PointResult]:
        return [p for p in self.points if p.status == "hit"]

    @property
    def misses(self) -> list[PointResult]:
        return [p for p in self.points if p.status == "miss"]

    @property
    def coverage(self) -> float:
        return round(self.earned / self.total, 4) if self.total else 0.0

    def to_dict(self) -> dict:
        return {
            "question_id": self.question_id,
            "student_id": self.student_id,
            "tags": self.tags,
            "earned": round(self.earned, 2),
            "total": self.total,
            "rate": self.rate,
            "grade": self.grade,
            "coverage": self.coverage,
            "points": [p.to_dict() for p in self.points],
            "misreads": self.misreads,
            "term_issues": self.term_issues,
            "logic_issues": self.logic_issues,
            "next_actions": self.next_actions,
            "created_at": self.created_at,
            "answer": self.answer,
            "choice": self.choice,
        }
