# -*- coding: utf-8 -*-
"""作答诊断引擎。

不做“标准答案比对”，而是把学生作答拆成语义单元，逐条对位评分细则的采分点：
命中 → 给出证据句；半中 → 指出术语/逻辑缺口；遗漏 → 说明缺的是哪个维度。

诊断结论分四类：
1. 采分点级：hit / partial / miss（决定得分）
2. 审题级：设问类型、限定角度、情感倾向、模块错配（不计分但决定“为什么错”）
3. 表述级：术语不达标、逻辑断裂、照抄材料（影响上限）
4. 行动级：下一步练什么（喂给组卷与变式）
"""
from __future__ import annotations

import datetime as _dt
import re

from . import text as T
from .models import Diagnosis, PointResult, Question, RubricPoint
from .tagger import tag_question
from .taxonomy import Taxonomy

ASSIGN_THRESHOLD = 0.38
SECONDARY_THRESHOLD = 0.55
SECONDARY_SLACK = 0.30
SECONDARY_MAX = 2
# 满分必须同时命中术语（点上的 terms）；只沾关键词不算答对。
FULL_CREDIT = 0.90
PARTIAL_CREDIT = 0.70
MENTION_CREDIT = 0.45

MODULE_WORDS = {
    "M-AGRI": ["农业", "种植", "作物", "农产品", "耕地"],
    "M-IND": ["工业", "工厂", "制造", "产业园区"],
    "M-CITY": ["城市", "城镇", "卫星城", "主城"],
    "M-POP": ["人口", "迁移", "老龄化", "劳动力"],
    "M-TRANS": ["交通", "铁路", "公路", "港口", "桥隧"],
    "M-TOUR": ["旅游", "景区", "古村落", "民宿"],
    "M-REGION": ["区域", "产业转移", "协作", "一体化"],
    "M-ECO": ["生态", "环境", "盐碱化", "治理"],
}


def _credit_of(score: float, terms_hit: bool = False) -> float:
    """分数档位。

    设计依据：高考评分里"术语不达标"要扣分——提到方向但没说对，
    只能拿很少的分；必须同时命中学科术语才给满分。
    中间档按"覆盖了几个要素"分档，避免答到一半只拿零点几。
    """
    if score >= FULL_CREDIT and terms_hit:
        return 1.0      # 术语命中：满分
    if score >= 0.85:
        return 0.85     # 意思说全了，只是没用标准术语
    if score >= 0.70:
        return 0.6      # 同义表达：说对了，用词不标准
    if score >= 0.55:
        return 0.35     # 只提到关键词：沾边
    if score >= 0.45:
        return 0.2      # 语意接近但不成句
    return 0.0


def _status_of(credit: float) -> str:
    if credit >= 1.0:
        return "hit"
    if credit > 0:
        return "partial"
    return "miss"


def score_clause(
    clause: str, point: RubricPoint, penalize_negation: bool = True, penalty: float = 1.0
) -> dict:
    """单个语义单元 vs 单个采分点的证据打分。

    返回 best（0~1）、evidence（命中的词与方式）、terms_hit。
    penalty 用于“设问—作答”模态校验：措施题里的原因句不能按满分计。
    """
    clause_c = T.compact(clause)
    if not clause_c:
        return {"best": 0.0, "evidence": [], "terms_hit": [], "fuzzy": 0.0}

    evidence: list[dict] = []
    best = 0.0

    for kw in point.keywords:
        if not kw or not T.contains(clause, kw):
            continue
        negated = T.is_negated(clause, kw)
        strength = 0.60  # 只出现关键词不等于答对，最多落在“沾边”档
        if len(T.compact(kw)) == 1:
            strength = 0.45  # 单字关键词单独出现不足以证明命中
        if negated:
            strength = 0.30 if penalize_negation else 0.85
        best = max(best, strength)
        evidence.append(
            {"kind": "keyword", "term": kw, "negated": negated, "strength": round(strength, 2)}
        )

    for alias in point.aliases:
        if not alias or not T.contains(clause, alias):
            continue
        negated = T.is_negated(clause, alias)
        strength = 0.72 if not negated else 0.25
        if len(T.compact(alias)) == 1:
            strength = min(strength, 0.45)
        best = max(best, strength)
        evidence.append(
            {"kind": "alias", "term": alias, "negated": negated, "strength": round(strength, 2)}
        )

    terms_hit = T.find_terms(clause, point.terms)
    if terms_hit:
        best = max(best, 0.92)
        evidence.append({"kind": "term", "term": terms_hit[0], "negated": False, "strength": 0.92})

    # 一句话里命中两个以上关键词，说明要素写得比较全，不能停在“沾边”档
    kw_hits = [e for e in evidence if e["kind"] == "keyword" and not e["negated"]]
    if len(kw_hits) >= 2:
        best = max(best, 0.78)
        evidence.append(
            {"kind": "keyword_multi", "term": "+".join(e["term"] for e in kw_hits[:3]),
             "negated": False, "strength": 0.78}
        )

    # 采分点常由多个要素组成（“交通改善，缩短时空距离，降低成本”）：
    # 逐要素算覆盖率，答到两个要素以上不应判 0。
    elements = [
        re.sub(r"^答出", "", element).strip()
        for element in re.split(r"[，、；。]", point.statement)
    ]
    elements = [element for element in elements if len(T.compact(element)) >= 4]
    if len(elements) >= 3:
        covered = sum(1 for element in elements if T.dice(clause, element) >= 0.40)
        if covered >= 2:
            coverage_score = min(0.72, 0.45 + 0.09 * covered)
            best = max(best, coverage_score)
            evidence.append(
                {"kind": "element_coverage", "term": f"覆盖 {covered}/{len(elements)} 个要素",
                 "negated": False, "strength": round(coverage_score, 2)}
            )

    fuzzy = T.dice(clause, point.statement)
    fuzzy_score = 0.0
    if fuzzy >= 0.62:
        fuzzy_score = 0.75
    elif fuzzy >= 0.48:
        fuzzy_score = min(0.75, 0.55 + (fuzzy - 0.48) * 2.5)
    elif fuzzy >= 0.40:
        fuzzy_score = 0.45
    if fuzzy_score > best:
        best = fuzzy_score
        evidence.append(
            {"kind": "fuzzy", "term": f"语句相似度{fuzzy:.2f}", "negated": False,
             "strength": round(fuzzy_score, 2)}
        )

    return {
        "best": min(best * penalty, 1.0),
        "evidence": evidence,
        "terms_hit": terms_hit,
        "fuzzy": fuzzy,
    }


MEASURE_VERBS = (
    "推广", "完善", "制定", "设立", "建设", "发展", "调整", "合理", "加强", "实施",
    "建立", "采取", "禁止", "限制", "保护", "保留", "培育", "引进", "修建", "退耕",
    "防治", "监测", "立法", "宣传", "优化", "推进", "健全", "落实", "划定", "控制",
    "治理", "开发", "种植",
)


def infer_role(point: RubricPoint, qtype: str) -> str:
    """推断采分点在设问中的角色：条件/措施/影响。

    这是“同一维度、不同角色”的关键：措施题里的“排水”是手段，
    原因题里的“排水不畅”是条件，二者不能混为一谈。
    """
    statement = point.statement.strip()
    if qtype == "措施建议" and statement.startswith(MEASURE_VERBS):
        return "measure"
    if qtype in ("影响评价", "意义分析"):
        return "impact"
    return "condition"


POSITIVE_MARKERS = ("缓解", "改善", "促进", "带动", "优化", "提高", "扩大", "丰富")
NEGATIVE_MARKERS = ("占用", "压力", "不利", "污染", "加剧", "通勤", "成本", "下降", "衰退", "紧张")


def statement_polarity(statement: str) -> str:
    """采分点自身的利弊极性，用于识别“影响题只答一面”。"""
    if any(word in statement for word in POSITIVE_MARKERS):
        return "positive"
    if any(word in statement for word in NEGATIVE_MARKERS):
        return "negative"
    return "neutral"


def clause_polarity(clause: str) -> str:
    """句子自身的利弊倾向（只看明确标记词，模糊时返回 neutral）。"""
    pos = any(word in clause for word in POSITIVE_MARKERS)
    neg = any(word in clause for word in NEGATIVE_MARKERS)
    if pos and not neg:
        return "positive"
    if neg and not pos:
        return "negative"
    return "neutral"


class DiagnoseEngine:
    def __init__(self, taxonomy: Taxonomy):
        self.taxonomy = taxonomy

    # ---------- 主流程 ----------
    def run(self, question: Question, answer: str, student_id: str = "anonymous") -> Diagnosis:
        tags = tag_question(question, self.taxonomy)
        clauses = T.split_clauses(answer)
        if not clauses:
            clauses = [T.normalize(answer)[:60]] if T.normalize(answer) else []

        polarity = (question.constraints or {}).get("polarity") or tags["constraints"].get("polarity")
        penalize_negation = polarity in ("优势", "有利")
        qtype = question.type or tags.get("type", "")
        measure_lex = self.taxonomy.lexicon.get("measure", [])
        roles = {p.id: infer_role(p, qtype) for p in question.rubric}

        per_point: dict[str, list[dict]] = {p.id: [] for p in question.rubric}
        unassigned: list[str] = []

        for clause in clauses:
            has_measure = T.count_markers(clause, measure_lex) > 0
            scored = []
            for point in question.rubric:
                penalty = 1.0
                if qtype == "措施建议" and roles[point.id] == "measure" and not has_measure:
                    # 措施题里出现的是原因/条件句，不能按满分记措施采分点
                    penalty = 0.30
                scored.append((point, score_clause(clause, point, penalize_negation, penalty)))
            # 正面表述不能被判成“不利影响”的采分点
            clause_pol = clause_polarity(clause)
            if clause_pol == "positive":
                scored = [
                    (p, r) for p, r in scored
                    if statement_polarity(p.statement) != "negative"
                ]
            scored.sort(key=lambda item: item[1]["best"], reverse=True)
            best_point, best_result = scored[0] if scored else (None, {"best": 0.0})
            if best_point is None or best_result["best"] < ASSIGN_THRESHOLD:
                unassigned.append(clause)
                continue
            per_point[best_point.id].append(
                {"clause": clause, "score": best_result["best"], "evidence": best_result["evidence"],
                 "terms_hit": best_result["terms_hit"]}
            )
            # 一个语义单元可同时支撑多个采分点（如“地形起伏大、桥隧比高”）
            secondary = 0
            best_polarity = statement_polarity(best_point.statement)
            for point, result in scored[1:]:
                if secondary >= SECONDARY_MAX:
                    break
                # 利弊相反的采分点不能被同一句话同时支撑：
                # “增加就业”不能算作“占用耕地”的作答。
                if {best_polarity, statement_polarity(point.statement)} == {"positive", "negative"}:
                    continue
                if result["best"] >= SECONDARY_THRESHOLD and (
                    best_result["best"] - result["best"] <= SECONDARY_SLACK
                ):
                    per_point[point.id].append(
                        {"clause": clause, "score": result["best"] * 0.85,
                         "evidence": result["evidence"], "terms_hit": result["terms_hit"]}
                    )
                    secondary += 1

        results: list[PointResult] = []
        term_issues: list[dict] = []
        for point in question.rubric:
            entries = sorted(per_point[point.id], key=lambda e: e["score"], reverse=True)
            best_score = entries[0]["score"] if entries else 0.0
            best_terms = bool(entries[0]["terms_hit"]) if entries else False
            credit = _credit_of(best_score, best_terms)
            if credit > 0 and len(entries) > 1 and best_score >= 0.5:
                # 多个语义单元共同支撑可以升一点，但没命中术语仍然到不了满分
                credit = min(1.0 if best_terms else 0.5, credit + 0.1)
            evidence = [
                {"clause": e["clause"], "score": round(e["score"], 3), "terms": e["terms_hit"]}
                for e in entries[:2]
            ]
            results.append(
                PointResult(
                    point_id=point.id,
                    dimension=self.taxonomy.normalize_dimension(point.dimension),
                    weight=point.weight,
                    statement=point.statement,
                    credit=credit,
                    status=_status_of(credit),
                    evidence=evidence,
                    best_score=best_score,
                    role=roles[point.id],
                )
            )
            strong_keyword = any(
                ev.get("kind") in ("keyword", "term")
                and len(T.compact(str(ev.get("term", "")))) >= 2
                and not ev.get("negated")
                for entry in entries
                for ev in entry["evidence"]
            )
            if credit > 0 and not strong_keyword and not any(e["terms_hit"] for e in entries):
                expected = point.terms[0] if point.terms else "学科术语"
                term_issues.append(
                    {
                        "point_id": point.id,
                        "dimension": self.taxonomy.normalize_dimension(point.dimension),
                        "clause": entries[0]["clause"],
                        "expected_terms": point.terms[:3],
                        "suggestion": f"“{entries[0]['clause']}”意思接近，但未使用“{expected}”等术语",
                    }
                )

        earned = min(sum(p.weight * p.credit for p in results), question.total_score)
        misreads = self._detect_misreads(
            question, answer, clauses, results, unassigned, tags, polarity
        )
        logic_issues = self._detect_logic_issues(question, clauses, results)
        next_actions = self._next_actions(results, misreads, term_issues, self.taxonomy)

        return Diagnosis(
            question_id=question.id,
            student_id=student_id,
            tags=tags,
            earned=round(earned, 2),
            total=question.total_score,
            points=results,
            misreads=misreads,
            term_issues=term_issues,
            logic_issues=logic_issues,
            next_actions=next_actions,
            created_at=_dt.datetime.now().isoformat(timespec="seconds"),
            answer=answer,
        )

    # ---------- 选择题诊断 ----------
    def run_choice(
        self, question: Question, selected: str, student_id: str = "anonymous"
    ) -> Diagnosis:
        """选择题不是“采分点匹配”，而是选项级干扰项分析。"""
        selected = (selected or "").strip().upper()
        answer_key = question.answer_key.strip().upper()
        options = question.option_map()
        if selected not in options:
            raise ValueError(f"选项 {selected!r} 不在 A/B/C/D 中")
        if answer_key not in options:
            raise ValueError(f"{question.id} 未配置正确答案")

        correct = selected == answer_key
        tags = tag_question(question, self.taxonomy)
        points: list[PointResult] = []
        for point in question.scoring_points():
            points.append(
                PointResult(
                    point_id=point.id,
                    dimension=self.taxonomy.normalize_dimension(point.dimension),
                    weight=point.weight,
                    statement=point.statement,
                    credit=1.0 if correct else 0.0,
                    status="hit" if correct else "miss",
                    evidence=[],
                    best_score=1.0 if correct else 0.0,
                    role="choice",
                )
            )

        option_rows = []
        for option in question.options:
            key = str(option.get("key", "")).upper()
            option_rows.append(
                {
                    "key": key,
                    "text": str(option.get("text", "")),
                    "analysis": str(question.option_analysis.get(key, "")),
                    "is_correct": key == answer_key,
                    "is_selected": key == selected,
                }
            )

        selected_analysis = str(
            question.option_analysis.get(selected, "该选项与题干的主导条件不匹配。")
        )
        correct_analysis = str(
            question.option_analysis.get(answer_key, "正确项与题干条件一致。")
        )
        misreads: list[dict] = []
        if not correct:
            misreads.append(
                {
                    "code": "E8",
                    "name": self.taxonomy.error_name("E8"),
                    "detail": f"你选 {selected}：{selected_analysis}",
                    "evidence": str(options[selected].get("text", "")),
                    "advice": f"正确项 {answer_key}：{correct_analysis}",
                }
            )

        if correct:
            next_actions = [
                f"把正确判据用自己的话写一遍：{correct_analysis}",
                "再做一道同维度的变式或选择题，确认不是记住了选项。",
            ]
        else:
            next_actions = [
                f"重做时先圈出题干的主导条件，再比较 {selected} 与 {answer_key}。",
                f"干扰项拆解：{selected_analysis}",
                f"正确判据：{correct_analysis}",
            ]

        return Diagnosis(
            question_id=question.id,
            student_id=student_id,
            tags=tags,
            earned=question.total_score if correct else 0.0,
            total=question.total_score,
            points=points,
            misreads=misreads,
            term_issues=[],
            logic_issues=[],
            next_actions=next_actions,
            created_at=_dt.datetime.now().isoformat(timespec="seconds"),
            answer=selected,
            choice={
                "selected": selected,
                "correct_key": answer_key,
                "correct": correct,
                "options": option_rows,
            },
        )

    # ---------- 审题偏差 ----------
    def _detect_misreads(
        self,
        question: Question,
        answer: str,
        clauses: list[str],
        results: list[PointResult],
        unassigned: list[str],
        tags: dict,
        polarity: str | None,
    ) -> list[dict]:
        issues: list[dict] = []
        lex = self.taxonomy.lexicon
        measure_n = T.count_markers(answer, lex.get("measure", []))
        cause_n = T.count_markers(answer, lex.get("cause", []))
        pos_n = T.count_markers(answer, lex.get("positive", []))
        neg_n = T.count_markers(answer, lex.get("negative", []))
        qtype = question.type or tags.get("type", "")

        def add(code: str, detail: str, evidence: str = "", advice: str = "") -> None:
            if any(item["code"] == code and item["detail"] == detail for item in issues):
                return
            issues.append(
                {
                    "code": code,
                    "name": self.taxonomy.error_name(code),
                    "detail": detail,
                    "evidence": evidence,
                    "advice": advice,
                }
            )

        # 1) 设问类型错位
        if qtype == "措施建议" and cause_n >= 2 and measure_n < cause_n:
            add(
                "E1",
                "设问要求“提出措施”，作答却以原因分析为主",
                self._first_clause_with(answer, lex.get("cause", [])),
                "措施题要用“主体＋动作＋目的”的动宾结构，如“政府完善…以…”。",
            )
        if qtype == "原因分析" and measure_n >= 2 and cause_n <= 1:
            add(
                "E1",
                "设问要求“分析原因”，作答却写成措施建议",
                self._first_clause_with(answer, lex.get("measure", [])),
                "原因题要回答“为什么”，不要提前进入“怎么办”。",
            )
        # 2) 影响评价只答一面
        missed_negative = any(
            statement_polarity(p.statement) == "negative" for p in results if p.status == "miss"
        )
        hit_negative = any(
            statement_polarity(p.statement) == "negative" for p in results if p.status != "miss"
        )
        if qtype in ("影响评价", "意义分析") and pos_n >= 1 and missed_negative and not hit_negative:
            add(
                "E1",
                "影响评价只答有利影响，遗漏不利影响",
                self._first_clause_with(answer, lex.get("positive", [])),
                "影响题先分“有利/不利”，再分“经济/社会/生态”，两面都要落笔。",
            )

        # 2b) 措施题完全没有措施类采分点（常见于把“原因”当“措施”）
        measure_points = [p for p in results if p.role == "measure"]
        if (
            qtype == "措施建议"
            and measure_points
            and all(p.status == "miss" for p in measure_points)
            and not any("措施" in item["detail"] for item in issues)
        ):
            add(
                "E1",
                "设问要求提出措施，但未命中任何措施类采分点",
                clauses[0] if clauses else "",
                "措施题要用“主体＋动作＋目的”的动宾结构；原因分析只完成了一半。",
            )
        if polarity == "不利" and pos_n > neg_n:
            add(
                "E1",
                "设问指向不利影响，作答却以有利表述为主",
                self._first_clause_with(answer, lex.get("positive", [])),
                "圈出设问中的“不利/危害/问题”等限定词。",
            )

        # 3) 限定角度
        angle = (question.constraints or {}).get("angle") or []
        if angle:
            angle = [self.taxonomy.normalize_dimension(a) for a in angle]
            hit_dims = {p.dimension for p in results if p.status != "miss"}
            if not (hit_dims & set(angle)):
                add(
                    "E1",
                    f"设问限定从“{'、'.join(angle)}”角度作答，作答未进入该角度",
                    clauses[0] if clauses else "",
                    "先把设问限定词抄在草稿上，每个要点都要回扣该角度。",
                )

        # 4) 要素模块偏移（用别的模块的维度回答本题）
        question_modules = set(question.modules)
        for clause in unassigned:
            best = self._best_external_dimension(clause, question)
            if best and best["score"] >= 0.55:
                module_ids = set(best["module_ids"])
                if module_ids and not (module_ids & question_modules):
                    add(
                        "E4",
                        f"用“{self.taxonomy.module_name(sorted(module_ids)[0])}”模块的"
                        f"“{best['code']}”维度回答本题",
                        clause,
                        "先判断题目属于哪个要素模块，再调用该模块的区位/影响/措施模板。",
                    )
                    break

        # 5) 完全没有有效采分表述
        if results and all(p.status == "miss" for p in results) and clauses:
            add(
                "E1",
                "未形成有效采分表述，作答与评分细则无对位",
                clauses[0],
                "先复述设问、圈出主体与限定词，再按维度分点作答。",
            )

        # 6) 照抄材料
        copied = [
            clause
            for clause in clauses
            if T.dice(clause, question.material) >= 0.5
            and not any(clause == e["clause"] for p in results for e in p.evidence)
        ]
        if copied:
            add(
                "E6",
                f"{len(copied)} 处表述与材料高度重合，未转化为地理结论",
                copied[0],
                "材料只是情境，采分要靠“材料事实→地理术语→结论”的转译。",
            )

        return issues

    # ---------- 表述问题 ----------
    def _detect_logic_issues(
        self, question: Question, clauses: list[str], results: list[PointResult]
    ) -> list[dict]:
        issues: list[dict] = []
        connectives = self.taxonomy.lexicon.get("logic_connectives", [])
        hit_clauses = [e["clause"] for p in results if p.status != "miss" for e in p.evidence]
        if len(hit_clauses) >= 2 and not any(T.has_logic(c, connectives) for c in hit_clauses):
            issues.append(
                {
                    "code": "E5",
                    "name": self.taxonomy.error_name("E5"),
                    "detail": "采分表述以名词罗列为主，缺少“条件→影响”的逻辑连接",
                    "evidence": hit_clauses[0],
                    "advice": "每个要点补一个“有利于/便于/从而”，把要素落到影响上。",
                }
            )
        return issues

    # ---------- 下一步 ----------
    def _next_actions(
        self, results: list[PointResult], misreads: list[dict], term_issues: list[dict],
        taxonomy: Taxonomy,
    ) -> list[str]:
        actions: list[str] = []
        misses = sorted(
            [p for p in results if p.status == "miss"], key=lambda p: p.weight, reverse=True
        )
        for point in misses[:2]:
            role_hint = {
                "measure": "写成“主体＋动作＋目的”的措施句",
                "impact": "分有利/不利两面落笔",
            }.get(point.role, "按“条件→影响”链条展开")
            actions.append(
                f"补强「{point.dimension}」（本题 {point.weight:g} 分）：{point.statement}；{role_hint}"
            )
        if any(item["code"] in ("E1", "E4") for item in misreads):
            actions.append("做一次设问拆解训练：圈动词、圈限定词、圈主体，再列作答维度。")
        if len(term_issues) >= 2:
            actions.append("术语升级：把口语表述改写为学科术语，每个采分点至少 1 个术语。")
        if not actions:
            actions.append("本题采分维度已覆盖，建议做同维度变式题验证迁移。")
        return actions

    # ---------- 辅助 ----------
    def _best_external_dimension(self, clause: str, question: Question) -> dict | None:
        own = {self.taxonomy.normalize_dimension(d) for d in question.dimension_codes}
        best: dict | None = None
        for exemplar in self.taxonomy.exemplars():
            if exemplar["code"] in own:
                continue
            pseudo = RubricPoint(
                id=exemplar["id"],
                dimension=exemplar["code"],
                weight=0,
                statement=exemplar["code"] + "".join(exemplar["keywords"][:3]),
                keywords=exemplar["keywords"],
                aliases=exemplar["aliases"],
                terms=exemplar["terms"],
            )
            result = score_clause(clause, pseudo, penalize_negation=False)
            if result["best"] <= 0:
                continue
            candidate = {
                "code": exemplar["code"],
                "module_ids": exemplar["module_ids"],
                "score": result["best"],
            }
            if best is None or candidate["score"] > best["score"]:
                best = candidate
        return best

    @staticmethod
    def _first_clause_with(answer: str, markers: list[str]) -> str:
        for clause in T.split_clauses(answer):
            if T.count_markers(clause, markers):
                return clause
        return ""


def diagnose(
    question: Question, answer: str, taxonomy: Taxonomy, student_id: str = "anonymous"
) -> Diagnosis:
    return DiagnoseEngine(taxonomy).run(question, answer, student_id)
