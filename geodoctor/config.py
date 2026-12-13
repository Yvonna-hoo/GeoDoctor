# -*- coding: utf-8 -*-
"""路径与运行配置。"""
from __future__ import annotations

import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("GEO_DOCTOR_DATA", str(PROJECT_ROOT / "data")))
DB_PATH = Path(os.environ.get("GEO_DOCTOR_DB", str(DATA_DIR / "geodoctor.db")))
TAXONOMY_PATH = DATA_DIR / "taxonomy.json"
QUESTIONS_PATH = DATA_DIR / "questions.json"
# AI 生成题单独存放，绝不与真题混库
GENERATED_PATH = DATA_DIR / "questions_generated.json"
