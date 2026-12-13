# -*- coding: utf-8 -*-
"""同维度变式生成。

约束：换情境（地域/作物/工程/主体），**不换采分逻辑**。
实现：母题携带 variant_spec 模板 + 情境槽位；生成后由 validate() 做四项硬校验：
1. 采分维度集合一致；2. 设问类型一致；3. 分值权重一致；4. 情境确实变化且无答案泄漏。
校验不通过直接判失败，不进入题库 —— 这是“变式”与“随便编一道题”的分界线。
"""
from __future__ import annotations

import datetime as _dt
import itertools

from . import text as T
from .models import Question, RubricPoint
from .taxonomy import Taxonomy


class VariantGenerator:
    def __init__(self, taxonomy: Taxonomy, llm=None):
        self.taxonomy = taxonomy
        self.llm = llm
        self._counter = itertools.count(1)

    def generate(
        self, question: Question, n: int = 3, use_llm: bool = False
    ) -> list[dict]:
        if not question.variant_spec or not question.variant_spec.get("contexts"):
            raise ValueError(f"{question.id} 未配置 variant_spec，无法生成同维度变式")

        templates = question.variant_spec
        contexts = templates["contexts"]
        variants: list[dict] = []
        for i in range(max(1, n)):
            context = contexts[i % len(contexts)]
            variant = self._from_template(question, templates["template"], context, i + 1)
            variant["validation"] = self.validate(question, variant)
            if use_llm and self.llm is not None:
                llm_variant = self._from_llm(question, variant, i + 1)
                if llm_variant and self.validate(question, llm_variant)["passed"]:
                    variant = llm_variant
            variants.append(variant)
        return variants

    # ---------- 模板生成 ----------
    def _from_template(
        self, question: Question, template: str, context: dict, index: int
    ) -> dict:
        text = template.format(**context)
        if "\n问题：" in text:
            material, prompt = text.split("\n问题：", 1)
            prompt = "问题：" + prompt
        else:
            material, prompt = text, question.prompt
        material = material.strip()
        if material.startswith("材料："):
            material = material[len("材料："):].strip()
        label = (
            context.get("crop")
            or context.get("industry")
            or context.get("project")
            or context.get("city")
            or context.get("region")
            or ""
        )
        rubric = [
            RubricPoint(
                id=f"{point.id}-V{index}",
                dimension=self.taxonomy.normalize_dimension(point.dimension),
                weight=point.weight,
                statement=point.statement,
                keywords=list(point.keywords),
                aliases=list(point.aliases),
                terms=list(point.terms),
                logic=point.logic,
            )
            for point in question.rubric
        ]
        variant = {
            "id": f"V-{question.id}-{index:02d}",
            "question_id": question.id,
            "index": index,
            "title": f"{question.title}（变式{index}｜{label}）" if label else f"{question.title}（变式{index}）",
            "material": material.strip(),
            "prompt": prompt.strip(),
            "type": question.type,
            "modules": list(question.modules),
            "difficulty": question.difficulty,
            "total_score": question.total_score,
            "rubric": [p.to_dict() for p in rubric],
            "context": dict(context),
            "transfer_note": self._transfer_note(question),
            "generator": "template",
            "created_at": _dt.datetime.now().isoformat(timespec="seconds"),
        }
        variant["stem"] = f"{variant['material']}\n{variant['prompt']}"
        return variant

    # ---------- LLM 生成（可选） ----------
    def _from_llm(self, question: Question, base: dict, index: int) -> dict | None:
        prompt = (
            "你是高中地理命题人。请保持采分维度与评分细则完全不变，改写下面这道题的"
            "情境（地域、对象、数据），生成一道同维度变式题。\n"
            "【母题】\n" + question.stem + "\n\n"
            "【必须保留的采分维度】\n"
            + "、".join(question.dimension_codes)
            + "\n\n只输出 JSON：{\"material\": \"...\", \"prompt\": \"...\", \"transfer_note\": \"...\"}"
        )
        try:
            payload = self.llm.chat_json(
                "你是严谨的地理命题人，只输出 JSON。", prompt, temperature=0.7
            )
        except Exception:
            return None
        if not isinstance(payload, dict) or not payload.get("material") or not payload.get("prompt"):
            return None
        variant = dict(base)
        variant.update(
            {
                "id": f"V-{question.id}-L{index:02d}",
                "material": str(payload["material"]).strip(),
                "prompt": str(payload["prompt"]).strip(),
                "transfer_note": str(payload.get("transfer_note", base["transfer_note"])),
                "generator": "llm",
            }
        )
        variant["stem"] = f"{variant['material']}\n{variant['prompt']}"
        return variant

    # ---------- 校验 ----------
    def validate(self, original: Question, variant: dict) -> dict:
        checks: dict[str, dict] = {}

        orig_dims = sorted({self.taxonomy.normalize_dimension(d) for d in original.dimension_codes})
        var_dims = sorted({self.taxonomy.normalize_dimension(p["dimension"]) for p in variant["rubric"]})
        checks["dimensions_equal"] = {
            "passed": orig_dims == var_dims,
            "detail": f"母题 {orig_dims} / 变式 {var_dims}",
        }

        checks["type_equal"] = {
            "passed": variant.get("type") == original.type,
            "detail": f"{original.type} vs {variant.get('type')}",
        }

        orig_weights = sorted(
            (self.taxonomy.normalize_dimension(p.dimension), p.weight) for p in original.rubric
        )
        var_weights = sorted(
            (self.taxonomy.normalize_dimension(p["dimension"]), float(p["weight"]))
            for p in variant["rubric"]
        )
        checks["weights_equal"] = {
            "passed": orig_weights == var_weights,
            "detail": f"{len(orig_weights)} 个采分点分值一致" if orig_weights == var_weights else "分值不一致",
        }

        similarity = T.dice(variant.get("stem", ""), original.stem)
        changed_slots = [
            key
            for key, value in (variant.get("context") or {}).items()
            if key != "score" and T.compact(str(value)) not in T.compact(original.material)
        ]
        checks["context_changed"] = {
            "passed": bool(changed_slots) and similarity < 0.97,
            "detail": (
                f"变更情境槽位 {changed_slots}；相似度 {similarity:.2f}（需 < 0.97）"
                if changed_slots
                else f"未检测到情境变化（相似度 {similarity:.2f}）"
            ),
        }

        leaks = []
        for point in original.rubric:
            if T.dice(variant.get("material", ""), point.statement) >= 0.6:
                leaks.append(point.id)
        checks["no_answer_leak"] = {
            "passed": not leaks,
            "detail": "无评分细则原文泄漏" if not leaks else f"疑似泄漏：{leaks}",
        }

        inferred = [mid for mid, _ in self.taxonomy.infer_modules(variant.get("stem", ""))[:3]]
        modules_ok = bool(set(inferred) & set(original.modules)) or not inferred
        checks["module_consistent"] = {
            "passed": modules_ok,
            "detail": f"推断模块 {inferred}，母题模块 {original.modules}",
        }

        return {
            "passed": all(item["passed"] for item in checks.values()),
            "checks": checks,
        }

    # ---------- 迁移说明 ----------
    @staticmethod
    def _transfer_note(question: Question) -> str:
        seen: list[str] = []
        parts: list[str] = []
        for point in question.rubric:
            if point.dimension in seen:
                continue
            seen.append(point.dimension)
            parts.append(f"{point.dimension}（{point.weight:g}分）")
        return "母题采分链：" + " → ".join(parts) + "。变式仅替换情境，采分维度与分值不变。"


def generate_variants(
    question: Question, taxonomy: Taxonomy, n: int = 3, use_llm: bool = False, llm=None
) -> list[dict]:
    return VariantGenerator(taxonomy, llm).generate(question, n=n, use_llm=use_llm)
