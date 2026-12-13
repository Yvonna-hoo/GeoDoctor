# -*- coding: utf-8 -*-
"""本地 OCR：优先用 Windows.Media.Ocr（支持中文），不消耗模型 Token。

Windows OCR 的 Lines.Text 会在汉字之间插空格，这里做中文空格清理；
数字之间的“一”常是 OCR 对破折号的误识，做有限替换。
"""
from __future__ import annotations

import base64
import binascii
import re
import subprocess
import uuid
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
OCR_DIR = PROJECT_ROOT / "data" / "_ocr"
SCRIPT = Path(__file__).resolve().parent / "ocr_windows.ps1"
POWERSHELL = Path(r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe")


class OcrError(RuntimeError):
    pass


def decode_data_url(data_url: str) -> bytes:
    if not data_url.startswith("data:image/"):
        raise OcrError("图片必须是 data:image/... 的 base64 格式")
    try:
        _, encoded = data_url.split(",", 1)
        return base64.b64decode(encoded, validate=False)
    except (ValueError, binascii.Error) as exc:
        raise OcrError("图片数据不是合法 base64") from exc


def normalize_ocr_text(text: str) -> str:
    text = (text or "").replace("\u3000", " ").replace("\r\n", "\n").replace("\r", "\n")
    # 汉字之间的空格
    text = re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])", "", text)
    # 汉字与中文标点之间的空格
    text = re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[，。；：、（）“”《》！？])", "", text)
    text = re.sub(r"(?<=[，。；：、（）“”《》！？])\s+(?=[\u4e00-\u9fff])", "", text)
    # OCR 常把区间破折号识别成“一”
    text = re.sub(r"(?<=\d)\s*一\s*(?=\d)", "—", text)
    # 行内多余空格折叠，但保留英文单词之间的空格
    text = re.sub(r"[ \t]+", " ", text)
    lines = [line.strip() for line in text.split("\n")]
    return "\n".join(line for line in lines if line).strip()


def ocr_with_windows(image_bytes: bytes, timeout: int = 60) -> str:
    if not SCRIPT.is_file() or not POWERSHELL.is_file():
        raise OcrError("本机没有可用的 Windows OCR")
    OCR_DIR.mkdir(parents=True, exist_ok=True)
    token = uuid.uuid4().hex[:10]
    image_path = OCR_DIR / f"{token}.jpg"
    out_path = OCR_DIR / f"{token}.txt"
    try:
        image_path.write_bytes(image_bytes)
        result = subprocess.run(
            [
                str(POWERSHELL),
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(SCRIPT),
                "-ImagePath",
                str(image_path),
                "-OutPath",
                str(out_path),
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=timeout,
        )
        if result.returncode != 0 or not out_path.is_file():
            raise OcrError("Windows OCR 执行失败")
        text = normalize_ocr_text(out_path.read_text(encoding="utf-8", errors="ignore"))
        if not text:
            raise OcrError("没有识别到文字，请换更清晰的照片或手动粘贴")
        return text
    except subprocess.TimeoutExpired as exc:
        raise OcrError("Windows OCR 超时") from exc
    finally:
        image_path.unlink(missing_ok=True)
        out_path.unlink(missing_ok=True)
