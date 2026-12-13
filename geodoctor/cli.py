# -*- coding: utf-8 -*-
"""GeoDoctor 命令行入口。

既给人用（终端报告），也给 Skill / 工作流用（--json 输出结构化结果）。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .config import DB_PATH, QUESTIONS_PATH, TAXONOMY_PATH
from .diagnose import DiagnoseEngine
from .llm import client_or_none
from .mastery import MasteryTracker
from .models import Question
from .paper import PaperAssembler
from .report import (
    render_diagnosis,
    render_graph_hint,
    render_mastery,
    render_paper,
    render_similar,
    render_tags,
    render_variants,
)
from .samples import DEMO_ANSWERS
from .similar import QuestionIndex
from .store import Store
from .tagger import tag_question
from .taxonomy import Taxonomy
from .variant import VariantGenerator


def _ensure_utf8() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass


def _context(args) -> tuple[Taxonomy, Store, list[Question]]:
    taxonomy = Taxonomy.load(TAXONOMY_PATH)
    store = Store(args.db or DB_PATH)
    payload = json.loads(Path(QUESTIONS_PATH).read_text(encoding="utf-8"))
    questions = [Question.from_dict(item) for item in payload["questions"]]
    store.seed(questions)
    return taxonomy, store, questions


def _find(questions: list[Question], question_id: str) -> Question:
    for question in questions:
        if question.id == question_id:
            return question
    raise SystemExit(f"未找到题目：{question_id}（可用 list 查看题库）")


def cmd_init(args) -> None:
    taxonomy, store, questions = _context(args)
    problems: list[str] = []
    for question in questions:
        problems.extend(taxonomy.validate_question(question))
    print(f"GeoDoctor {__version__}")
    print(f"标签体系：{len(taxonomy.modules)} 模块 / {len(taxonomy.dimensions)} 采分维度 / "
          f"{len(taxonomy.question_types)} 设问类型 / {len(taxonomy.error_types)} 失分类型")
    print(f"题库：{len(questions)} 题，共 {sum(q.total_score for q in questions):g} 分")
    print(f"数据库：{store.path}")
    if problems:
        print("\n校验问题：")
        for problem in problems:
            print(f"  - {problem}")
    else:
        print("校验：通过（模块、维度、分值合计一致）")


def cmd_list(args) -> None:
    taxonomy, store, questions = _context(args)
    print(f"{'题号':<14}{'模块':<10}{'设问':<8}{'难度':<4}{'分值':<4}标题")
    for question in questions:
        if args.module and args.module not in question.modules:
            continue
        print(
            f"{question.id:<14}{taxonomy.module_names(question.modules)[0]:<10}"
            f"{question.type:<8}{question.difficulty:<4}{question.total_score:<4g}{question.title}"
        )


def cmd_tags(args) -> None:
    taxonomy, _, questions = _context(args)
    question = _find(questions, args.qid)
    tags = tag_question(question, taxonomy)
    if args.json:
        print(json.dumps(tags, ensure_ascii=False, indent=2))
        return
    print(render_tags(tags, taxonomy))
    print("采分维度：" + "、".join(tags["dimensions"]))
    for warning in tags.get("warnings", []):
        print(f"⚠ {warning}")


def cmd_diagnose(args) -> None:
    taxonomy, store, questions = _context(args)
    question = _find(questions, args.qid)
    if args.file:
        answer = Path(args.file).read_text(encoding="utf-8")
    else:
        answer = args.answer or ""
    if not answer.strip():
        raise SystemExit("请通过 --answer 或 --file 提供学生作答")

    engine = DiagnoseEngine(taxonomy)
    diagnosis = engine.run(question, answer, student_id=args.student)
    updates = []
    if not args.no_save:
        store.add_attempt(diagnosis)
        updates = MasteryTracker(store).update(diagnosis, question)

    if args.json:
        payload = diagnosis.to_dict()
        payload["mastery_updates"] = updates
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return
    print(render_diagnosis(diagnosis, question, taxonomy))
    if updates:
        print("\n【掌握度变化】")
        for item in updates:
            arrow = "↑" if item["delta"] > 0 else ("↓" if item["delta"] < 0 else "→")
            print(f"  {item['dimension']}：{arrow} {item['delta']:+.1f}（累计 {item['attempts']} 次作答）")


def cmd_similar(args) -> None:
    taxonomy, _, questions = _context(args)
    index = QuestionIndex(questions, taxonomy)
    if args.qid:
        question = _find(questions, args.qid)
        hits = index.search(question=question, k=args.n)
        query = question.id
    else:
        hits = index.search(text=args.text or "", k=args.n)
        query = (args.text or "")[:26] + ("…" if len(args.text or "") > 26 else "")
    if args.json:
        payload = {
            "query": query,
            "hits": [
                {key: value for key, value in hit.items() if key != "question"}
                | {"question": hit["question"].to_dict()}
                for hit in hits
            ],
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return
    print(render_similar(hits, taxonomy, query))


def cmd_variant(args) -> None:
    taxonomy, store, questions = _context(args)
    question = _find(questions, args.qid)
    llm = client_or_none() if args.llm else None
    generator = VariantGenerator(taxonomy, llm)
    variants = generator.generate(question, n=args.n, use_llm=bool(llm))
    store.save_variants(question.id, variants)
    if args.json:
        print(json.dumps(variants, ensure_ascii=False, indent=2))
        return
    print(render_variants(variants))


def cmd_paper(args) -> None:
    taxonomy, store, questions = _context(args)
    paper = PaperAssembler(taxonomy, store).assemble(
        args.student, n=args.n, minutes=args.minutes
    )
    paper_id = store.save_paper(paper)
    if args.json:
        print(json.dumps(paper, ensure_ascii=False, indent=2))
        return
    print(render_paper(paper, taxonomy))
    print(f"\n试卷已保存：{paper_id}")


def cmd_mastery(args) -> None:
    taxonomy, store, _ = _context(args)
    tracker = MasteryTracker(store)
    snapshot = tracker.snapshot(args.student)
    if args.json:
        print(json.dumps(
            {
                "student": args.student,
                "stats": store.student_stats(args.student),
                "dimensions": snapshot,
                "modules": tracker.module_snapshot(args.student, taxonomy),
            },
            ensure_ascii=False,
            indent=2,
        ))
        return
    stats = store.student_stats(args.student)
    print(render_mastery(snapshot, taxonomy, args.student))
    if stats["attempts"]:
        print(f"\n累计：{stats['attempts']} 次作答，{stats['earned']:g}/{stats['total']:g} 分（{stats['rate']:.0%}）")
    modules = tracker.module_snapshot(args.student, taxonomy)
    tested = [m for m in modules if m["mastery"] is not None]
    if tested:
        print("模块掌握度：" + "｜".join(f"{m['module']} {m['mastery']:.0%}" for m in tested))


def cmd_graph(args) -> None:
    taxonomy, store, _ = _context(args)
    graph = MasteryTracker(store).graph(args.student, taxonomy)
    out = Path(args.out)
    out.write_text(json.dumps(graph, ensure_ascii=False, indent=2), encoding="utf-8")
    print(render_graph_hint(str(out)))


def cmd_web(args) -> None:
    from .web import run_server

    run_server(args.host, args.port, args.db or DB_PATH, args.open)


def cmd_demo(args) -> None:
    taxonomy, store, questions = _context(args)
    student = args.student
    if not args.keep:
        store.reset_student(student)
    engine = DiagnoseEngine(taxonomy)
    tracker = MasteryTracker(store)

    print("═" * 62)
    print("GeoDoctor 端到端演示：识题 → 诊断 → 变式 → 组卷 → 掌握度")
    print("═" * 62)
    for question_id, answer in DEMO_ANSWERS:
        question = _find(questions, question_id)
        diagnosis = engine.run(question, answer, student_id=student)
        store.add_attempt(diagnosis)
        tracker.update(diagnosis, question)
        print()
        print(render_diagnosis(diagnosis, question, taxonomy))

    print()
    print(render_mastery(tracker.snapshot(student), taxonomy, student))
    print()
    paper = PaperAssembler(taxonomy, store).assemble(student, n=args.n, minutes=args.minutes)
    store.save_paper(paper)
    print(render_paper(paper, taxonomy))
    print()
    similar = QuestionIndex(questions, taxonomy).search(
        question=_find(questions, "Q-AG-001"), k=3
    )
    print(render_similar(similar, taxonomy, "Q-AG-001"))
    print()
    variants = VariantGenerator(taxonomy).generate(_find(questions, "Q-AG-001"), n=2)
    store.save_variants("Q-AG-001", variants)
    print(render_variants(variants))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="geodoctor",
        description="GeoDoctor：高中人文地理综合题备考诊断与训练闭环",
    )
    parser.add_argument("--db", default=None, help="SQLite 路径（默认 data/geodoctor.db）")
    parser.add_argument("--version", action="version", version=f"GeoDoctor {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("init", help="初始化并校验题库").set_defaults(func=cmd_init)

    p_list = sub.add_parser("list", help="列出题库")
    p_list.add_argument("--module", default=None, help="按模块 ID 过滤，如 M-AGRI")
    p_list.set_defaults(func=cmd_list)

    p_tags = sub.add_parser("tags", help="查看题目的三层标签")
    p_tags.add_argument("--qid", required=True)
    p_tags.add_argument("--json", action="store_true")
    p_tags.set_defaults(func=cmd_tags)

    p_diag = sub.add_parser("diagnose", help="诊断学生作答")
    p_diag.add_argument("--qid", required=True)
    p_diag.add_argument("--answer", default="")
    p_diag.add_argument("--file", default=None)
    p_diag.add_argument("--student", default="anonymous")
    p_diag.add_argument("--json", action="store_true")
    p_diag.add_argument("--no-save", action="store_true", help="只诊断，不写台账/不更新掌握度")
    p_diag.set_defaults(func=cmd_diagnose)

    p_sim = sub.add_parser("similar", help="检索采分结构相近的题")
    group = p_sim.add_mutually_exclusive_group(required=True)
    group.add_argument("--qid", help="以题库中的题为查询")
    group.add_argument("--text", help="以一段题目/描述为查询")
    p_sim.add_argument("-n", type=int, default=5)
    p_sim.add_argument("--json", action="store_true")
    p_sim.set_defaults(func=cmd_similar)

    p_var = sub.add_parser("variant", help="生成同维度变式")
    p_var.add_argument("--qid", required=True)
    p_var.add_argument("-n", type=int, default=3)
    p_var.add_argument("--llm", action="store_true", help="有 API Key 时用 LLM 改写情境")
    p_var.add_argument("--json", action="store_true")
    p_var.set_defaults(func=cmd_variant)

    p_paper = sub.add_parser("paper", help="按薄弱维度贪心组卷")
    p_paper.add_argument("--student", default="anonymous")
    p_paper.add_argument("-n", type=int, default=6)
    p_paper.add_argument("--minutes", type=int, default=45)
    p_paper.add_argument("--json", action="store_true")
    p_paper.set_defaults(func=cmd_paper)

    p_mastery = sub.add_parser("mastery", help="查看掌握度画像")
    p_mastery.add_argument("--student", default="anonymous")
    p_mastery.add_argument("--json", action="store_true")
    p_mastery.set_defaults(func=cmd_mastery)

    p_graph = sub.add_parser("graph", help="导出知识图谱 JSON")
    p_graph.add_argument("--student", default="anonymous")
    p_graph.add_argument("--out", default="data/graph.json")
    p_graph.set_defaults(func=cmd_graph)

    p_web = sub.add_parser("web", help="启动本地 Web 演示")
    p_web.add_argument("--host", default="127.0.0.1")
    p_web.add_argument("--port", type=int, default=8765)
    p_web.add_argument("--open", action="store_true", help="启动后自动打开浏览器")
    p_web.set_defaults(func=cmd_web)

    p_demo = sub.add_parser("demo", help="端到端演示")
    p_demo.add_argument("--student", default="demo")
    p_demo.add_argument("-n", type=int, default=6)
    p_demo.add_argument("--minutes", type=int, default=45)
    p_demo.add_argument("--keep", action="store_true", help="保留该学生历史记录")
    p_demo.set_defaults(func=cmd_demo)
    return parser


def main(argv: list[str] | None = None) -> int:
    _ensure_utf8()
    parser = build_parser()
    args = parser.parse_args(argv)
    args.func(args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
