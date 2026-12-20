# -*- coding: utf-8 -*-
"""GeoDoctor 回归测试：跑 `python -m unittest discover -s tests -v`。"""
from __future__ import annotations

import io
import json
import shutil
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from geodoctor import cli
from geodoctor.config import QUESTIONS_PATH, TAXONOMY_PATH
from geodoctor.diagnose import DiagnoseEngine
from geodoctor.mastery import MasteryTracker, effective_theta, theta_to_mastery
from geodoctor.models import Question
from geodoctor.ocr import normalize_ocr_text
from geodoctor.paper import PaperAssembler
from geodoctor.similar import QuestionIndex
from geodoctor.store import Store
from geodoctor.tagger import tag_question
from geodoctor.taxonomy import Taxonomy
from geodoctor.text import split_clauses
from geodoctor.variant import VariantGenerator

DEMO_ANSWERS = {
    "Q-AG-001": "①这里天气热、雨水多，适合咖啡生长；②山多坡地，不积水；③红土呈酸性，适合种咖啡。",
    "Q-CITY-001": "卫星城可以把人和工厂搬出去，缓解主城的交通拥堵和房价，还能带动郊区发展，让城市变成多中心。",
    "Q-TRANS-001": "①山高谷深，桥隧比高；②喀斯特地貌，地质条件复杂，地基不稳；③雨季长，有效施工期短；"
    "④修好后交通便利，物流成本降低，还能带动旅游发展。",
    "Q-ECO-001": "因为这里气候干旱、蒸发旺盛，大水漫灌，土壤含盐量高，排水也不畅。",
}


def load_questions() -> list[Question]:
    payload = json.loads(Path(QUESTIONS_PATH).read_text(encoding="utf-8"))
    return [Question.from_dict(item) for item in payload["questions"]]


class GeoDoctorTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.taxonomy = Taxonomy.load(TAXONOMY_PATH)
        cls.questions = {q.id: q for q in load_questions()}
        cls.tmp_dir = Path(__file__).resolve().parent / "_tmp"
        shutil.rmtree(cls.tmp_dir, ignore_errors=True)
        cls.tmp_dir.mkdir(parents=True, exist_ok=True)
        cls.store = Store(cls.tmp_dir / "test.db")
        cls.store.seed(list(cls.questions.values()))
        cls.engine = DiagnoseEngine(cls.taxonomy)
        cls.tracker = MasteryTracker(cls.store)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.store.close()
        shutil.rmtree(cls.tmp_dir, ignore_errors=True)

    # ---------- 标签体系 ----------
    def test_question_bank_is_valid(self) -> None:
        problems = []
        for question in self.questions.values():
            problems.extend(self.taxonomy.validate_question(question))
        self.assertEqual(problems, [], f"题库校验失败：{problems}")

    def test_split_clauses_strips_numbering(self) -> None:
        clauses = split_clauses("①天气热，雨水多；②山多坡地；③红土呈酸性。")
        self.assertEqual(len(clauses), 3)
        for clause in clauses:
            self.assertFalse(clause[0].isdigit(), clause)

    def test_ocr_text_normalization(self) -> None:
        text = "某 山 区 县 在 海 拔 800 一 1200 米\nA. 海 拔 高 ， 热 量 充 足"
        normalized = normalize_ocr_text(text)
        self.assertIn("某山区县在海拔 800—1200 米", normalized)
        self.assertIn("A. 海拔高，热量充足", normalized)

    def test_tags_dimensions_are_unique(self) -> None:
        tags = tag_question(self.questions["Q-ECO-001"], self.taxonomy)
        self.assertEqual(len(tags["dimensions"]), len(set(tags["dimensions"])))
        self.assertEqual(tags["dimension_count"], len(tags["dimensions"]))
        self.assertGreater(tags["point_count"], tags["dimension_count"])

    # ---------- 诊断 ----------
    def test_diagnosis_hits_and_misses(self) -> None:
        question = self.questions["Q-AG-001"]
        diagnosis = self.engine.run(question, DEMO_ANSWERS["Q-AG-001"], "t1")
        # 口语化但方向正确的作答：拿部分分（术语不达标扣分），不是满分
        self.assertAlmostEqual(diagnosis.earned, 3.60, places=2)
        dimensions = {p.dimension: p.status for p in diagnosis.points}
        self.assertEqual(dimensions["社科-市场"], "miss")
        self.assertEqual(dimensions["社科-交通"], "miss")
        self.assertNotEqual(dimensions["自然-气候"], "miss")
        self.assertGreaterEqual(len(diagnosis.term_issues), 1)
        self.assertTrue(all(p.evidence for p in diagnosis.points if p.status != "miss"))

    def test_impact_one_sided_is_flagged(self) -> None:
        question = self.questions["Q-CITY-001"]
        diagnosis = self.engine.run(question, DEMO_ANSWERS["Q-CITY-001"], "t1")
        details = "".join(item["detail"] for item in diagnosis.misreads)
        self.assertIn("只答有利", details)
        # 3.8：改动后“缓解交通拥堵和房价”这类正面句按要素覆盖率给 0.6 档，
        # 但仍明显低于满分，且“只答一面”的提示不变。
        self.assertAlmostEqual(diagnosis.earned, 3.80, places=2)

    def test_measure_question_without_measures(self) -> None:
        question = self.questions["Q-ECO-001"]
        diagnosis = self.engine.run(question, DEMO_ANSWERS["Q-ECO-001"], "t1")
        details = "".join(item["detail"] for item in diagnosis.misreads)
        self.assertIn("未命中任何措施", details)
        self.assertAlmostEqual(diagnosis.earned, 2.65, places=2)
        measure_points = [p for p in diagnosis.points if p.role == "measure"]
        self.assertTrue(measure_points)
        self.assertTrue(all(p.status == "miss" for p in measure_points))

    # ---------- 变式 ----------
    def test_all_variants_pass_validation(self) -> None:
        generator = VariantGenerator(self.taxonomy)
        for question in self.questions.values():
            if question.kind == "choice" or not question.variant_spec:
                continue
            variants = generator.generate(question, n=3)
            self.assertEqual(len(variants), 3)
            for variant in variants:
                self.assertTrue(
                    variant["validation"]["passed"],
                    f"{variant['id']} 校验失败：{variant['validation']['checks']}",
                )
                self.assertEqual(variant["rubric"][0]["dimension"], question.rubric[0].dimension)
                self.assertNotIn("材料：材料", variant["material"])

    def test_choice_diagnosis(self) -> None:
        question = self.questions["Q-CHOICE-AG-001"]
        wrong = self.engine.run_choice(question, "A", "t-choice")
        self.assertEqual(wrong.earned, 0)
        self.assertFalse(wrong.choice["correct"])
        self.assertEqual(wrong.choice["correct_key"], "B")
        self.assertEqual(wrong.misreads[0]["code"], "E8")
        right = self.engine.run_choice(question, "B", "t-choice")
        self.assertEqual(right.earned, question.total_score)
        self.assertTrue(right.choice["correct"])

    def test_validator_rejects_tampered_variant(self) -> None:
        question = self.questions["Q-AG-001"]
        variant = VariantGenerator(self.taxonomy).generate(question, n=1)[0]
        variant["rubric"][0]["dimension"] = "社科-市场"
        result = VariantGenerator(self.taxonomy).validate(question, variant)
        self.assertFalse(result["passed"])
        self.assertFalse(result["checks"]["dimensions_equal"]["passed"])

    # ---------- 同类题检索 ----------
    def test_similar_by_question_prefers_same_type(self) -> None:
        index = QuestionIndex(list(self.questions.values()), self.taxonomy)
        hits = index.search(question=self.questions["Q-AG-001"], k=3)
        self.assertTrue(hits)
        self.assertNotEqual(hits[0]["question"].id, "Q-AG-001")
        self.assertEqual(hits[0]["question"].type, "区位分析")
        self.assertIn("社科-市场", hits[0]["shared_dimensions"])
        self.assertTrue(hits[0]["reasons"])

    def test_similar_by_text_finds_agriculture(self) -> None:
        index = QuestionIndex(list(self.questions.values()), self.taxonomy)
        hits = index.search(text="某地发展咖啡种植的区位优势，产品销往大城市", k=3)
        self.assertEqual(hits[0]["question"].id, "Q-AG-001")

    # ---------- 掌握度 ----------
    def test_mastery_updates_and_decays(self) -> None:
        student = "t-mastery"
        question = self.questions["Q-AG-001"]
        diagnosis = self.engine.run(question, DEMO_ANSWERS["Q-AG-001"], student)
        self.tracker.update(diagnosis, question)
        snapshot = {row["dimension"]: row for row in self.tracker.snapshot(student)}
        self.assertIn("自然-气候", snapshot)
        self.assertGreater(snapshot["自然-气候"]["mastery"], 0.5)
        self.assertLess(snapshot["社科-市场"]["mastery"], 0.5)
        self.assertLess(effective_theta(1200, "2020-01-01T00:00:00"), 1200)
        self.assertGreater(theta_to_mastery(1100), theta_to_mastery(1000))

    # ---------- 组卷 ----------
    def test_greedy_paper_constraints(self) -> None:
        student = "t-paper"
        for question_id, answer in DEMO_ANSWERS.items():
            question = self.questions[question_id]
            diagnosis = self.engine.run(question, answer, student)
            self.store.add_attempt(diagnosis)
            self.tracker.update(diagnosis, question)
        paper = PaperAssembler(self.taxonomy, self.store).assemble(student, n=6, minutes=45)
        self.assertEqual(paper["summary"]["questions"], 6)
        self.assertEqual(len({item["question_id"] for item in paper["items"]}), 6)
        modules = [m for item in paper["items"] for m in item["module"]]
        self.assertTrue(all(modules.count(m) <= 2 for m in set(modules)))
        types = [item["type"] for item in paper["items"]]
        self.assertTrue(all(types.count(t) <= 2 for t in set(types)))
        self.assertLessEqual(paper["summary"]["total_minutes"], 54)
        self.assertGreater(paper["summary"]["weak_covered"], 0)

    # ---------- Web 演示层 ----------
    def test_web_app_endpoints(self) -> None:
        from geodoctor.web import App

        app = App(self.tmp_dir / "web.db")
        try:
            public = app.questions_payload()["questions"]
            # 题库会持续扩充，这里只校验“健康检查与题库数量一致”，不写死题数
            self.assertEqual(app.health()["questions"], len(public))
            self.assertGreaterEqual(len(public), 11)
            self.assertNotIn("model_answer", public[0])
            self.assertIn("choice", {q["kind"] for q in public})
            self.assertIn("region", public[0])

            data = app.diagnose(
                {"qid": "Q-AG-001", "answer": DEMO_ANSWERS["Q-AG-001"], "student": "t-web"}
            )
            self.assertAlmostEqual(data["diagnosis"]["earned"], 3.60, places=2)
            self.assertIn("model_answer", data)

            similar = app.similar({"qid": "Q-AG-001", "n": 3})
            self.assertEqual(len(similar["hits"]), 3)
            self.assertEqual(similar["hits"][0]["question"]["type"], "区位分析")

            text_hits = app.similar({"text": "某地发展咖啡种植的区位优势", "n": 2})
            self.assertEqual(text_hits["hits"][0]["question"]["id"], "Q-AG-001")

            variants = app.variant({"qid": "Q-AG-001", "n": 2, "llm": False})
            self.assertEqual(len(variants["variants"]), 2)
            self.assertTrue(variants["variants"][0]["validation"]["passed"])
            self.assertNotIn("rubric", variants["variants"][0])

            paper = app.paper({"student": "t-web", "n": 4})
            self.assertEqual(paper["paper"]["summary"]["questions"], 4)

            mastery = app.mastery("t-web")
            self.assertEqual(mastery["student"], "t-web")
            self.assertGreater(len(mastery["dimensions"]), 0)

            choice = app.diagnose(
                {"qid": "Q-CHOICE-AG-001", "choice": "B", "student": "t-web"}
            )
            self.assertEqual(choice["diagnosis"]["earned"], 2)
            self.assertTrue(choice["choice"]["correct"])
            history = app.history("t-web")
            self.assertTrue(any(item["kind"] == "choice" for item in history["items"]))

            paper_diag = app.paper_diagnose(
                {
                    "question_text": "某山区县在海拔800—1200米发展高山蔬菜，产品主要在夏季供应长三角城市。该地发展高山蔬菜的主要区位优势是（　）",
                    "answer": "B",
                    "student": "t-web",
                }
            )
            self.assertEqual(paper_diag["match"]["mode"], "bank")
            self.assertTrue(paper_diag["choice"]["correct"])
        finally:
            app.store.close()

    # ---------- 持久化与 CLI ----------
    def test_store_roundtrip_and_cli_json(self) -> None:
        student = "t-cli"
        output = io.StringIO()
        with redirect_stdout(output):
            code = cli.main(
                [
                    "--db",
                    str(self.tmp_dir / "cli.db"),
                    "diagnose",
                    "--qid",
                    "Q-AG-001",
                    "--answer",
                    DEMO_ANSWERS["Q-AG-001"],
                    "--student",
                    student,
                    "--json",
                ]
            )
        self.assertEqual(code, 0)
        payload = json.loads(output.getvalue())
        self.assertEqual(payload["question_id"], "Q-AG-001")
        self.assertEqual(payload["tags"]["type"], "区位分析")
        self.assertTrue(payload["mastery_updates"])

        db = Store(self.tmp_dir / "cli.db")
        stats = db.student_stats(student)
        self.assertEqual(stats["attempts"], 1)
        self.assertIsNotNone(db.get_question("Q-AG-001"))
        db.close()


if __name__ == "__main__":
    unittest.main()
