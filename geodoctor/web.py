# -*- coding: utf-8 -*-
"""本地 Web 演示入口：学生贴题 → 作答 → 诊断 → 同类题/变式/组卷 → 掌握度。

不是新引擎，只是把已有 Skill API 包装成一个可演示、可操作的前端。
启动：
    python -m geodoctor web --port 8765
"""
from __future__ import annotations

import argparse
import json
import mimetypes
import re
import threading
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import __version__
from . import casegen
from .config import DB_PATH, GENERATED_PATH, QUESTIONS_PATH, TAXONOMY_PATH
from .diagnose import DiagnoseEngine
from .llm import LLMClient, LLMError
from .mastery import MasteryTracker
from .models import Question, RubricPoint
from .ocr import OcrError, decode_data_url, ocr_with_windows
from .paper import PaperAssembler
from .samples import SAMPLE_ANSWERS
from .similar import QuestionIndex
from .store import Store
from .taxonomy import Taxonomy
from .variant import VariantGenerator

ASSETS = Path(__file__).resolve().parent / "web_assets"
MAX_BODY = 8_000_000


def _split_answer_by_parts(answer: str, count: int) -> list[str]:
    """把学生作答按（1）（2）… 切开；找不到标记就把整段给第一小问。"""
    text = (answer or "").strip()
    if count <= 1 or not text:
        return [text] * max(count, 1)
    marks = list(re.finditer(r"[（(]\s*([1-9])\s*[）)]", text))
    if len(marks) < 2:
        marks = list(re.finditer(r"(?:^|\n)\s*第?\s*([1-9])\s*[题问.．、]", text))
    if len(marks) < 2:
        return [text] + [""] * (count - 1)

    segments = [""] * count
    for i, match in enumerate(marks):
        start = match.start()
        end = marks[i + 1].start() if i + 1 < len(marks) else len(text)
        num = int(match.group(1)) - 1
        if 0 <= num < count:
            segments[num] = text[start:end].strip()
    # 标记前面的内容并入第一问
    if marks and marks[0].start() > 0:
        head = text[: marks[0].start()].strip()
        if head and not segments[0]:
            segments[0] = head
    return segments


def _load_questions() -> list[Question]:
    """真题 + AI 生成题分开读，用 origin 区分，绝不混写同一个文件。"""
    items: list[Question] = []
    payload = json.loads(Path(QUESTIONS_PATH).read_text(encoding="utf-8"))
    for item in payload.get("questions", []):
        item = dict(item)
        item.setdefault("origin", "exam")
        items.append(Question.from_dict(item))
    if Path(GENERATED_PATH).is_file():
        try:
            extra = json.loads(Path(GENERATED_PATH).read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            extra = {"questions": []}
        for item in extra.get("questions", []):
            item = dict(item)
            item["origin"] = "generated"
            items.append(Question.from_dict(item))
    return items


class App:
    def __init__(self, db_path: str | Path = DB_PATH):
        self.taxonomy = Taxonomy.load(TAXONOMY_PATH)
        self.store = Store(db_path)
        self.questions = _load_questions()
        self.store.seed(self.questions)
        self.index = QuestionIndex(self.questions, self.taxonomy)
        self.engine = DiagnoseEngine(self.taxonomy)
        self.tracker = MasteryTracker(self.store)
        self.llm = LLMClient()

    # ---------- 公共序列化 ----------
    def public_question(self, question: Question) -> dict:
        return {
            "id": question.id,
            "title": question.title,
            "source": question.source,
            "modules": question.modules,
            "module_names": self.taxonomy.module_names(question.modules),
            "type": question.type,
            "difficulty": question.difficulty,
            "minutes": question.estimated_minutes,
            "score": question.total_score,
            "material": question.material,
            "prompt": question.prompt,
            "sample_answer": SAMPLE_ANSWERS.get(question.id, ""),
            "kind": question.kind,
            "options": question.options,
            "dimensions": question.dimensions,
            "region": question.region,
            "year": question.year,
            "origin": question.origin,
        }

    def public_hit(self, hit: dict) -> dict:
        return {
            "question": self.public_question(hit["question"]),
            "score": hit["score"],
            "structure_score": hit["structure_score"],
            "text_similarity": hit["text_similarity"],
            "shared_dimensions": hit["shared_dimensions"],
            "extra_dimensions": hit["extra_dimensions"],
            "reasons": hit["reasons"],
        }

    # ---------- API ----------
    def health(self) -> dict:
        return {
            "status": "ok",
            "version": __version__,
            "llm": self.llm.available,
            "model": self.llm.model if self.llm.available else "",
            "base_url": self.llm.base_url if self.llm.available else "",
            "questions": len(self.questions),
        }

    def set_config(self, payload: dict) -> dict:
        """在进程内切换模型连接，不把 Key 写入磁盘。"""
        base_url = (payload.get("base_url") or "").strip().rstrip("/")
        model = (payload.get("model") or "").strip()
        api_key = (payload.get("api_key") or "").strip()
        if not base_url or not model or not api_key:
            raise ValueError("base_url、模型名、API Key 都需要填写")
        if not base_url.startswith(("http://", "https://")):
            raise ValueError("base_url 需要以 http:// 或 https:// 开头")
        client = LLMClient(base_url=base_url, api_key=api_key, model=model)
        try:
            reply = client.chat("你是连接测试助手。", "只回复两个字：可用", temperature=0.0)
        except LLMError as exc:
            raise ValueError(f"连接失败：{exc}") from exc
        self.llm = client
        return {
            "ok": True,
            "model": self.llm.model,
            "base_url": self.llm.base_url,
            "reply": reply.strip()[:40],
        }

    def questions_payload(self) -> dict:
        return {"questions": [self.public_question(q) for q in self.questions]}

    def diagnose(self, payload: dict) -> dict:
        qid = payload.get("qid") or ""
        answer = (payload.get("answer") or "").strip()
        choice = (payload.get("choice") or "").strip().upper()
        student = (payload.get("student") or "web-demo").strip() or "web-demo"
        question = self.store.get_question(qid)
        if question is None:
            raise ValueError(f"未找到题目：{qid}")
        if question.kind == "choice":
            if not choice:
                raise ValueError("请选择一个选项")
            diagnosis = self.engine.run_choice(question, choice, student_id=student)
        else:
            if not answer:
                raise ValueError("请先填写你的作答")
            diagnosis = self.engine.run(question, answer, student_id=student)
        self.store.add_attempt(diagnosis)
        updates = self.tracker.update(diagnosis, question)
        return {
            "question": self.public_question(question),
            "diagnosis": diagnosis.to_dict(),
            "model_answer": question.model_answer,
            "mastery_updates": updates,
            "choice": diagnosis.choice,
        }

    def history(self, student: str, limit: int = 50) -> dict:
        items: list[dict] = []
        for payload in self.store.attempts(student, limit=limit):
            question = self.store.get_question(payload.get("question_id", ""))
            tags = payload.get("tags", {})
            points = payload.get("points", [])
            items.append(
                {
                    "created_at": payload.get("created_at", ""),
                    "question_id": payload.get("question_id", ""),
                    "title": question.title if question else tags.get("question_title", payload.get("question_id", "")),
                    "kind": question.kind if question else tags.get("kind", "constructed"),
                    "type": question.type if question else tags.get("type", ""),
                    "modules": self.taxonomy.module_names(question.modules) if question else tags.get("module_names", []),
                    "earned": payload.get("earned", 0),
                    "total": payload.get("total", 0),
                    "rate": payload.get("rate", 0),
                    "grade": payload.get("grade", ""),
                    "answer": payload.get("answer", ""),
                    "turns": payload.get("turns", []),
                    "weak_dimensions": [
                        p.get("dimension", "")
                        for p in points
                        if p.get("status") == "miss"
                    ][:4],
                }
            )
        return {"student": student, "items": items}

    # ---------- 题库外：AI 拆评分细则 + 试卷单题诊断 ----------
    RUBRIC_SYSTEM = "你是高中地理教研员，负责把一道题拆成可评分的采分点。只输出 JSON。"
    RUBRIC_PROMPT = """请为下面这道高中人文地理综合题拆解评分细则。

【可选采分维度】
{dimensions}

【可选设问类型】
{types}

【题目】
{question}

【输出 JSON】
{{
  "title": "短标题",
  "type": "设问类型（必须来自上面列表）",
  "modules": ["农业"],
  "points": [
    {{"dimension": "自然-气候", "weight": 3, "statement": "标准表述", "keywords": ["热量"], "aliases": ["天气热"], "terms": ["水热条件优越"]}}
  ],
  "model_answer": "参考答案"
}}

要求：
1. 4—6 个采分点，权重合计 10 分；
2. 维度必须来自上面列表，不得自造；
3. statement 要通用，不要绑定具体区域/作物；
4. 没有评分细则依据时，按高考人文地理常规采分逻辑拆解，并在 title 里保留原题感。
"""

    def _long_llm(self, timeout: int = 90) -> LLMClient:
        """长任务（拆细则 / 出题）用：超时放宽，失败可切备用通道。"""
        return LLMClient(
            base_url=self.llm.base_url,
            api_key=self.llm.api_key,
            model=self.llm.model,
            timeout=timeout,
        )

    def _custom_question(self, question_text: str) -> Question:
        if not self.llm.available:
            raise ValueError("题库中没有足够接近的评分细则；连接模型后可让 AI 现场拆解。")
        dimensions = "、".join(self.taxonomy.dimensions.keys())
        types = "、".join(self.taxonomy.question_types.keys())
        prompt = self.RUBRIC_PROMPT.format(
            dimensions=dimensions, types=types, question=question_text[:1200]
        )
        data = None
        errors: list[str] = []
        for client in (self._long_llm(90), self._fallback_llm()):
            if client is None:
                continue
            try:
                data = client.chat_json(self.RUBRIC_SYSTEM, prompt, temperature=0.2)
                break
            except LLMError as exc:
                errors.append(str(exc)[:120])
        if data is None:
            raise ValueError("AI 拆解评分细则失败：" + "；".join(errors or ["没有可用通道"]))
        if not isinstance(data, dict) or not isinstance(data.get("points"), list):
            raise ValueError("AI 返回的评分细则格式不正确")

        rubric: list[RubricPoint] = []
        for index, item in enumerate(data["points"][:8]):
            if not isinstance(item, dict):
                continue
            dimension = self.taxonomy.normalize_dimension(str(item.get("dimension", "")))
            if dimension not in self.taxonomy.dimensions:
                raise ValueError(f"AI 使用了未知维度：{item.get('dimension')}")
            try:
                weight = float(item.get("weight", 1))
            except (TypeError, ValueError):
                weight = 1.0
            rubric.append(
                RubricPoint(
                    id=f"CUSTOM-R{index + 1}",
                    dimension=dimension,
                    weight=max(0.5, weight),
                    statement=str(item.get("statement") or dimension),
                    keywords=[str(x) for x in item.get("keywords", [])][:6],
                    aliases=[str(x) for x in item.get("aliases", [])][:4],
                    terms=[str(x) for x in item.get("terms", [])][:4],
                    logic=str(item.get("logic", "")),
                )
            )
        if len(rubric) < 3:
            raise ValueError("AI 生成的采分点不足 3 个，无法可靠诊断")

        total = round(sum(point.weight for point in rubric), 1)
        qtype = str(data.get("type", ""))
        if qtype not in self.taxonomy.question_types:
            qtype = self.taxonomy.infer_type(question_text) or "区位分析"
        module_names = data.get("modules") or []
        modules = [
            self.taxonomy.module_by_name[name]["id"]
            for name in module_names
            if isinstance(name, str) and name in self.taxonomy.module_by_name
        ]
        if not modules:
            modules = [mid for mid, _ in self.taxonomy.infer_modules(question_text)[:1]]
        if not modules:
            modules = ["M-REGION"]

        question = Question(
            id=f"CUSTOM-{uuid.uuid4().hex[:8]}",
            title=str(data.get("title") or question_text[:24]),
            source="AI 生成评分细则（建议教师复核）",
            modules=modules,
            type=qtype,
            difficulty=3,
            estimated_minutes=8,
            total_score=total,
            material=question_text[:1500],
            prompt="（自定义题）",
            constraints={},
            rubric=rubric,
            model_answer=str(data.get("model_answer", "")),
            kind="constructed",
        )
        problems = self.taxonomy.validate_question(question)
        if problems:
            raise ValueError("AI 生成的评分细则未通过校验：" + "；".join(problems[:2]))
        return question

    # ---------- 整道大题：拆小问 ----------
    PARTS_SYSTEM = "你是高中地理教研员。只输出 JSON，不要解释。"

    PARTS_PROMPT = """把下面这道高中人文地理综合题拆成小问，为每个小问单独给采分点。

【题目原文】
{question}

【采分维度】（只能用这些，不得自造）
{dimensions}

【输出 JSON】
{{"parts": [
  {{"label": "（1）",
    "prompt": "该小问的设问原文（只保留设问，不含材料）",
    "total": 6,
    "points": [
      {{"dimension": "社科-交通", "weight": 2, "statement": "一句可判分的话",
        "keywords": ["材料里会出现的词"], "aliases": ["学生口语说法"], "terms": ["学科术语"]}}
    ],
    "answer": "该小问的参考答案"}}
]}}

要求：
1. 按题目原本的小问拆（（1）（2）（3）…），不要合并，不要新增；
2. 每个小问 2-4 个采分点，权重合计等于该小问分值；
3. 没有小问的整题就返回一个 part，label 用空字符串；
4. statement 必须具体到"答到什么给分"，不要写"分析合理即可"。
"""

    def _custom_parts(self, question_text: str) -> list[dict]:
        """让模型把整道大题拆成小问；失败时退化成单一 part。"""
        if not self.llm.available:
            raise ValueError("题库中没有这道题的细则；连接模型后可让 AI 现场拆解")
        prompt = self.PARTS_PROMPT.format(
            question=question_text[:1500],
            dimensions="、".join(self.taxonomy.dimensions.keys()),
        )
        data = None
        errors: list[str] = []
        for client in (self._long_llm(90), self._fallback_llm()):
            if client is None:
                continue
            try:
                data = client.chat_json(self.PARTS_SYSTEM, prompt, temperature=0.2)
                break
            except LLMError as exc:
                errors.append(str(exc)[:100])
        if not isinstance(data, dict) or not isinstance(data.get("parts"), list):
            raise ValueError("AI 拆题失败：" + "；".join(errors or ["返回格式不对"]))

        parts: list[dict] = []
        for item in data["parts"][:6]:
            if not isinstance(item, dict):
                continue
            points = []
            for raw in (item.get("points") or [])[:5]:
                dimension = self.taxonomy.normalize_dimension(str(raw.get("dimension") or ""))
                if dimension not in self.taxonomy.dimensions:
                    continue
                try:
                    weight = float(raw.get("weight") or 1)
                except (TypeError, ValueError):
                    weight = 1.0
                points.append(
                    {
                        "dimension": dimension,
                        "weight": max(0.5, min(weight, 6.0)),
                        "statement": str(raw.get("statement") or dimension),
                        "keywords": [str(x) for x in (raw.get("keywords") or [])][:6],
                        "aliases": [str(x) for x in (raw.get("aliases") or [])][:4],
                        "terms": [str(x) for x in (raw.get("terms") or [])][:4],
                    }
                )
            if not points:
                continue
            try:
                total = float(item.get("total") or sum(p["weight"] for p in points))
            except (TypeError, ValueError):
                total = sum(p["weight"] for p in points)
            parts.append(
                {
                    "label": str(item.get("label") or "").strip()[:6],
                    "prompt": str(item.get("prompt") or "").strip()[:300],
                    "total": total,
                    "points": points,
                    "answer": str(item.get("answer") or "").strip()[:600],
                }
            )
        if not parts:
            raise ValueError("AI 没拆出可用的小问，请检查题目是否完整")
        return parts

    def _part_question(self, part: dict, question_text: str, index: int) -> Question:
        rubric = [
            RubricPoint(
                id=f"CUSTOM-P{index}-R{i}",
                dimension=point["dimension"],
                weight=point["weight"],
                statement=point["statement"],
                keywords=point["keywords"],
                aliases=point["aliases"],
                terms=point["terms"],
            )
            for i, point in enumerate(part["points"], 1)
        ]
        return Question(
            id="CUSTOM-" + uuid.uuid4().hex[:6].upper() + f"-P{index}",
            title=(part["label"] or "整题") + (part["prompt"][:18] or " 小问"),
            source="试卷上传（AI 拆小问）",
            modules=[self.taxonomy.infer_modules(question_text)[0][0]]
            if self.taxonomy.infer_modules(question_text)
            else ["M-REGION"],
            type="区位分析",
            difficulty=3,
            estimated_minutes=5,
            total_score=part["total"],
            material=question_text[:600],
            prompt=part["prompt"] or question_text[:120],
            constraints={},
            rubric=rubric,
            model_answer=part["answer"],
        )

    # ---------- 识题：这道题考什么 → 推荐同维度真题 ----------
    ANALYZE_SYSTEM = "你是高中地理教研员。只输出 JSON，不要解释。"

    ANALYZE_PROMPT = """判断下面这道题的考点，并从给定的采分维度里挑出它考查的维度。

【题目】
{question}

【采分维度】（只能从这里挑，不得自造）
{dimensions}

【设问类型】（只能从这里挑）
{types}

【输出 JSON】
{{"summary": "一句话说清这道题在考什么（不超过 40 字）",
  "type": "区位分析",
  "dimensions": ["社科-交通", "社科-市场"]}}

要求：
1. 如果题目有多个小问，要把每个小问的考查点都考虑进去，合起来取 3-5 个维度；
2. 只在上面给的维度里选，不得新造；
3. summary 说"考什么能力"，不要复述题目；
4. 优先选有区分度的维度（如 社科-交通、社科-市场、自然-气候），少选"自然-位置"这类泛维度。
"""

    def analyze_question(self, payload: dict) -> dict:
        """识题：识别考点维度 → 从题库里挑同维度真题。不依赖视觉模型。"""
        text = (payload.get("text") or "").strip()
        image = (payload.get("image") or "").strip()
        engine = "text"
        if not text and image:
            try:
                text = ocr_with_windows(decode_data_url(image))
                engine = "ocr"
            except OcrError as exc:
                raise ValueError(f"没识别出文字：{exc}") from exc
        if len(text) < 10:
            raise ValueError("题目太短：把它粘进来，或拍一张清楚的照片")
        if not self.llm.available:
            raise ValueError("识题需要连接模型：请先在左下角“设置”里配置")

        prompt = self.ANALYZE_PROMPT.format(
            question=text[:1200],
            dimensions="、".join(self.taxonomy.dimensions.keys()),
            types="、".join(self.taxonomy.question_types),
        )
        data = None
        errors: list[str] = []
        for client in (self._long_llm(60), self._fallback_llm()):
            if client is None:
                continue
            try:
                data = client.chat_json(self.ANALYZE_SYSTEM, prompt, temperature=0.1)
                break
            except LLMError as exc:
                errors.append(str(exc)[:100])
        if not isinstance(data, dict):
            raise ValueError("识题失败：" + "；".join(errors or ["返回格式不对"]))

        dimensions = [self.taxonomy.normalize_dimension(str(d)) for d in (data.get("dimensions") or [])]
        dimensions = [d for d in dimensions if d in self.taxonomy.dimensions][:5]
        # 泛维度降权：只靠它匹配出来的同类题没什么价值
        weak = {"自然-位置"}
        order = {d: i for i, d in enumerate(dimensions)}
        dimensions.sort(key=lambda d: (d in weak, order[d]))
        qtype = str(data.get("type") or "")
        if qtype not in self.taxonomy.question_types:
            qtype = ""
        summary = str(data.get("summary") or "").strip()[:60]

        scored = []
        for question in self.questions:
            codes = question.dimension_codes
            overlap = len(set(codes) & set(dimensions))
            if overlap == 0:
                continue
            strong = len(set(codes) & (set(dimensions) - weak))
            score = overlap * 2 + strong * 2 + (1 if qtype and question.type == qtype else 0)
            if overlap < 2 and strong == 0:
                continue
            scored.append((score, overlap, question))
        scored.sort(key=lambda row: (-row[0], row[2].id))

        recommendations = []
        for score, overlap, question in scored[:5]:
            shared = [d for d in question.dimension_codes if d in dimensions]
            recommendations.append(
                {
                    "id": question.id,
                    "title": question.title,
                    "region": question.region,
                    "year": question.year,
                    "kind": question.kind,
                    "type": question.type,
                    "score": question.total_score,
                    "module_names": self.taxonomy.module_names(question.modules),
                    "shared_dimensions": shared,
                    "reason": ("同考 " + "、".join(shared[:2])) if shared else "同模块",
                }
            )

        return {
            "engine": engine,
            "summary": summary,
            "type": qtype,
            "dimensions": dimensions,
            "recommendations": recommendations,
            "query": text[:100],
        }

    def find_question(self, payload: dict) -> dict:
        """拍照/粘贴一段题干 → 在题库里找最像的几道（只用于「认题」，容错）。"""
        text = (payload.get("text") or "").strip()
        image = (payload.get("image") or "").strip()
        engine = "text"
        if not text and image:
            try:
                text = ocr_with_windows(decode_data_url(image))
                engine = "ocr"
            except OcrError as exc:
                raise ValueError(f"没识别出文字：{exc}") from exc
        if len(text) < 8:
            raise ValueError("题干太短：给一小段文字，或拍一张清楚的照片")

        hits = self.index.search(text=text, k=5)
        items = []
        for hit in hits:
            question = hit["question"]
            items.append(
                {
                    "id": question.id,
                    "title": question.title,
                    "region": question.region,
                    "year": question.year,
                    "kind": question.kind,
                    "type": question.type,
                    "score": question.total_score,
                    "module_names": self.taxonomy.module_names(question.modules),
                    "text_similarity": round(hit.get("text_similarity", 0), 3),
                    "structure_score": round(hit.get("structure_score", 0), 3),
                    "material": (question.material or "")[:120],
                    "prompt": question.prompt[:120],
                }
            )
        return {"query": text[:100], "engine": engine, "items": items}

    def paper_diagnose(self, payload: dict) -> dict:
        question_text = (payload.get("question_text") or "").strip()
        answer = (payload.get("answer") or "").strip()
        student = (payload.get("student") or "web-demo").strip() or "web-demo"
        if not question_text:
            raise ValueError("请先贴题目，或上传/拍摄试卷")
        if not answer:
            raise ValueError("请先填写你的作答")
        hits = self.index.search(text=question_text, k=1)
        match: dict
        if hits and (
            (hits[0]["structure_score"] >= 0.45 and hits[0]["text_similarity"] >= 0.12)
            or hits[0]["text_similarity"] >= 0.2
        ):
            question = hits[0]["question"]
            match = {
                "mode": "bank",
                "question_id": question.id,
                "structure_score": hits[0]["structure_score"],
                "text_similarity": hits[0]["text_similarity"],
                "note": "题库中存在结构接近的样例题，按该题评分细则诊断",
            }
        else:
            # 题库外：整道大题 → 先按小问拆，再逐问诊断
            parts = self._custom_parts(question_text)
            split = _split_answer_by_parts(answer, len(parts))
            part_results = []
            total_earned = 0.0
            total_score = 0.0
            last_question = None
            for index, part in enumerate(parts):
                part_question = self._part_question(part, question_text, index + 1)
                segment = split[index] if index < len(split) else ""
                part_diag = self.engine.run(part_question, segment, student_id=student)
                self.store.add_attempt(part_diag)
                self.tracker.update(part_diag, part_question)
                total_earned += part_diag.earned
                total_score += part_diag.total
                part_results.append(
                    {
                        "label": part["label"],
                        "prompt": part["prompt"],
                        "answer": segment,
                        "earned": part_diag.earned,
                        "total": part_diag.total,
                        "points": part_diag.to_dict()["points"],
                        "model_answer": part_question.model_answer,
                    }
                )
                last_question = part_question
            return {
                "question": self.public_question(last_question),
                "diagnosis": part_diag.to_dict(),
                "parts": part_results,
                "multi": True,
                "earned": round(total_earned, 2),
                "total": round(total_score, 2),
                "model_answer": "",
                "mastery_updates": [],
                "choice": None,
                "match": {
                    "mode": "llm-parts",
                    "note": "题库外题目：已按 %d 个小问分别诊断" % len(part_results),
                },
            }
        diagnosis = (
            self.engine.run_choice(question, answer.strip().upper(), student_id=student)
            if question.kind == "choice"
            else self.engine.run(question, answer, student_id=student)
        )
        self.store.add_attempt(diagnosis)
        updates = self.tracker.update(diagnosis, question)
        return {
            "question": self.public_question(question),
            "diagnosis": diagnosis.to_dict(),
            "model_answer": question.model_answer,
            "mastery_updates": updates,
            "choice": diagnosis.choice,
            "match": match,
        }

    def ocr(self, payload: dict) -> dict:
        image = (payload.get("image") or "").strip()
        if not image.startswith("data:image/"):
            raise ValueError("请提供图片的 data URL")
        local_error = ""
        try:
            image_bytes = decode_data_url(image)
            text = ocr_with_windows(image_bytes)
            return {"text": text, "engine": "windows-ocr"}
        except OcrError as exc:
            local_error = str(exc)
        if not self.llm.available:
            raise ValueError(f"本地 OCR 未识别成功：{local_error}；可重拍更清晰的照片，或连接视觉模型")
        system = "你是试卷识别助手。只转写图片中的文字，不要解释、不要补题。"
        user = (
            "请识别图片中的高中地理题目与手写作答，按原文转写。"
            "如果同时有题目和作答，用【题目】和【作答】两段分开；没有的部分留空。"
        )
        try:
            text = self.llm.chat_vision(system, user, image, temperature=0.1)
        except LLMError as exc:
            raise ValueError(f"本地 OCR 失败（{local_error}），视觉模型也失败：{exc}") from exc
        return {"text": text.strip(), "engine": "vision-model"}

    def _fallback_llm(self) -> LLMClient | None:
        """备用通道：主通道超时/不可达时使用。需显式配置 GEO_LLM_FALLBACK_*。"""
        import os

        base = os.environ.get("GEO_LLM_FALLBACK_BASE_URL")
        key = os.environ.get("GEO_LLM_FALLBACK_API_KEY")
        if not base or not key:
            return None
        return LLMClient(
            base_url=base,
            api_key=key,
            model=os.environ.get("GEO_LLM_FALLBACK_MODEL") or "deepseek-v4-flash",
            timeout=120,
        )

    def case_adopt(self, payload: dict) -> dict:
        """把校验通过的候选题写入题库（会先备份 questions.json）。"""
        data = payload.get("question") or {}
        if not isinstance(data, dict) or not data.get("rubric"):
            raise ValueError("请先生成候选题")
        check = casegen.validate(data, self.taxonomy, list(self.questions))
        if not check["passed"]:
            raise ValueError("候选题未通过校验：" + "；".join(check["errors"][:3]))

        qid = "CASE-" + uuid.uuid4().hex[:8].upper()
        rubric = []
        for index, point in enumerate(data.get("rubric") or [], 1):
            dimension = self.taxonomy.normalize_dimension(str(point.get("dimension") or ""))
            rubric.append(
                {
                    "id": f"{qid}-R{index}",
                    "dimension": dimension,
                    "weight": float(point.get("weight") or 1),
                    "statement": str(point.get("statement") or dimension),
                    "keywords": [str(x) for x in (point.get("keywords") or [])][:6],
                    "aliases": [str(x) for x in (point.get("aliases") or [])][:4],
                    "terms": [str(x) for x in (point.get("terms") or [])][:4],
                }
            )
        entry = {
            "id": qid,
            "title": str(data.get("title") or "案例生题")[:40],
            "source": "案例生题（AI 命题·已校验）",
            "region": "原创",
            "year": 0,
            "origin": "generated",
            "modules": [str(data.get("module") or "M-REGION")],
            "type": str(data.get("type") or "区位分析"),
            "difficulty": 3,
            "estimated_minutes": 8,
            "total_score": float(data.get("total_score") or 10),
            "material": str(data.get("material") or ""),
            "prompt": str(data.get("prompt") or ""),
            "constraints": {},
            "rubric": rubric,
            "model_answer": str(data.get("reference_answer") or ""),
            "variant_spec": {},
            "kind": "constructed",
        }

        # 写入「生成题」专用文件，绝不动真题库
        gen_path = Path(GENERATED_PATH)
        if gen_path.is_file():
            try:
                gen_raw = json.loads(gen_path.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                gen_raw = {"questions": []}
        else:
            gen_raw = {"questions": []}
        gen_raw.setdefault("questions", []).append(entry)
        gen_path.write_text(json.dumps(gen_raw, ensure_ascii=False, indent=1), encoding="utf-8")

        # 热重载：真题库不变，生成题追加进去
        self.questions = _load_questions()
        self.store.seed(self.questions)
        self.index = QuestionIndex(self.questions, self.taxonomy)
        return {
            "ok": True,
            "id": qid,
            "questions": len(self.questions),
            "generated": len(gen_raw["questions"]),
            "file": gen_path.name,
        }

    def case_diagnose(self, payload: dict) -> dict:
        """对「案例生题」的候选题作答并诊断（用候选采分点，不再调模型）。"""
        data = payload.get("question") or {}
        answer = (payload.get("answer") or "").strip()
        if not isinstance(data, dict) or not data.get("rubric"):
            raise ValueError("请先生成候选题")
        if not answer:
            raise ValueError("先写下你的作答，再点诊断")
        student = (payload.get("student") or "candidate").strip() or "candidate"
        rubric: list[RubricPoint] = []
        for index, point in enumerate(data.get("rubric") or [], 1):
            dimension = self.taxonomy.normalize_dimension(str(point.get("dimension") or ""))
            if dimension not in self.taxonomy.dimensions:
                raise ValueError(f"采分点维度未登记：{point.get('dimension')}")
            try:
                weight = float(point.get("weight") or 1)
            except (TypeError, ValueError):
                weight = 1.0
            rubric.append(
                RubricPoint(
                    id=f"CASE-R{index}",
                    dimension=dimension,
                    weight=max(0.5, weight),
                    statement=str(point.get("statement") or dimension),
                    keywords=[str(x) for x in (point.get("keywords") or [])][:6],
                    aliases=[str(x) for x in (point.get("aliases") or [])][:4],
                    terms=[str(x) for x in (point.get("terms") or [])][:4],
                )
            )
        question = Question(
            id="CASE-" + uuid.uuid4().hex[:8],
            title=str(data.get("title") or "候选题"),
            source="案例生题（AI 命题·已校验）",
            modules=[str(data.get("module") or "")],
            type=str(data.get("type") or "区位分析"),
            difficulty=3,
            estimated_minutes=8,
            total_score=float(data.get("total_score") or 10),
            material=str(data.get("material") or ""),
            prompt=str(data.get("prompt") or ""),
            constraints={},
            rubric=rubric,
            model_answer=str(data.get("reference_answer") or ""),
        )
        diagnosis = self.engine.run(question, answer, student_id=student)
        return {
            "question": self.public_question(question),
            "diagnosis": diagnosis.to_dict(),
            "model_answer": question.model_answer,
        }

    def case_generate(self, payload: dict) -> dict:
        """案例 → 候选题。模型提议，规则校验，不自动入库。"""
        case_text = (payload.get("case") or payload.get("text") or "").strip()
        if len(case_text) < 12:
            raise ValueError("案例太短：至少给一两句背景（时间、地点、发生了什么）")
        if not self.llm.available:
            raise ValueError("案例生题需要连接模型：请先在左下角“设置”里配置")
        try:
            total = int(payload.get("total_score") or 10)
        except (TypeError, ValueError):
            total = 10
        # 出题输出长，平台响应慢，单独放宽到 90 秒；超时自动切备用通道
        primary = LLMClient(
            base_url=self.llm.base_url,
            api_key=self.llm.api_key,
            model=self.llm.model,
            timeout=90,
        )
        try:
            result = casegen.generate(
                primary, self.taxonomy, list(self.questions), case_text, total=total
            )
            result["channel"] = "primary"
        except LLMError as exc:
            backup = self._fallback_llm()
            if backup is None:
                raise ValueError(f"主通道失败：{exc}；可在启动脚本里配置备用通道") from exc
            result = casegen.generate(
                backup, self.taxonomy, list(self.questions), case_text, total=total
            )
            result["channel"] = "fallback"
            result["primary_error"] = str(exc)[:160]
        result["model"] = (
            primary.model if result.get("channel") == "primary" else self._fallback_llm().model
        )
        result["case"] = case_text[:200]
        return result

    # ---------- 诊断后的追问 ----------
    FOLLOWUP_SYSTEM = (
        "你是高中人文地理老师，正在和学生就一道刚诊断过的题继续对话。\n"
        "规则：只依据给出的题目、学生作答和采分点回答；不要编造分数；"
        "学生问为什么扣分时，必须引用具体采分点；"
        "如果学生只是问思路，先反问一句他的想法，再给提示，不要直接给完整答案；"
        "回答控制在 150 字以内，用口语。"
    )

    def followup(self, payload: dict) -> dict:
        qid = payload.get("qid") or ""
        message = (payload.get("message") or "").strip()
        student = (payload.get("student") or "web-demo").strip() or "web-demo"
        if not message:
            raise ValueError("请先输入你的问题")
        question = self.store.get_question(qid)
        if question is None:
            raise ValueError(f"未找到题目：{qid}")
        if not self.llm.available:
            raise ValueError("追问需要连接模型：请先在左下角“设置”里配置")

        attempt = self.store.latest_attempt(student, qid) or {}
        points = attempt.get("points") or []
        context_lines = [
            "【题目】",
            (question.material + "\n" + question.prompt).strip()[:900],
            "【学生本次作答】",
            (attempt.get("answer") or "（还没有作答记录）")[:500],
            "【得分】%s/%s" % (attempt.get("earned", 0), attempt.get("total", 0)),
            "【采分点】",
        ]
        for p in points[:8]:
            context_lines.append(
                "- %s：%s（%s/%s）%s"
                % (
                    p.get("dimension", ""),
                    {"hit": "已得分", "partial": "部分得分", "miss": "未得分"}.get(
                        p.get("status", ""), p.get("status", "")
                    ),
                    p.get("score", 0),
                    p.get("weight", 0),
                    str(p.get("statement", ""))[:40],
                )
            )
        context = "\n".join(context_lines)

        history = payload.get("history") or []
        messages: list[dict] = [
            {"role": "system", "content": self.FOLLOWUP_SYSTEM + "\n\n" + context}
        ]
        for turn in history[-8:]:
            role = turn.get("role")
            if role in ("user", "assistant"):
                messages.append({"role": role, "content": str(turn.get("content", ""))[:800]})
        messages.append({"role": "user", "content": message})

        try:
            reply = self._long_llm(60).chat_messages(messages, temperature=0.4)
        except LLMError as exc:
            backup = self._fallback_llm()
            if backup is None:
                raise ValueError(f"对话失败：{exc}") from exc
            reply = backup.chat_messages(messages, temperature=0.4)

        self.store.append_turn(student, qid, "user", message)
        self.store.append_turn(student, qid, "assistant", reply.strip())
        return {
            "reply": reply.strip(),
            "turns": len((self.store.latest_attempt(student, qid) or {}).get("turns", [])),
        }

    def similar(self, payload: dict) -> dict:
        n = max(1, min(int(payload.get("n", 3)), 8))
        if payload.get("qid"):
            question = self.store.get_question(payload["qid"])
            if question is None:
                raise ValueError(f"未找到题目：{payload['qid']}")
            hits = self.index.search(question=question, k=n)
            query = question.id
        else:
            text = (payload.get("text") or "").strip()
            if not text:
                raise ValueError("请提供题目 ID 或题目描述")
            hits = self.index.search(text=text, k=n)
            query = text[:30]
        return {"query": query, "hits": [self.public_hit(hit) for hit in hits]}

    def variant(self, payload: dict) -> dict:
        question = self.store.get_question(payload.get("qid") or "")
        if question is None:
            raise ValueError(f"未找到题目：{payload.get('qid')}")
        n = max(1, min(int(payload.get("n", 3)), 5))
        variants = VariantGenerator(self.taxonomy, self.llm).generate(
            question, n=n, use_llm=bool(payload.get("llm")) and self.llm.available
        )
        # 前端只需要题干与校验结论；不返回评分细则，避免练习时泄题
        public = []
        for variant in variants:
            public.append(
                {
                    "id": variant["id"],
                    "title": variant["title"],
                    "material": variant["material"],
                    "prompt": variant["prompt"],
                    "transfer_note": variant["transfer_note"],
                    "validation": variant["validation"],
                }
            )
        return {"variants": public}

    def paper(self, payload: dict) -> dict:
        student = (payload.get("student") or "web-demo").strip() or "web-demo"
        n = max(1, min(int(payload.get("n", 6)), 10))
        minutes = max(10, min(int(payload.get("minutes", 45)), 120))
        regions = payload.get("regions") or (
            [payload["region"]] if payload.get("region") else None
        )
        kinds = payload.get("kinds") or ([payload["kind"]] if payload.get("kind") else None)
        # 默认只用真题组卷；要包含 AI 生成题必须显式指定
        origins = payload.get("origins") or (
            [payload["origin"]] if payload.get("origin") else ["exam"]
        )
        paper = PaperAssembler(self.taxonomy, self.store).assemble(
            student, n=n, minutes=minutes, regions=regions, kinds=kinds, origins=origins
        )
        paper["filters"] = {"regions": regions or [], "kinds": kinds or [], "origins": origins}
        self.store.save_paper(paper)
        return {"paper": paper}

    def mastery(self, student: str) -> dict:
        return {
            "student": student,
            "stats": self.store.student_stats(student),
            "dimensions": self.tracker.snapshot(student),
            "modules": self.tracker.module_snapshot(student, self.taxonomy),
        }

    def wrongbook(self, student: str, limit: int = 120) -> dict:
        """错题本：把历次没拿满的采分点按维度归类。"""
        rows = self.store.attempts(student, limit=limit)
        dims: dict[str, dict] = {}
        for payload in rows:
            created = payload.get("created_at", "")
            for point in payload.get("points") or []:
                if point.get("status") == "hit":
                    continue
                dimension = point.get("dimension") or "未分类"
                entry = dims.setdefault(
                    dimension,
                    {
                        "dimension": dimension,
                        "count": 0,
                        "miss": 0,
                        "lost": 0.0,
                        "points": [],
                        "questions": [],
                    },
                )
                entry["count"] += 1
                if point.get("status") == "miss":
                    entry["miss"] += 1
                entry["lost"] += max(
                    0.0, float(point.get("weight") or 0) - float(point.get("score") or 0)
                )
                statement = point.get("statement") or ""
                merged = next(
                    (x for x in entry["points"] if x["statement"] == statement), None
                )
                if merged is None:
                    merged = {
                        "statement": statement,
                        "status": point.get("status") or "",
                        "weight": point.get("weight") or 0,
                        "score": point.get("score") or 0,
                        "times": 0,
                        "at": created,
                    }
                    entry["points"].append(merged)
                merged["times"] += 1
                # 只要有一次全错，就按最严重的状态展示
                if point.get("status") == "miss":
                    merged["status"] = "miss"
                merged["at"] = created
                qid = payload.get("question_id") or ""
                if qid and all(q["id"] != qid for q in entry["questions"]):
                    question = self.store.get_question(qid)
                    entry["questions"].append(
                        {
                            "id": qid,
                            "title": question.title if question else qid,
                            "at": created,
                        }
                    )

        items = []
        for entry in dims.values():
            entry["lost"] = round(entry["lost"], 2)
            entry["points"].sort(key=lambda p: (-p.get("times", 0), p.get("at", "")), reverse=False)
            entry["points"].sort(key=lambda p: -p.get("times", 0))
            entry["points"] = entry["points"][:6]
            entry["questions"] = entry["questions"][:4]
            items.append(entry)
        items.sort(key=lambda d: (-d["count"], -d["lost"]))

        return {
            "student": student,
            "total_misses": sum(d["count"] for d in items),
            "total_lost": round(sum(d["lost"] for d in items), 2),
            "attempts": len(rows),
            "dimensions": items,
        }

    def reset(self, payload: dict) -> dict:
        student = (payload.get("student") or "web-demo").strip() or "web-demo"
        self.store.reset_student(student)
        return {"ok": True, "student": student}

    # ---------- AI 讲评 ----------
    def _feedback_prompt(self, question: Question, answer: str, diagnosis) -> tuple[str, str]:
        system = (
            "你是 GeoDoctor 的讲评老师。你收到的是规则引擎已经算好的诊断结果，"
            "你的任务只是把它讲清楚：先结论，再证据，再下一步。"
            "不得新增采分点，不得改动分数，不得在开头直接给标准答案。"
        )
        user = (
            f"【题目】\n{question.stem}\n\n"
            f"【学生作答】\n{answer}\n\n"
            f"【诊断JSON】\n{json.dumps(diagnosis.to_dict(), ensure_ascii=False)}\n\n"
            "请用 180–260 字讲评：1) 一句话结论；2) 写对了什么（引用证据句）；"
            "3) 差在哪（半中/遗漏/审题）；4) 下一步最多 3 条。"
        )
        return system, user

    def _rule_feedback(self, diagnosis) -> str:
        lines = [
            f"本题 {diagnosis.earned:g}/{diagnosis.total:g}（{diagnosis.rate:.0%}），"
            f"等级：{diagnosis.grade}。"
        ]
        if diagnosis.hits:
            hits = "、".join(p.dimension for p in diagnosis.hits[:3])
            lines.append(f"命中：{hits}。")
        misses = [p for p in diagnosis.misses if p.weight >= 1]
        if misses:
            lines.append("遗漏：" + "、".join(f"{p.dimension}（{p.weight:g}分）" for p in misses[:3]) + "。")
        if diagnosis.misreads:
            lines.append("审题：" + diagnosis.misreads[0]["detail"] + "。")
        if diagnosis.term_issues:
            lines.append("术语：" + diagnosis.term_issues[0]["suggestion"] + "。")
        lines.append("下一步：" + "；".join(diagnosis.next_actions[:3]))
        return "\n".join(lines)

    def feedback(self, payload: dict) -> dict:
        qid = payload.get("qid") or ""
        answer = (payload.get("answer") or "").strip()
        student = (payload.get("student") or "web-demo").strip() or "web-demo"
        if not answer:
            raise ValueError("请先填写你的作答")
        question = self.store.get_question(qid)
        if question is None:
            raise ValueError(f"未找到题目：{qid}")
        diagnosis = self.engine.run(question, answer, student_id=student)
        if not self.llm.available:
            return {"feedback": self._rule_feedback(diagnosis), "source": "rule", "warning": "未配置模型，使用规则讲评"}
        system, user = self._feedback_prompt(question, answer, diagnosis)
        try:
            text = self.llm.chat(system, user, temperature=0.3)
            return {"feedback": text.strip(), "source": "llm", "warning": ""}
        except LLMError as exc:
            return {
                "feedback": self._rule_feedback(diagnosis),
                "source": "rule",
                "warning": f"模型调用失败，已回退规则讲评：{exc}",
            }


class Handler(BaseHTTPRequestHandler):
    server_version = f"GeoDoctor/{__version__}"
    # 演示服务器是单线程的；用 HTTP/1.0 主动关闭连接，避免 keep-alive 把后续静态资源卡住
    protocol_version = "HTTP/1.0"

    @property
    def app(self) -> App:
        return self.server.app  # type: ignore[attr-defined]

    def log_message(self, fmt: str, *args) -> None:  # noqa: A003
        print(f"[web] {self.address_string()} {fmt % args}")

    # ---------- 响应 ----------
    def _send(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, data: dict, status: int = 200) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self._send(status, body, "application/json; charset=utf-8")

    def send_error_json(self, message: str, status: int = 400) -> None:
        self.send_json({"error": message}, status=status)

    def send_static(self, filename: str) -> None:
        path = (ASSETS / filename).resolve()
        if not str(path).startswith(str(ASSETS.resolve())) or not path.is_file():
            self.send_error_json("not found", 404)
            return
        content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        if path.suffix == ".html":
            content_type = "text/html; charset=utf-8"
        elif path.suffix == ".css":
            content_type = "text/css; charset=utf-8"
        elif path.suffix == ".js":
            content_type = "application/javascript; charset=utf-8"
        self._send(200, path.read_bytes(), content_type)

    # ---------- 路由 ----------
    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        if parsed.path in ("/", "/index.html"):
            self.send_static("index.html")
            return
        if parsed.path == "/api/health":
            self.send_json(self.app.health())
            return
        if parsed.path == "/api/questions":
            self.send_json(self.app.questions_payload())
            return
        if parsed.path == "/api/mastery":
            student = parse_qs(parsed.query).get("student", ["web-demo"])[0]
            self.send_json(self.app.mastery(student))
            return
        if parsed.path == "/api/wrongbook":
            query = parse_qs(parsed.query)
            student = query.get("student", ["web-demo"])[0]
            self.send_json(self.app.wrongbook(student))
            return
        if parsed.path == "/api/history":
            query = parse_qs(parsed.query)
            student = query.get("student", ["web-demo"])[0]
            limit = max(1, min(int(query.get("limit", ["50"])[0]), 100))
            self.send_json(self.app.history(student, limit))
            return
        if parsed.path.startswith("/static/"):
            self.send_static(parsed.path[len("/static/") :])
            return
        if parsed.path == "/favicon.ico":
            self._send(204, b"", "image/x-icon")
            return
        self.send_error_json("not found", 404)

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_BODY:
            self.send_error_json("请求过大", 413)
            return
        raw = self.rfile.read(length) if length else b"{}"
        try:
            payload = json.loads(raw.decode("utf-8") or "{}")
        except (UnicodeDecodeError, json.JSONDecodeError):
            self.send_error_json("请求不是合法 JSON")
            return
        routes = {
            "/api/diagnose": self.app.diagnose,
            "/api/similar": self.app.similar,
            "/api/variant": self.app.variant,
            "/api/paper": self.app.paper,
            "/api/feedback": self.app.feedback,
            "/api/wrongbook": self.app.wrongbook,
            "/api/reset": self.app.reset,
            "/api/config": self.app.set_config,
            "/api/case": self.app.case_generate,
            "/api/case_diagnose": self.app.case_diagnose,
            "/api/case_adopt": self.app.case_adopt,
            "/api/followup": self.app.followup,
            "/api/find_question": self.app.find_question,
            "/api/analyze_question": self.app.analyze_question,
            "/api/paper_diagnose": self.app.paper_diagnose,
            "/api/ocr": self.app.ocr,
        }
        handler = routes.get(parsed.path)
        if handler is None:
            self.send_error_json("not found", 404)
            return
        try:
            self.send_json(handler(payload))
        except ValueError as exc:
            self.send_error_json(str(exc), 400)
        except Exception as exc:  # 演示环境：把异常变成可读提示
            self.send_error_json(f"服务异常：{exc}", 500)


def run_server(host: str, port: int, db_path: str | Path, open_browser: bool = False) -> None:
    app = App(db_path)
    server = HTTPServer((host, port), Handler)
    server.app = app  # type: ignore[attr-defined]
    url = f"http://{host}:{port}"
    print(f"GeoDoctor Web 已启动：{url}")
    if host in ("0.0.0.0", "::"):
        import socket as _socket

        try:
            sock = _socket.socket(_socket.AF_INET, _socket.SOCK_DGRAM)
            sock.connect(("8.8.8.8", 80))
            lan = sock.getsockname()[0]
            sock.close()
            print(f"手机访问（同一 Wi-Fi）：http://{lan}:{port}")
        except OSError:
            print("手机访问：请用 ipconfig 查本机 IPv4，端口 %d" % port)
    print(f"题库 {len(app.questions)} 题｜模型 {'已配置' if app.llm.available else '未配置（规则模式）'}")
    if open_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止")
    finally:
        server.server_close()
        app.store.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="GeoDoctor 本地 Web 演示")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--db", default=str(DB_PATH))
    parser.add_argument("--open", action="store_true", help="启动后自动打开浏览器")
    args = parser.parse_args(argv)
    run_server(args.host, args.port, args.db, args.open)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
