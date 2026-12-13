# -*- coding: utf-8 -*-
"""三层标签体系：加载、校验、推断。

L1 要素模块 / L2 设问类型 / L3 采分维度（自然·社科）+ 失分类型。
标签体系是 GeoDoctor 的“学科骨架”：诊断、变式、组卷、掌握度都挂在它上面，
所以这里既做静态校验，也提供基于词表的可解释推断（LLM 不可用时的兜底）。
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Iterable

from .models import Question

# 历史写法/简写 → 标准维度名，保证题库与外部输入都能被接住。
DIMENSION_ALIASES = {
    "社科-环境": "社科-环境质量",
    "自然-水源": "自然-水文",
    "自然-河流": "自然-水文",
    "社科-地价": "社科-土地地价",
    "社科-土地": "社科-土地地价",
    "自然-生态": "自然-植被生态",
    "自然-资源": "自然-资源能源",
    "社科-产业": "社科-产业基础",
    "社科-经济": "社科-经济水平",
    "社科-文化": "社科-文化历史",
    "社科-公共服务": "社科-公共服务",
}


class Taxonomy:
    def __init__(self, data: dict, path: Path | None = None):
        self.data = data
        self.path = path
        self.version = str(data.get("version", "0"))
        self.modules: dict[str, dict] = {m["id"]: m for m in data.get("modules", [])}
        self.module_by_name: dict[str, dict] = {m["name"]: m for m in self.modules.values()}
        self.dimensions: dict[str, dict] = {d["code"]: d for d in data.get("dimensions", [])}
        self.dimension_by_id: dict[str, dict] = {d["id"]: d for d in data.get("dimensions", [])}
        self.question_types: dict[str, dict] = {t["name"]: t for t in data.get("question_types", [])}
        self.error_types: dict[str, dict] = {e["id"]: e for e in data.get("error_types", [])}
        self.lexicon: dict[str, list[str]] = data.get("lexicon", {})
        self._exemplars: list[dict] | None = None

    # ---------- 加载 ----------
    @classmethod
    def load(cls, path: str | Path) -> "Taxonomy":
        path = Path(path)
        data = json.loads(path.read_text(encoding="utf-8"))
        return cls(data, path)

    # ---------- 查询 ----------
    def normalize_dimension(self, name: str) -> str:
        name = (name or "").strip()
        if name in self.dimensions:
            return name
        return DIMENSION_ALIASES.get(name, name)

    def dimension(self, name: str) -> dict:
        code = self.normalize_dimension(name)
        if code not in self.dimensions:
            raise KeyError(f"未知采分维度：{name}")
        return self.dimensions[code]

    def module_name(self, module_id: str) -> str:
        return self.modules.get(module_id, {}).get("name", module_id)

    def module_names(self, module_ids: Iterable[str]) -> list[str]:
        return [self.module_name(m) for m in module_ids]

    def dimension_module_ids(self, code: str) -> list[str]:
        dim = self.dimensions.get(self.normalize_dimension(code))
        if not dim:
            return []
        return [m["id"] for m in self.modules.values() if dim["id"] in m.get("dimension_ids", [])]

    # ---------- 校验 ----------
    def validate_question(self, question: Question) -> list[str]:
        problems: list[str] = []
        for mid in question.modules:
            if mid not in self.modules:
                problems.append(f"{question.id}: 未知模块 {mid}")
        if question.type and question.type not in self.question_types:
            problems.append(f"{question.id}: 未知设问类型 {question.type}")

        if question.kind == "choice":
            if len(question.options) < 2:
                problems.append(f"{question.id}: 选择题至少需要 2 个选项")
            keys = [str(option.get("key", "")) for option in question.options]
            if question.answer_key not in keys:
                problems.append(f"{question.id}: 正确答案 {question.answer_key!r} 不在选项中")
            if not question.dimensions:
                problems.append(f"{question.id}: 选择题需要标注所考维度")
            for dimension in question.dimensions:
                if self.normalize_dimension(dimension) not in self.dimensions:
                    problems.append(f"{question.id}: 未知维度 {dimension}")
            if not question.prompt.strip():
                problems.append(f"{question.id}: 设问为空")
            if question.total_score <= 0:
                problems.append(f"{question.id}: 选择题分值必须大于 0")
            return problems

        if not question.rubric:
            problems.append(f"{question.id}: 评分细则为空")
        judged = 0.0
        for point in question.rubric:
            if self.normalize_dimension(point.dimension) not in self.dimensions:
                problems.append(f"{question.id}/{point.id}: 未知维度 {point.dimension}")
            judged += point.weight
        if question.total_score and abs(judged - question.total_score) > 0.01:
            problems.append(
                f"{question.id}: 细则分值合计 {judged:g} 与满分 {question.total_score:g} 不一致"
            )
        if not question.material.strip() or not question.prompt.strip():
            problems.append(f"{question.id}: 材料或设问为空")
        return problems

    # ---------- 推断 ----------
    def infer_modules(self, text: str) -> list[tuple[str, float]]:
        """按模块关键词命中打分，返回 [(module_id, score)]，用于识题校验/兜底。"""
        text = text or ""
        scored: list[tuple[str, float]] = []
        for mid, module in self.modules.items():
            score = 0.0
            for kw in module.get("keywords", []):
                if kw and kw in text:
                    score += 1.0 + min(len(kw), 4) * 0.25
            if score:
                scored.append((mid, round(score, 2)))
        scored.sort(key=lambda item: item[1], reverse=True)
        return scored

    def infer_type(self, text: str) -> str:
        """根据设问动词 + 宾语推断设问类型，返回类型名（无法判断时返回空串）。"""
        text = text or ""
        best, best_score = "", 0.0
        for name, meta in self.question_types.items():
            score = 0.0
            for verb in meta.get("verbs", []):
                if verb in text:
                    score += 1.0
            for obj in meta.get("objects", []):
                if obj in text:
                    score += 2.0
            if score > best_score:
                best, best_score = name, score
        return best if best_score >= 2.0 else ""

    def exemplars(self) -> list[dict]:
        """所有维度的判定词表（带所属模块），用于跨模块“维度错配”检测。"""
        if self._exemplars is not None:
            return self._exemplars
        items: list[dict] = []
        for code, dim in self.dimensions.items():
            items.append(
                {
                    "code": code,
                    "id": dim["id"],
                    "keywords": list(dim.get("keywords", [])),
                    "aliases": list(dim.get("aliases", [])),
                    "terms": list(dim.get("terms", [])),
                    "module_ids": self.dimension_module_ids(code),
                }
            )
        self._exemplars = items
        return items

    def error_name(self, code: str) -> str:
        return self.error_types.get(code, {}).get("name", code)


def load_taxonomy(path: str | Path) -> Taxonomy:
    return Taxonomy.load(path)
