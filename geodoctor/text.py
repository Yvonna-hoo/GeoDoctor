# -*- coding: utf-8 -*-
"""中文文本处理：归一化、切分、n-gram 相似度、否定识别。

不引入分词/向量依赖：Skill 需要能在 EduWork 桌面端离线跑通。
中文按字符 bigram 做模糊匹配，配合关键词/别名/术语三级词表，
在“召回口语化表述”和“避免误判”之间取平衡。
"""
from __future__ import annotations

import re
import unicodedata

SENTENCE_SPLIT = re.compile(r"[。！？!?；;\n]+")
CLAUSE_SPLIT = re.compile(r"[，,、]+")
CIRCLED = "①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳"
NUMBER_PREFIX = re.compile(
    rf"^\s*(?:[{CIRCLED}]|(?:第?[一二三四五六七八九十]+[是、，,．.]?)|(?:\(?\d{{1,2}}\)?[、，,．.]))\s*"
)
PUNCT = re.compile(r"[\s，,。；;：:、！？!?（）()\[\]【】“”\"'‘’—\-·…]+")

NEGATORS = ("没有", "难以", "缺乏", "缺少", "不足", "不能", "无法", "并未", "未", "无", "不")
NEGATION_EXCEPTIONS = "断仅但光过久少"


def normalize(text: str) -> str:
    """全角转半角、去空白、英文小写；保留中文标点供切分使用。"""
    if not text:
        return ""
    text = unicodedata.normalize("NFKC", text)
    text = text.replace("\u3000", " ")
    text = re.sub(r"[ \t\r\f\v]+", "", text)
    # NFKC 会把中文标点转成半角，展示时还原，避免诊断证据句“中西混排”
    text = text.replace(",", "，").replace(";", "；").replace(":", "：")
    return text.strip()


def compact(text: str) -> str:
    """仅保留文字与数字，用于相似度计算。"""
    return PUNCT.sub("", normalize(text)).lower()


def split_clauses(answer: str) -> list[str]:
    """把学生作答切成“可判定的语义单元”。

    优先级：编号项 → 句号/分号 → 逗号（仅当分句过长）。
    关键细节：编号切分必须在 NFKC 归一化之前完成，否则 ① 会被转成 1，
    与“18℃”“1.5 倍”之类的数字混在一起，切出来的证据句会带脏前缀。
    """
    if not answer or not answer.strip():
        return []
    text = answer.strip().replace("\u3000", " ").replace("．", "。")
    # 编号前插入换行：① ② …；1. 1、；（1）
    text = re.sub(rf"(?<!^)(?=[{CIRCLED}])", "\n", text)
    text = re.sub(r"(?<!^)(?=[（(]\d{1,2}[）)])", "\n", text)
    text = re.sub(r"(?<!^)(?<![0-9])(?=\d{1,2}[、．.](?!\d))", "\n", text)

    raw_units: list[str] = []
    for sentence in SENTENCE_SPLIT.split(text):
        sentence = sentence.strip()
        if not sentence:
            continue
        sentence = NUMBER_PREFIX.sub("", sentence).strip()
        if not sentence:
            continue
        pieces = [p for p in CLAUSE_SPLIT.split(sentence) if p.strip()]
        if len(pieces) <= 1:
            raw_units.append(sentence)
            continue
        buffer = ""
        for piece in pieces:
            buffer = f"{buffer}，{piece}" if buffer else piece
            if len(compact(buffer)) >= 18:
                raw_units.append(buffer)
                buffer = ""
        if buffer:
            raw_units.append(buffer)

    clauses: list[str] = []
    for unit in raw_units:
        unit = NUMBER_PREFIX.sub("", normalize(unit)).strip(" ，,。；;：:")
        if len(compact(unit)) >= 2:
            clauses.append(unit)
    return clauses


def ngrams(text: str, n: int = 2) -> set[str]:
    text = compact(text)
    if len(text) < n:
        return {text} if text else set()
    return {text[i : i + n] for i in range(len(text) - n + 1)}


def dice(a: str, b: str) -> float:
    """字符 bigram Dice 系数，0~1。"""
    ga, gb = ngrams(a), ngrams(b)
    if not ga or not gb:
        return 0.0
    return 2 * len(ga & gb) / (len(ga) + len(gb))


def contains(text: str, term: str) -> bool:
    return bool(term) and compact(term) in compact(text)


def find_terms(text: str, terms: list[str]) -> list[str]:
    return [t for t in terms if contains(text, t)]


def _is_negated_at(text: str, index: int) -> bool:
    prefix = text[max(0, index - 4) : index]
    for neg in NEGATORS:
        pos = prefix.rfind(neg)
        if pos == -1:
            continue
        between = prefix[pos + len(neg) :]
        if len(between) > 2:
            continue
        if neg == "不" and between == "" and pos > 0:
            before = prefix[max(0, pos - 1) : pos]
            if before in NEGATION_EXCEPTIONS:
                continue
        return True
    return False


def is_negated(text: str, term: str) -> bool:
    """判断 term 在 text 中是否处于否定语境（“没有市场”“缺水”）。"""
    if not term:
        return False
    hay, needle = compact(text), compact(term)
    start = 0
    while True:
        index = hay.find(needle, start)
        if index == -1:
            return False
        if _is_negated_at(hay, index):
            return True
        start = index + len(needle)


def count_markers(text: str, markers: list[str]) -> int:
    """统计某类话语标记的出现次数（同一标记只计一次）。"""
    hay = compact(text)
    return sum(1 for marker in markers if compact(marker) and compact(marker) in hay)


def has_logic(text: str, connectives: list[str]) -> bool:
    return count_markers(text, connectives) > 0


def first_match(text: str, terms: list[str]) -> tuple[str, int]:
    hay = compact(text)
    best, best_index = "", -1
    for term in terms:
        index = hay.find(compact(term))
        if index != -1 and (best_index == -1 or index < best_index):
            best, best_index = term, index
    return best, best_index


def strip_punct(text: str) -> str:
    return PUNCT.sub("", text)
