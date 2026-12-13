# -*- coding: utf-8 -*-
"""GeoDoctor：高中人文地理综合题备考诊断与训练闭环。"""

__version__ = "0.1.0"

from .diagnose import DiagnoseEngine, diagnose  # noqa: F401
from .mastery import MasteryTracker  # noqa: F401
from .models import Diagnosis, Question, RubricPoint  # noqa: F401
from .paper import PaperAssembler  # noqa: F401
from .similar import QuestionIndex, search_similar  # noqa: F401
from .store import Store  # noqa: F401
from .tagger import tag_question  # noqa: F401
from .taxonomy import Taxonomy, load_taxonomy  # noqa: F401
from .variant import VariantGenerator, generate_variants  # noqa: F401

__all__ = [
    "Diagnosis",
    "DiagnoseEngine",
    "MasteryTracker",
    "PaperAssembler",
    "Question",
    "QuestionIndex",
    "RubricPoint",
    "Store",
    "Taxonomy",
    "VariantGenerator",
    "diagnose",
    "generate_variants",
    "load_taxonomy",
    "search_similar",
    "tag_question",
]
