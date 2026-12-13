# -*- coding: utf-8 -*-
"""终端报告渲染（纯文本，便于录屏与截图）。"""
from __future__ import annotations

from .models import Diagnosis, Question
from .taxonomy import Taxonomy

LINE = "─" * 62
HEAVY = "═" * 62


def _bar(value: float, width: int = 10) -> str:
    filled = int(round(max(0.0, min(1.0, value)) * width))
    return "█" * filled + "░" * (width - filled)


def render_tags(tags: dict, taxonomy: Taxonomy) -> str:
    angle = "、".join(tags["constraints"].get("angle", [])) or "无"
    compound = tags["constraints"].get("compound") or []
    compound_text = f"｜复合设问：{'＋'.join(compound)}" if compound else ""
    return (
        f"【识题】模块：{'、'.join(tags['module_names'])}｜设问：{tags['type']}{compound_text}｜"
        f"采分维度 {tags['dimension_count']} 个｜限定角度：{angle}｜置信度 {tags['confidence']:.0%}"
    )


def render_diagnosis(diagnosis: Diagnosis, question: Question, taxonomy: Taxonomy) -> str:
    lines: list[str] = [HEAVY, "GeoDoctor 人文地理作答诊断报告", HEAVY]
    lines.append(f"题目：{question.id}｜{question.title}")
    lines.append(render_tags(diagnosis.tags, taxonomy))
    lines.append(
        f"【得分】{diagnosis.earned:g} / {diagnosis.total:g}（{diagnosis.rate:.0%}）"
        f"｜等级：{diagnosis.grade}｜采分覆盖率：{diagnosis.coverage:.0%}"
    )
    lines.append(LINE)

    if diagnosis.hits:
        lines.append("【命中采分点】")
        for point in diagnosis.hits:
            evidence = point.evidence[0]["clause"] if point.evidence else ""
            lines.append(f"  ✓ {point.dimension}（{point.weight:g}分）")
            lines.append(f"    证据：“{evidence}”")
            lines.append(f"    评分点：{point.statement}")
    partial = [p for p in diagnosis.points if p.status == "partial"]
    if partial:
        lines.append("【部分命中】")
        for point in partial:
            evidence = point.evidence[0]["clause"] if point.evidence else ""
            lines.append(f"  ◐ {point.dimension}（{point.weight:g}分，得 {point.weight * point.credit:.1f} 分）")
            lines.append(f"    证据：“{evidence}”")
            lines.append(f"    评分点：{point.statement}")

    if diagnosis.misses:
        lines.append("【遗漏采分点】")
        for point in diagnosis.misses:
            lines.append(f"  ✗ {point.dimension}（{point.weight:g}分）")
            lines.append(f"    评分点：{point.statement}")
            if point.weight >= 2:
                lines.append("    该点分值与区分度较高，优先补")

    if diagnosis.misreads:
        lines.append("【审题偏差】")
        for item in diagnosis.misreads:
            lines.append(f"  ⚠ {item['code']} {item['name']}：{item['detail']}")
            if item.get("evidence"):
                lines.append(f"    证据：“{item['evidence']}”")
            if item.get("advice"):
                lines.append(f"    改法：{item['advice']}")

    if diagnosis.term_issues:
        lines.append("【术语失分】")
        for item in diagnosis.term_issues[:4]:
            lines.append(f"  △ {item['dimension']}：{item['suggestion']}")

    if diagnosis.logic_issues:
        lines.append("【表述逻辑】")
        for item in diagnosis.logic_issues:
            lines.append(f"  ◇ {item['name']}：{item['detail']}")

    lines.append(LINE)
    lines.append("【下一步】")
    for index, action in enumerate(diagnosis.next_actions, 1):
        lines.append(f"  {index}. {action}")
    return "\n".join(lines)


def render_mastery(snapshot: list[dict], taxonomy: Taxonomy, student: str = "") -> str:
    lines = [HEAVY, f"GeoDoctor 掌握度画像{f'（{student}）' if student else ''}", HEAVY]
    if not snapshot:
        lines.append("暂无作答记录。")
        return "\n".join(lines)
    lines.append(f"{'采分维度':<14}{'掌握度':<7}{'状态':<7}{'作答':<5}{'遗漏率':<7}最近记录")
    for row in snapshot:
        lines.append(
            f"{row['dimension']:<14}{_bar(row['mastery'])} {row['mastery']:.0%}  "
            f"{row['status']:<6}{row['attempts']:<5}{row['miss_rate']:.0%}    "
            f"{row['days_since'] if row['days_since'] is not None else '-'} 天前"
        )
    lines.append(LINE)
    weak = [row["dimension"] for row in snapshot if row["attempts"] and row["mastery"] < 0.45]
    lines.append("薄弱维度：" + ("、".join(weak) if weak else "暂无（继续做变式题验证迁移）"))
    return "\n".join(lines)


def render_similar(hits: list[dict], taxonomy: Taxonomy, query: str = "") -> str:
    lines = [HEAVY, f"GeoDoctor 同类题检索{f'（{query}）' if query else ''}", HEAVY]
    if not hits:
        lines.append("题库中暂未找到采分结构相近的题，可改用同维度变式生成。")
        return "\n".join(lines)
    for index, hit in enumerate(hits, 1):
        question = hit["question"]
        lines.append(
            f"{index}. {question.id}｜{question.title}｜结构匹配 {hit['structure_score']:.0%}｜"
            f"综合 {hit['score']:.0%}｜{question.total_score:g}分/{question.estimated_minutes}分钟"
        )
        lines.append(
            f"   模块：{'、'.join(taxonomy.module_names(question.modules))}｜设问：{question.type}"
        )
        if hit["shared_dimensions"]:
            lines.append("   共享采分维度：" + "、".join(hit["shared_dimensions"]))
            if hit["extra_dimensions"]:
                lines.append("   本题额外覆盖：" + "、".join(hit["extra_dimensions"]))
        else:
            covered = [d for d in question.dimension_codes]
            lines.append("   覆盖采分维度：" + "、".join(covered))
        lines.append("   检索依据：" + "；".join(hit["reasons"]))
    return "\n".join(lines)


def render_variants(variants: list[dict]) -> str:
    lines = [HEAVY, "GeoDoctor 同维度变式", HEAVY]
    for variant in variants:
        validation = variant["validation"]
        flag = "✓ 校验通过" if validation["passed"] else "✗ 校验未通过"
        lines.append(f"{variant['id']}｜{variant['title']}｜{flag}")
        lines.append(f"  材料：{variant['material']}")
        lines.append(f"  {variant['prompt']}")
        lines.append(f"  情境槽位：" + "，".join(f"{k}={v}" for k, v in variant.get("context", {}).items()))
        lines.append(f"  迁移说明：{variant['transfer_note']}")
        for name, check in validation["checks"].items():
            mark = "✓" if check["passed"] else "✗"
            lines.append(f"    {mark} {name}：{check['detail']}")
        lines.append(LINE)
    return "\n".join(lines)


def render_paper(paper: dict, taxonomy: Taxonomy) -> str:
    summary = paper["summary"]
    lines = [HEAVY, f"GeoDoctor 诊断卷（{paper['student_id']}）", HEAVY]
    lines.append(
        f"策略：{paper['strategy']}｜{summary['questions']} 题｜{summary['total_score']:g} 分｜"
        f"预计 {summary['total_minutes']} 分钟"
    )
    lines.append(
        f"待补维度覆盖：{summary['weak_covered']}/{summary['weak_dimensions']}"
        f"（{summary['weak_coverage_rate']:.0%}）｜涉及模块：{'、'.join(taxonomy.module_names(summary['modules']))}"
    )
    lines.append(LINE)
    for index, item in enumerate(paper["items"], 1):
        lines.append(
            f"{index}. {item['question_id']}｜{item['title']}｜{item['score']:g}分"
            f"｜{item['minutes']}分钟｜难度 {item['difficulty']}"
        )
        lines.append(f"   模块：{'、'.join(item['module'])}｜设问：{item['type']}")
        lines.append(f"   {item['reason']}")
    return "\n".join(lines)


def render_graph_hint(path: str) -> str:
    return f"知识图谱已导出：{path}（可拖入 ECharts graph 或前端页面渲染）"
