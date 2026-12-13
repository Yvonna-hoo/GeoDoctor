# -*- coding: utf-8 -*-
"""案例 → 模拟题：由模型提议，规则层校验，人工确认后才算数。

设计边界（与项目整体一致）：
- 模型只负责「提议」材料与设问；
- 采分点必须落在 taxonomy 已登记的维度上，否则整题作废；
- 每个采分点必须自带 keywords / aliases / terms，否则无法诊断，也作废；
- 生成结果默认是「候选题」，不进正式题库。
"""
from __future__ import annotations

from typing import Any

from . import text as T
from .llm import LLMClient, LLMError
from .taxonomy import Taxonomy

SYSTEM = "你是高中地理命题教师，只输出 JSON，不写任何解释文字。"

PROMPT = """根据下面这条现实案例，命一道高中人文地理综合题。

【案例】
{case}

【约束】
1. 必须落在人文地理（人类活动与人地关系）。案例偏自然时，从人类活动、治理或规划角度设问。
2. module 只能取以下之一：{modules}
3. type 只能取以下之一：{types}
4. 材料 120-200 字，必须包含可用于推理的具体条件（数字、区位、政策等），不得直接给结论。
5. 采分点 3-4 个，dimension 必须取自：{dimensions}
6. 每个采分点给出：
   - statement：一句可判分的表述（含学科术语）
   - keywords：3-5 个题干/材料里会出现的词
   - aliases：2-4 个学生可能用的口语说法
   - terms：2-3 个学科术语（判满分必须命中）
   - weight：1-4 的整数
7. 所有采分点权重之和不得超过总分 {total}。

【只输出这个 JSON】
{{"title": "简短标题",
 "module": "M-XXX",
 "type": "区位分析",
 "material": "材料正文",
 "prompt": "设问（含分值）",
 "total_score": {total},
 "rubric": [
   {{"dimension": "自然-气候", "weight": 2, "statement": "...",
     "keywords": ["..."], "aliases": ["..."], "terms": ["..."]}}
 ],
 "reference_answer": "参考答案"}}
"""

MIN_MATERIAL = 60
MAX_MATERIAL = 700


def _module_text(taxonomy: Taxonomy) -> str:
    return "、".join(f"{mid}（{info.get('name', '')}）" for mid, info in taxonomy.modules.items())


def _dimension_text(taxonomy: Taxonomy) -> str:
    return "、".join(taxonomy.dimensions.keys())


def build_messages(taxonomy: Taxonomy, case_text: str, total: int = 10) -> list[dict]:
    return [
        {"role": "system", "content": SYSTEM},
        {
            "role": "user",
            "content": PROMPT.format(
                case=case_text.strip()[:1500],
                modules=_module_text(taxonomy),
                types="、".join(taxonomy.question_types),
                dimensions=_dimension_text(taxonomy),
                total=total,
            ),
        },
    ]


def validate(
    data: dict[str, Any],
    taxonomy: Taxonomy,
    existing: list[Any] | None = None,
) -> dict[str, Any]:
    """校验生成的题是否「可诊断」。不通过就不能入库。"""
    errors: list[str] = []
    warnings: list[str] = []

    if not isinstance(data, dict):
        return {"passed": False, "errors": ["模型返回的不是 JSON 对象"], "warnings": []}

    module = str(data.get("module") or "").strip()
    qtype = str(data.get("type") or "").strip()
    material = str(data.get("material") or "").strip()
    prompt = str(data.get("prompt") or "").strip()
    rubric = data.get("rubric") or []
    try:
        total = float(data.get("total_score") or 10)
    except (TypeError, ValueError):
        total = 10.0

    if module not in taxonomy.modules:
        errors.append(f"module「{module}」不在标签体系里")
    if qtype not in taxonomy.question_types:
        errors.append(f"设问类型「{qtype}」不在标签体系里")
    if not (MIN_MATERIAL <= len(material) <= MAX_MATERIAL):
        errors.append(f"材料长度 {len(material)} 字，应在 {MIN_MATERIAL}-{MAX_MATERIAL} 之间")
    if len(prompt) < 8:
        errors.append("设问太短")
    if not isinstance(rubric, list) or not (3 <= len(rubric) <= 6):
        errors.append(f"采分点应为 3-6 个，实际 {len(rubric) if isinstance(rubric, list) else '非列表'}")

    weight_sum = 0.0
    seen_dims: set[str] = set()
    for index, point in enumerate(rubric if isinstance(rubric, list) else [], 1):
        if not isinstance(point, dict):
            errors.append(f"第 {index} 个采分点不是对象")
            continue
        dim = str(point.get("dimension") or "").strip()
        if dim not in taxonomy.dimensions:
            errors.append(f"第 {index} 个采分点维度「{dim}」未登记")
        else:
            seen_dims.add(dim)
        try:
            weight = float(point.get("weight") or 0)
        except (TypeError, ValueError):
            weight = 0.0
        if not (0 < weight <= 4):
            errors.append(f"第 {index} 个采分点权重 {weight} 超出 1-4")
        weight_sum += weight
        if len(str(point.get("statement") or "").strip()) < 6:
            errors.append(f"第 {index} 个采分点缺少可判分的 statement")
        if not point.get("terms"):
            errors.append(f"第 {index} 个采分点缺少 terms（没有术语就无法判满分）")
        if not point.get("keywords"):
            warnings.append(f"第 {index} 个采分点没有 keywords，学生口语表达可能漏判")

    if weight_sum > total + 0.01:
        errors.append(f"权重合计 {weight_sum:g} 超过总分 {total:g}")
    if len(seen_dims) < min(3, len(rubric)):
        warnings.append("采分点维度过于集中，练习题区分度可能不足")

    # 与题库去重
    if existing and material:
        for question in existing:
            other = getattr(question, "material", "") or ""
            if other and T.dice(material, other) >= 0.62:
                errors.append(f"与题库中「{getattr(question, 'title', '')}」材料高度重复")
                break

    return {"passed": not errors, "errors": errors, "warnings": warnings, "weight_sum": weight_sum}


def generate(
    llm: LLMClient,
    taxonomy: Taxonomy,
    existing: list[Any],
    case_text: str,
    total: int = 10,
    retries: int = 1,
) -> dict[str, Any]:
    """让模型出题，校验；不合格就带着错误重试一次。"""
    if not llm.available:
        raise LLMError("案例生题需要连接模型，请先在左下角“设置”里配置")

    messages = build_messages(taxonomy, case_text, total)
    attempts: list[dict[str, Any]] = []

    for attempt in range(retries + 1):
        raw = llm.chat_json(messages[0]["content"], messages[1]["content"], temperature=0.4)
        check = validate(raw, taxonomy, existing)
        attempts.append(
            {
                "attempt": attempt + 1,
                "passed": check["passed"],
                "errors": check["errors"],
            }
        )
        if check["passed"]:
            return {
                "ok": True,
                "question": raw,
                "validation": check,
                "attempts": attempts,
                "status": "candidate",
                "note": "这是候选题：请核对材料和采分点后，再决定是否加入题库。",
            }
        # 带着错误重试一次
        messages = build_messages(taxonomy, case_text, total)
        messages.append({"role": "assistant", "content": "（上一次输出未通过校验）"})
        messages.append(
            {
                "role": "user",
                "content": "上一次输出有以下问题，请修正后重新输出完整 JSON：\n- "
                + "\n- ".join(check["errors"][:8]),
            }
        )

    return {
        "ok": False,
        "question": None,
        "validation": validate({}, taxonomy, existing),
        "attempts": attempts,
        "status": "rejected",
        "note": "两次生成都未通过校验，已拒绝入库。",
    }
