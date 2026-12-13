# -*- coding: utf-8 -*-
"""掌握度追踪：细粒度采分维度上的 Elo + 遗忘衰减。

为什么不用简单正确率：
- 不同题目难度不同，正确率不可比 → Elo 引入题目难度 b；
- 一次诊断会同时给出多个维度的强弱信号 → 按分值加权更新；
- 学生会遗忘 → 用指数衰减把“很久没练”的掌握度拉回均值。

掌握度对外输出 0~1，同时保留 theta、命中/遗漏次数、连续遗漏，供组卷排序。
"""
from __future__ import annotations

import datetime as _dt
import math

from .models import Diagnosis, Question
from .store import Store

INIT_THETA = 1000.0
SCALE = 120.0
FORGET_TAU_DAYS = 60.0


def _now() -> _dt.datetime:
    return _dt.datetime.now()


def theta_to_mastery(theta: float) -> float:
    return 1.0 / (1.0 + math.exp(-(theta - INIT_THETA) / SCALE))


def effective_theta(theta: float, last_seen: str | None, now: _dt.datetime | None = None) -> float:
    if not last_seen:
        return theta
    now = now or _now()
    try:
        seen = _dt.datetime.fromisoformat(last_seen)
    except ValueError:
        return theta
    days = max(0.0, (now - seen).total_seconds() / 86400.0)
    return INIT_THETA + (theta - INIT_THETA) * math.exp(-days / FORGET_TAU_DAYS)


def status_of(mastery: float, attempts: int) -> str:
    if attempts == 0:
        return "未测"
    if mastery < 0.45:
        return "薄弱"
    if mastery < 0.7:
        return "待巩固"
    return "已掌握"


class MasteryTracker:
    def __init__(self, store: Store):
        self.store = store

    # ---------- 更新 ----------
    def update(self, diagnosis: Diagnosis, question: Question) -> list[dict]:
        rows = self.store.mastery_rows(diagnosis.student_id)
        # 同一维度在一道题里可能有多个采分点：按分值加权合并为一次观测，
        # 否则 attempts 会被同一道题重复计数。
        grouped: dict[str, list] = {}
        for point in diagnosis.points:
            grouped.setdefault(point.dimension, []).append(point)

        updates: list[dict] = []
        for dimension, points in grouped.items():
            total_weight = sum(p.weight for p in points) or 1.0
            credit = sum(p.credit * p.weight for p in points) / total_weight
            max_weight = max(p.weight for p in points)

            row = dict(rows.get(dimension) or {})
            theta = float(row.get("theta", INIT_THETA))
            attempts = int(row.get("attempts", 0))
            hits = int(row.get("hits", 0))
            misses = int(row.get("misses", 0))
            streak = int(row.get("streak", 0))

            item_b = INIT_THETA + (question.difficulty - 3) * 80.0
            expected = 1.0 / (1.0 + 10 ** ((item_b - theta) / 400.0))
            k = 24.0 + 8.0 * min(max_weight, 3.0)
            theta = theta + k * (credit - expected)
            theta = min(1600.0, max(400.0, theta))

            attempts += 1
            if credit >= 0.75:
                hits += 1
                streak = 0
            else:
                misses += 1
                streak += 1

            new_row = {
                "theta": theta,
                "attempts": attempts,
                "hits": hits,
                "misses": misses,
                "streak": streak,
                "last_seen": diagnosis.created_at,
            }
            self.store.upsert_mastery(diagnosis.student_id, dimension, new_row)
            updates.append(
                {
                    "dimension": dimension,
                    "delta": round(theta - float(row.get("theta", INIT_THETA)), 2),
                    "credit": round(credit, 3),
                    **new_row,
                }
            )
        return updates

    # ---------- 快照 ----------
    def snapshot(self, student_id: str) -> list[dict]:
        rows = self.store.mastery_rows(student_id)
        now = _now()
        result: list[dict] = []
        for dimension, row in rows.items():
            theta = float(row["theta"])
            eff = effective_theta(theta, row.get("last_seen"), now)
            mastery = theta_to_mastery(eff)
            attempts = int(row["attempts"])
            last_seen = row.get("last_seen")
            days = None
            if last_seen:
                try:
                    days = round((now - _dt.datetime.fromisoformat(last_seen)).total_seconds() / 86400, 1)
                except ValueError:
                    days = None
            result.append(
                {
                    "dimension": dimension,
                    "mastery": round(mastery, 4),
                    "theta": round(theta, 1),
                    "theta_effective": round(eff, 1),
                    "attempts": attempts,
                    "hits": int(row["hits"]),
                    "misses": int(row["misses"]),
                    "miss_rate": round(int(row["misses"]) / attempts, 3) if attempts else 0.0,
                    "streak": int(row["streak"]),
                    "last_seen": last_seen,
                    "days_since": days,
                    "status": status_of(mastery, attempts),
                }
            )
        result.sort(key=lambda item: (item["attempts"] == 0, item["mastery"]))
        return result

    def weak(self, student_id: str, limit: int = 5) -> list[dict]:
        return [row for row in self.snapshot(student_id) if row["attempts"]][:limit]

    def module_snapshot(self, student_id: str, taxonomy) -> list[dict]:
        by_dim = {row["dimension"]: row for row in self.snapshot(student_id)}
        output: list[dict] = []
        for module in taxonomy.modules.values():
            values = []
            for dimension in taxonomy.dimensions.values():
                if dimension["id"] not in module.get("dimension_ids", []):
                    continue
                row = by_dim.get(dimension["code"])
                if row and row["attempts"]:
                    values.append(row["mastery"])
            output.append(
                {
                    "module": module["name"],
                    "module_id": module["id"],
                    "tested_dimensions": len(values),
                    "mastery": round(sum(values) / len(values), 4) if values else None,
                }
            )
        output.sort(key=lambda item: (item["mastery"] is None, item["mastery"] or 0))
        return output

    def graph(self, student_id: str, taxonomy) -> dict:
        """输出 ECharts graph 可直接消费的 nodes/links。"""
        snapshot = {row["dimension"]: row for row in self.snapshot(student_id)}
        nodes: list[dict] = []
        links: list[dict] = []
        for module in taxonomy.modules.values():
            module_values = [
                snapshot[d["code"]]["mastery"]
                for d in taxonomy.dimensions.values()
                if d["id"] in module.get("dimension_ids", []) and d["code"] in snapshot
            ]
            nodes.append(
                {
                    "id": module["id"],
                    "name": module["name"],
                    "category": 0,
                    "value": round(sum(module_values) / len(module_values), 3) if module_values else 0.5,
                    "symbolSize": 34,
                }
            )
            for dim in taxonomy.dimensions.values():
                if dim["id"] not in module.get("dimension_ids", []):
                    continue
                row = snapshot.get(dim["code"])
                if not row:
                    continue
                nodes.append(
                    {
                        "id": dim["code"],
                        "name": dim["code"],
                        "category": 1 if dim["group"] == "自然" else 2,
                        "value": row["mastery"],
                        "symbolSize": 10 + row["mastery"] * 14,
                        "attempts": row["attempts"],
                    }
                )
                links.append({"source": module["id"], "target": dim["code"]})
        return {
            "categories": [{"name": "要素模块"}, {"name": "自然维度"}, {"name": "社科维度"}],
            "nodes": nodes,
            "links": links,
            "legend": {"薄弱": 0.45, "待巩固": 0.7},
        }
