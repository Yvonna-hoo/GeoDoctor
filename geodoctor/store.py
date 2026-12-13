# -*- coding: utf-8 -*-
"""SQLite 持久化：题库、作答台账、掌握度、变式与试卷。

单文件数据库，零外部依赖，方便在 EduWork 桌面端随 Skill 一起带走。
所有复杂对象按 JSON 存 payload，查询字段单独建列并加索引。
"""
from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime
from pathlib import Path

from .config import DB_PATH
from .models import Diagnosis, Question

SCHEMA = """
CREATE TABLE IF NOT EXISTS questions (
    id TEXT PRIMARY KEY,
    module TEXT,
    qtype TEXT,
    difficulty INTEGER,
    payload TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS attempts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id TEXT NOT NULL,
    question_id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    earned REAL NOT NULL,
    total REAL NOT NULL,
    payload TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_attempts_student ON attempts(student_id, created_at);
CREATE TABLE IF NOT EXISTS mastery (
    student_id TEXT NOT NULL,
    dimension TEXT NOT NULL,
    theta REAL NOT NULL DEFAULT 1000,
    attempts INTEGER NOT NULL DEFAULT 0,
    hits INTEGER NOT NULL DEFAULT 0,
    misses INTEGER NOT NULL DEFAULT 0,
    streak INTEGER NOT NULL DEFAULT 0,
    last_seen TEXT,
    PRIMARY KEY (student_id, dimension)
);
CREATE TABLE IF NOT EXISTS papers (
    id TEXT PRIMARY KEY,
    student_id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    payload TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS variants (
    id TEXT PRIMARY KEY,
    question_id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    payload TEXT NOT NULL
);
"""


class Store:
    def __init__(self, db_path: str | Path = DB_PATH):
        self.path = Path(db_path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.path))
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    # ---------- 题库 ----------
    def seed(self, questions: list[Question]) -> int:
        """写入题库；同 ID 已存在时更新 payload，保证改细则后诊断立即生效。"""
        changed = 0
        for question in questions:
            cur = self.conn.execute(
                "INSERT INTO questions(id, module, qtype, difficulty, payload)"
                " VALUES (?,?,?,?,?)"
                " ON CONFLICT(id) DO UPDATE SET"
                " module=excluded.module, qtype=excluded.qtype,"
                " difficulty=excluded.difficulty, payload=excluded.payload",
                (
                    question.id,
                    ",".join(question.modules),
                    question.type,
                    question.difficulty,
                    json.dumps(question.to_dict(), ensure_ascii=False),
                ),
            )
            changed += cur.rowcount
        # 同步删除：文件里没有的题（例如删掉了生成题）要从库里清掉
        ids = [q.id for q in questions]
        if ids:
            placeholders = ",".join("?" for _ in ids)
            self.conn.execute(f"DELETE FROM questions WHERE id NOT IN ({placeholders})", ids)
        else:
            self.conn.execute("DELETE FROM questions")
        self.conn.commit()
        return changed

    def append_turn(self, student_id: str, question_id: str, role: str, content: str) -> dict | None:
        """把一轮对话追加到最近一次作答记录里，供历史回看。"""
        row = self.conn.execute(
            "SELECT id, payload FROM attempts WHERE student_id=? AND question_id=?"
            " ORDER BY id DESC LIMIT 1",
            (student_id, question_id),
        ).fetchone()
        if row is None:
            return None
        payload = json.loads(row["payload"])
        turns = payload.setdefault("turns", [])
        turns.append(
            {
                "role": role,
                "content": content,
                "at": datetime.now().isoformat(timespec="seconds"),
            }
        )
        self.conn.execute(
            "UPDATE attempts SET payload=? WHERE id=?",
            (json.dumps(payload, ensure_ascii=False), row["id"]),
        )
        self.conn.commit()
        return payload

    def questions(self) -> list[Question]:
        rows = self.conn.execute("SELECT payload FROM questions ORDER BY id").fetchall()
        return [Question.from_dict(json.loads(row["payload"])) for row in rows]

    def get_question(self, question_id: str) -> Question | None:
        row = self.conn.execute(
            "SELECT payload FROM questions WHERE id=?", (question_id,)
        ).fetchone()
        return Question.from_dict(json.loads(row["payload"])) if row else None

    # ---------- 作答 ----------
    def add_attempt(self, diagnosis: Diagnosis) -> None:
        self.conn.execute(
            "INSERT INTO attempts(student_id, question_id, created_at, earned, total, payload)"
            " VALUES (?,?,?,?,?,?)",
            (
                diagnosis.student_id,
                diagnosis.question_id,
                diagnosis.created_at,
                diagnosis.earned,
                diagnosis.total,
                json.dumps(diagnosis.to_dict(), ensure_ascii=False),
            ),
        )
        self.conn.commit()

    def attempts(self, student_id: str, limit: int = 50) -> list[dict]:
        rows = self.conn.execute(
            "SELECT payload FROM attempts WHERE student_id=? ORDER BY id DESC LIMIT ?",
            (student_id, limit),
        ).fetchall()
        return [json.loads(row["payload"]) for row in rows]

    def latest_attempt(self, student_id: str, question_id: str) -> dict | None:
        row = self.conn.execute(
            "SELECT payload FROM attempts WHERE student_id=? AND question_id=?"
            " ORDER BY id DESC LIMIT 1",
            (student_id, question_id),
        ).fetchone()
        return json.loads(row["payload"]) if row else None

    # ---------- 掌握度 ----------
    def mastery_rows(self, student_id: str) -> dict[str, dict]:
        rows = self.conn.execute(
            "SELECT * FROM mastery WHERE student_id=?", (student_id,)
        ).fetchall()
        return {row["dimension"]: dict(row) for row in rows}

    def upsert_mastery(self, student_id: str, dimension: str, row: dict) -> None:
        self.conn.execute(
            "INSERT INTO mastery(student_id, dimension, theta, attempts, hits, misses, streak,"
            " last_seen) VALUES (?,?,?,?,?,?,?,?)"
            " ON CONFLICT(student_id, dimension) DO UPDATE SET"
            " theta=excluded.theta, attempts=excluded.attempts, hits=excluded.hits,"
            " misses=excluded.misses, streak=excluded.streak, last_seen=excluded.last_seen",
            (
                student_id,
                dimension,
                row.get("theta", 1000.0),
                row.get("attempts", 0),
                row.get("hits", 0),
                row.get("misses", 0),
                row.get("streak", 0),
                row.get("last_seen"),
            ),
        )
        self.conn.commit()

    # ---------- 试卷 / 变式 ----------
    def save_paper(self, paper: dict) -> str:
        paper_id = paper.get("id") or f"P-{uuid.uuid4().hex[:10]}"
        paper["id"] = paper_id
        self.conn.execute(
            "INSERT OR REPLACE INTO papers(id, student_id, created_at, payload) VALUES (?,?,?,?)",
            (
                paper_id,
                paper.get("student_id", ""),
                paper.get("created_at", ""),
                json.dumps(paper, ensure_ascii=False),
            ),
        )
        self.conn.commit()
        return paper_id

    def save_variants(self, question_id: str, variants: list[dict]) -> None:
        for variant in variants:
            self.conn.execute(
                "INSERT OR REPLACE INTO variants(id, question_id, created_at, payload)"
                " VALUES (?,?,?,?)",
                (
                    variant["id"],
                    question_id,
                    variant.get("created_at", ""),
                    json.dumps(variant, ensure_ascii=False),
                ),
            )
        self.conn.commit()

    def variants_of(self, question_id: str) -> list[dict]:
        rows = self.conn.execute(
            "SELECT payload FROM variants WHERE question_id=? ORDER BY created_at",
            (question_id,),
        ).fetchall()
        return [json.loads(row["payload"]) for row in rows]

    def student_stats(self, student_id: str) -> dict:
        row = self.conn.execute(
            "SELECT COUNT(*) AS n, COALESCE(SUM(earned),0) AS earned,"
            " COALESCE(SUM(total),0) AS total FROM attempts WHERE student_id=?",
            (student_id,),
        ).fetchone()
        return {
            "attempts": row["n"],
            "earned": round(row["earned"], 1),
            "total": round(row["total"], 1),
            "rate": round(row["earned"] / row["total"], 3) if row["total"] else 0.0,
        }

    def reset_student(self, student_id: str) -> None:
        self.conn.execute("DELETE FROM attempts WHERE student_id=?", (student_id,))
        self.conn.execute("DELETE FROM mastery WHERE student_id=?", (student_id,))
        self.conn.execute("DELETE FROM papers WHERE student_id=?", (student_id,))
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()
