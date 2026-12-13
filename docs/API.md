# API 文档

GeoDoctor 提供两种调用方式：

1. **CLI + JSON**：所有命令支持 `--json`，适合 Skill、工作流、前端调用；
2. **Python API**：直接 import 领域模块，适合二次开发。

无网络、无数据库迁移、无第三方依赖。

## 1. CLI

```bash
python -m geodoctor <command> [options]
```

全局参数：

| 参数 | 说明 |
| --- | --- |
| `--db PATH` | SQLite 路径，默认 `data/geodoctor.db` |
| `--version` | 版本号 |

### 1.1 `init`

初始化数据库、写入题库、校验评分细则。

```bash
python -m geodoctor init
```

输出标签体系规模、题库题量/总分、校验问题列表。

### 1.2 `list`

```bash
python -m geodoctor list [--module M-AGRI]
```

### 1.3 `tags`

```bash
python -m geodoctor tags --qid Q-AG-001 [--json]
```

JSON：

```json
{
  "modules": ["M-AGRI"],
  "module_names": ["农业"],
  "type": "区位分析",
  "dimensions": ["自然-气候", "自然-地形", "自然-土壤", "社科-市场", "社科-交通"],
  "dimension_count": 5,
  "point_count": 5,
  "constraints": {"angle": [], "polarity": "优势", "region": "滇南某县"},
  "difficulty": 3,
  "total_score": 10,
  "confidence": 0.98,
  "warnings": []
}
```

### 1.4 `similar`

```bash
# 以题库中的题为查询
python -m geodoctor similar --qid Q-AG-001 -n 5 --json

# 以一段题目/描述为查询
python -m geodoctor similar --text "某地发展咖啡种植的区位优势" -n 5 --json
```

JSON：

```json
{
  "query": "Q-AG-001",
  "hits": [
    {
      "question": {"id": "Q-IND-001", "title": "...", "...": "..."},
      "score": 0.354,
      "structure_score": 0.567,
      "text_similarity": 0.12,
      "dimension_overlap": 0.4,
      "type_match": true,
      "shared_dimensions": ["社科-交通", "社科-市场"],
      "extra_dimensions": ["社科-产业基础", "社科-政策"],
      "reasons": ["共享采分维度：社科-交通、社科-市场", "同设问类型：区位分析"]
    }
  ]
}
```

排序权重：设问类型 0.22、共享维度 0.30、要素模块 0.08、文本 0.40。
`--qid` 与 `--text` 互斥且必填其一。

### 1.5 `diagnose`

```bash
python -m geodoctor diagnose --qid Q-AG-001 --student s001 \
  --answer "①这里天气热、雨水多……" [--json] [--no-save]
```

也可用 `--file answer.txt`。默认写台账并更新掌握度；`--no-save` 只诊断。

JSON 关键字段：

```json
{
  "question_id": "Q-AG-001",
  "student_id": "s001",
  "tags": {"modules": ["M-AGRI"], "type": "区位分析"},
  "earned": 4.75,
  "total": 10,
  "rate": 0.475,
  "coverage": 0.475,
  "points": [
    {
      "point_id": "Q-AG-001-R1",
      "dimension": "自然-气候",
      "weight": 3,
      "credit": 0.75,
      "status": "partial",
      "role": "condition",
      "evidence": [{"clause": "这里天气热，雨水多", "score": 0.78, "terms": []}]
    }
  ],
  "misreads": [{"code": "E1", "name": "审题偏差", "detail": "…", "evidence": "…", "advice": "…"}],
  "term_issues": [{"dimension": "自然-气候", "suggestion": "…"}],
  "logic_issues": [],
  "next_actions": ["补强「社科-市场」…"],
  "mastery_updates": [{"dimension": "自然-气候", "delta": 12.3, "attempts": 1}]
}
```

`status`：`hit` / `partial` / `miss`。
`role`：`condition` / `measure` / `impact`。
`misreads[].code`：E1 审题、E4 维度错配、E6 照抄材料。

### 1.6 `variant`

```bash
python -m geodoctor variant --qid Q-AG-001 -n 3 [--json] [--llm]
```

JSON 为变式数组，每个元素：

```json
{
  "id": "V-Q-AG-001-01",
  "question_id": "Q-AG-001",
  "title": "…（变式1｜猕猴桃）",
  "material": "…",
  "prompt": "问题：…",
  "rubric": [{"dimension": "自然-气候", "weight": 3, "statement": "…"}],
  "transfer_note": "母题采分链：…",
  "validation": {
    "passed": true,
    "checks": {
      "dimensions_equal": {"passed": true, "detail": "…"},
      "type_equal": {"passed": true, "detail": "…"},
      "weights_equal": {"passed": true, "detail": "…"},
      "context_changed": {"passed": true, "detail": "…"},
      "no_answer_leak": {"passed": true, "detail": "…"},
      "module_consistent": {"passed": true, "detail": "…"}
    }
  }
}
```

**只有 `validation.passed == true` 的变式才可用。**

### 1.7 `paper`

```bash
python -m geodoctor paper --student s001 -n 6 --minutes 45 [--json]
```

JSON：

```json
{
  "id": "P-…",
  "student_id": "s001",
  "strategy": "greedy-weighted-coverage",
  "items": [
    {
      "question_id": "Q-REGION-001",
      "title": "…",
      "module": ["区域发展"],
      "type": "原因分析",
      "score": 10,
      "minutes": 9,
      "dimensions": [{"dimension": "社科-市场", "mastery": 0.43, "status": "薄弱"}],
      "reason": "覆盖待补维度：社科-市场（43%）…"
    }
  ],
  "summary": {
    "questions": 6,
    "total_score": 52,
    "total_minutes": 47,
    "weak_covered": 16,
    "weak_dimensions": 18,
    "weak_coverage_rate": 0.889
  }
}
```

### 1.8 `mastery` / `graph`

```bash
python -m geodoctor mastery --student s001 [--json]
python -m geodoctor graph --student s001 --out data/graph.json
```

`mastery --json` 返回：

```json
{
  "student": "s001",
  "stats": {"attempts": 4, "earned": 23.75, "total": 36, "rate": 0.66},
  "dimensions": [
    {
      "dimension": "社科-市场",
      "mastery": 0.43,
      "theta": 960.2,
      "attempts": 2,
      "hits": 0,
      "misses": 2,
      "miss_rate": 1.0,
      "streak": 2,
      "status": "薄弱"
    }
  ],
  "modules": [{"module": "农业", "mastery": 0.58}]
}
```

`graph` 输出 ECharts `graph` 可直接消费的 `nodes` / `links`。

### 1.9 `demo`

```bash
python -m geodoctor demo [--student demo] [--keep]
```

默认重置 demo 学生并跑完整闭环；`--keep` 保留历史。

### 1.10 `web`（本地学生端）

```bash
python -m geodoctor web --host 127.0.0.1 --port 8765 [--open]
```

启动后访问 `http://127.0.0.1:8765`。页面与 CLI 共用同一套领域逻辑，HTTP 路由：

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/health` | 服务状态、题库数、模型是否配置（不返回 Key） |
| GET | `/api/questions` | 题库公共字段（不含评分细则/参考答案） |
| GET | `/api/mastery?student=` | 掌握度快照 |
| GET | `/api/history?student=&limit=` | 历史记录（含题型/模块/薄弱维度） |
| POST | `/api/config` | `{base_url, model, api_key}` → 测试并切换模型连接（仅进程内） |
| POST | `/api/diagnose` | `{qid, answer, student}` 或 `{qid, choice, student}` → 诊断 + 掌握度更新 |
| POST | `/api/paper_diagnose` | `{question_text, answer, student}` → 题库外/整卷单题诊断 |
| POST | `/api/ocr` | `{image}` data URL → Windows 本地 OCR / 视觉模型转写 |
| POST | `/api/similar` | `{qid}` 或 `{text}` + `n` → 同类题 |
| POST | `/api/variant` | `{qid, n, llm}` → 变式（不返回评分细则） |
| POST | `/api/paper` | `{student, n, minutes}` → 诊断卷 |
| POST | `/api/feedback` | `{qid, answer, student}` → AI/规则讲评 |
| POST | `/api/reset` | `{student}` → 清空该学生记录 |

设计约束：诊断前不向浏览器返回 `rubric` / `model_answer`；诊断后才在报告里展开参考答案。

## 2. Python API

```python
from geodoctor import (
    Store, Taxonomy, DiagnoseEngine, tag_question,
    VariantGenerator, PaperAssembler, MasteryTracker, QuestionIndex,
)
from geodoctor.config import TAXONOMY_PATH, QUESTIONS_PATH
from geodoctor.models import Question
import json

taxonomy = Taxonomy.load(TAXONOMY_PATH)
store = Store("data/geodoctor.db")
questions = [Question.from_dict(item) for item in
             json.loads(QUESTIONS_PATH.read_text(encoding="utf-8"))["questions"]]
store.seed(questions)

question = store.get_question("Q-AG-001")
diagnosis = DiagnoseEngine(taxonomy).run(question, "学生作答……", student_id="s001")
store.add_attempt(diagnosis)
MasteryTracker(store).update(diagnosis, question)

hits = QuestionIndex(store.questions(), taxonomy).search(question=question, k=3)
variants = VariantGenerator(taxonomy).generate(question, n=3)
paper = PaperAssembler(taxonomy, store).assemble("s001", n=6)
```

主要类：

| 类 | 职责 |
| --- | --- |
| `Taxonomy` | 加载/校验标签体系，维度归一化，模块/设问推断 |
| `Store` | SQLite 题库、作答、掌握度、试卷、变式 |
| `DiagnoseEngine` | 单题诊断，返回 `Diagnosis` |
| `QuestionIndex` | 同类题检索 |
| `VariantGenerator` | 变式生成 + 六项校验 |
| `PaperAssembler` | 加权贪心组卷 |
| `MasteryTracker` | Elo 更新、快照、模块聚合、知识图谱 |

## 3. 错误与边界

| 情况 | 行为 |
| --- | --- |
| 题库为空 | `paper` 抛 `ValueError` |
| 未知 qid | CLI 以 `SystemExit` 退出并提示 `list` |
| 空作答 | CLI 拒绝诊断 |
| 无 `variant_spec` | `variant` 抛 `ValueError`，不临时编题 |
| LLM 未配置 | `--llm` 自动退化为模板变式；不报错 |
| LLM 输出非法 JSON | `LLMError`，调用方回退 |

## 4. 版本

当前 `0.1.0`。JSON 字段遵循“只增不改”原则；破坏性变更升 minor 版本。
