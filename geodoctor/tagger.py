# -*- coding: utf-8 -*-
"""识题：把题目映射到三层标签。

规则优先、LLM 可选。规则推断同时承担两个职责：
1. 无标注新题进入题库时给出初始标签；
2. 校验 LLM 给的标签是否越出标签体系（防止模型自造维度）。
"""
from __future__ import annotations

import re

from .models import Question
from .taxonomy import Taxonomy

ANGLE_PATTERN = re.compile(r"从([^，。；]{1,14}?)(?:角度|方面|条件|因素)")


def _angle_to_dimensions(angle_text: str, taxonomy: Taxonomy) -> list[str]:
    angle_text = angle_text.strip()
    codes: list[str] = []
    if not angle_text:
        return codes
    broad = {
        "自然": "自然",
        "社会经济": "社科",
        "社会": "社科",
        "经济": "社科",
        "人文": "社科",
    }
    for word, group in broad.items():
        if word in angle_text:
            codes.extend(d["code"] for d in taxonomy.dimensions.values() if d["group"] == group)
    for code, dim in taxonomy.dimensions.items():
        name = dim["name"]
        if name and name in angle_text:
            codes.append(code)
            continue
        hits = [kw for kw in dim.get("keywords", []) if kw and kw in angle_text]
        if len(hits) >= 1:
            codes.append(code)
    # 去重并保序
    result: list[str] = []
    for code in codes:
        if code not in result:
            result.append(code)
    return result


def infer_polarity(prompt: str, question_type: str) -> str:
    if any(word in prompt for word in ("不利", "危害", "问题", "挑战", "劣势")):
        return "不利"
    if any(word in prompt for word in ("有利", "优势", "条件")):
        return "优势"
    if any(word in prompt for word in ("措施", "建议", "对策", "治理")):
        return "措施"
    if "影响" in prompt or "意义" in prompt or "作用" in prompt:
        return "影响"
    if "原因" in prompt or "为什么" in prompt:
        return "原因"
    return question_type


def tag_question(question: Question, taxonomy: Taxonomy) -> dict:
    """返回三层标签 + 约束条件 + 推断置信度。"""
    modules = list(question.modules)
    module_source = "declared"
    if not modules:
        inferred = taxonomy.infer_modules(question.stem)
        modules = [mid for mid, _ in inferred[:1]]
        module_source = "inferred"

    qtype = question.type
    type_source = "declared"
    if not qtype:
        qtype = taxonomy.infer_type(question.prompt)
        type_source = "inferred"

    constraints = dict(question.constraints or {})
    angle = constraints.get("angle") or []
    if not angle:
        match = ANGLE_PATTERN.search(question.prompt)
        if match:
            angle = _angle_to_dimensions(match.group(1), taxonomy)
    constraints["angle"] = [taxonomy.normalize_dimension(a) for a in angle]
    constraints.setdefault("polarity", infer_polarity(question.prompt, qtype))

    inferred_modules = taxonomy.infer_modules(question.stem)
    inferred_ids = [mid for mid, _ in inferred_modules]
    overlap = [mid for mid in modules if mid in inferred_ids]
    confidence = 0.98 if module_source == "declared" else 0.75
    warnings: list[str] = []
    if module_source == "declared" and inferred_ids and not overlap:
        confidence -= 0.25
        warnings.append(
            "题目材料关键词与声明模块无交集，请核对模块标签："
            f"声明 {taxonomy.module_names(modules)}，推断 {taxonomy.module_names(inferred_ids[:2])}"
        )

    dimension_codes: list[str] = []
    for point in question.scoring_points():
        code = taxonomy.normalize_dimension(point.dimension)
        if code not in dimension_codes:
            dimension_codes.append(code)
    return {
        "modules": modules,
        "module_names": taxonomy.module_names(modules),
        "type": qtype,
        "kind": question.kind,
        "question_title": question.title,
        "dimensions": dimension_codes,
        "dimension_count": len(dimension_codes),
        "point_count": len(question.scoring_points()),
        "constraints": constraints,
        "difficulty": question.difficulty,
        "total_score": question.total_score,
        "source": {"modules": module_source, "type": type_source},
        "confidence": round(max(confidence, 0.3), 2),
        "warnings": warnings,
        "inferred_modules": [
            {"id": mid, "name": taxonomy.module_name(mid), "score": score}
            for mid, score in inferred_modules[:3]
        ],
    }


TAG_PROMPT = """你是高中地理教研员。请对下面这道人文地理综合题做三层标签标注。

【标签体系】
第一层 要素模块：{modules}
第二层 设问类型：{types}
第三层 采分维度：{dimensions}

【题目】
{stem}

【要求】
1. 只输出 JSON，不要解释；
2. 字段：modules（模块名数组）、type（设问类型名）、dimensions（采分维度名数组，按重要性排序）、
   constraints（angle 数组、polarity 字符串）、confidence（0~1）；
3. 维度必须来自给定列表，不得自造；若题目涉及两个设问，dimensions 需覆盖两部分。
"""


def build_tag_prompt(question: Question, taxonomy: Taxonomy) -> str:
    return TAG_PROMPT.format(
        modules="、".join(m["name"] for m in taxonomy.modules.values()),
        types="、".join(taxonomy.question_types.keys()),
        dimensions="、".join(d["code"] for d in taxonomy.dimensions.values()),
        stem=question.stem,
    )
