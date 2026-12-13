---
name: geodoctor
description: 高中人文地理综合题备考诊断与训练闭环：三层标签识题、采分维度诊断、同维度变式、薄弱维度组卷、掌握度追踪。Use when a student submits a human-geography constructed-response answer and asks where points were lost, requests variant practice, or needs a personalized diagnostic paper.
---

# GeoDoctor 人文地理备考诊断师

面向高中地理综合题的**诊断型** Skill：不先给答案，先判断学生作答命中了哪些采分维度、漏了哪些、哪里审题跑偏，再据此生成同维度变式、组诊断卷、更新掌握度。

适用对象：高中生（备考）、地理教师（讲评与组卷）、教研员（题库与评分细则维护）。

## 何时使用

- 学生贴出「题目 + 自己的作答」，问“为什么扣分/怎么提分”。
- 教师需要按班级薄弱采分维度组一份诊断卷。
- 需要基于某道母题生成“换情境、不换采分逻辑”的变式题。
- 需要查看某学生的细粒度掌握度画像与知识图谱。
- 需要把新题录入题库并校验评分细则是否自洽。

## 铁律（必须遵守）

1. **先诊断，后讲评。** 未运行 `diagnose` 前，不得给出参考答案、范文或泛泛点评。
2. **每条结论必须有证据。** 命中要引用学生原句；遗漏要指出缺失的采分维度；审题偏差要给出触发句。
3. **不编造采分点。** 一律以 `data/questions.json` 的 `rubric` 为准。新题先按结构登记并跑 `init` 校验，再诊断。
4. **LLM 只提议，规则做裁决。** 变式情境改写、讲评话术可以由模型生成，但采分维度、分值、判定结果必须以 CLI 的 JSON 为准。
5. **不做“搜题工具”。** 学生只问题目时，先引导其提交作答；确实只要参考答案，再明确标注“以下是参考答案，不是诊断”。
6. **不虚构学情。** 掌握度、遗漏率、组卷理由全部来自本地 SQLite 台账；没有记录就说“暂无数据”。

## 五步闭环

所有命令在**本 Skill 根目录**执行（即 `SKILL.md` 所在目录）。Python 3.10+，零第三方依赖。

### 1. 识题：三层标签

```bash
python -m geodoctor tags --qid Q-AG-001 --json
```

返回 `modules`（要素模块）、`type`（设问类型）、`dimensions`（采分维度）、
`constraints`（限定角度/极性/复合设问）、`confidence`。
若 `confidence < 0.75` 或 `warnings` 非空，先向用户确认题目模块，不要硬判。

题库里没有的新题：按 `data/questions.json` 的结构补一条（`rubric` 每个采分点必须有
`dimension / weight / statement / keywords / aliases / terms`），然后：

```bash
python -m geodoctor init
```

分值合计不一致、维度不在标签体系内都会报错；修到通过为止。

### 2. 诊断：采分维度对位

```bash
python -m geodoctor diagnose --qid Q-AG-001 --student s001 --json \
  --answer "①这里天气热、雨水多，适合咖啡生长；②山多坡地，不积水；③红土呈酸性。"
```

也可 `--file answer.txt`。关键字段：

| 字段 | 含义 | 怎么用 |
| --- | --- | --- |
| `earned / total / rate` | 得分与得分率 | 先报分，再解释 |
| `coverage` | 采分覆盖率（按分值加权） | 与得分率一致，用于说明“不是全不会，是维度缺” |
| `points[].status` | `hit / partial / miss` | 分三组讲评，不要逐句复述 |
| `points[].evidence[].clause` | 学生原句 | 命中/半中都必须引用 |
| `misreads[]` | E1 审题、E4 模块错配、E6 照抄材料 | 这是“诊断”相对“批改”的增量 |
| `term_issues[]` | 意思对但术语不达标 | 给出建议术语，不扣分但影响上限 |
| `logic_issues[]` | 名词罗列、缺“条件→影响”链 | 给一个改写示范 |
| `next_actions[]` | 下一步练什么 | 直接转述，不要另造建议 |

讲评顺序固定：**得分 → 命中（证据）→ 半中（差什么）→ 遗漏（维度）→ 审题偏差 → 术语/逻辑 → 下一步**。
不要先讲标准答案。

### 2.5 找同类题（可选，先于变式）

```bash
python -m geodoctor similar --qid Q-AG-001 -n 5 --json
python -m geodoctor similar --text "某地发展咖啡种植的区位优势" -n 5 --json
```

排序依据是「设问类型 + 共享采分维度 + 要素模块 + 文本相似度」的加权，不是纯文本相似。
每条结果都会给出 `shared_dimensions`、`extra_dimensions` 和 `reasons`，讲评时直接引用。

使用顺序：**先检索题库，检索不到同维度题，再走变式生成**。检索结果只是“同类题入口”，
不能替代诊断结论；不要因为找到相似题就跳过 `diagnose`。

### 3. 同维度变式

```bash
python -m geodoctor variant --qid Q-AG-001 -n 3 --json
```

每个变式都带 `validation.checks`，六项硬校验：维度集合、设问类型、分值权重、情境确已变化、
无评分细则泄漏、模块一致。**只使用 `validation.passed == true` 的变式。**
`transfer_note` 说明母题采分链，讲评时用它点明“这题和母题考的是同一套逻辑”。

没有 `variant_spec` 的题不能生成变式，如实说明，不要临时编题。

### 4. 组卷：薄弱维度贪心覆盖

```bash
python -m geodoctor paper --student s001 -n 6 --minutes 45 --json
```

组卷约束：模块 ≤2 题、同设问类型 ≤2 题、总时长 ≤ 目标×1.2、不重复。
`items[].reason` 已给出“覆盖哪些薄弱维度、当前掌握度”，直接用于向学生解释为什么推这几题。
`summary.weak_coverage_rate` 是待补维度覆盖率，低于 0.6 时提示题库覆盖不足。

### 5. 掌握度：细粒度画像

```bash
python -m geodoctor mastery --student s001 --json
python -m geodoctor graph --student s001 --out data/graph.json
```

掌握度是 Elo（题目难度校正）+ 遗忘衰减（60 天半衰期）后的 0~1 值，
`status` 为 `未测 / 薄弱 / 待巩固 / 已掌握`。讲评时用“维度 + 掌握度 + 遗漏率”，不要只报总分。

## 报告输出模板

诊断报告（终端已由 `report.py` 渲染，网页/对话可按此结构复述）：

```text
【识题】模块：农业｜设问：区位分析｜采分维度 5 个｜复合设问：无
【得分】4.75 / 10（48%）｜等级：待提升｜采分覆盖率：48%
【命中】自然-土壤（1分）：“红土呈酸性…”
【半中】自然-气候（3分，得2.2分）：“天气热、雨水多…”→ 未用“水热条件优越”
【遗漏】社科-市场（2分）、社科-交通（2分）
【审题】无
【术语】气候、地形两处口语化
【下一步】1) 补市场维度… 2) 补交通维度… 3) 术语升级…
```

变式与组卷直接引用 JSON 中的 `transfer_note` / `items[].reason`，不要改写数字。

## 复合设问

`tags.constraints.compound` 非空时（如「分析原因，并说明意义」），必须**分段讲评**：
先确认学生是否两部分都作答，再分别统计命中。只答一半时，明确说“另一半未作答”，
而不是笼统说“要点不全”。

## 失败与回退

| 情况 | 处理 |
| --- | --- |
| 未配置 `GEO_LLM_API_KEY` | 规则路径完整可用；**不要声称调用了大模型**。`--llm` 仅在配置后启用 |
| 题目 ID 不存在 | `python -m geodoctor list` 查题库；不要猜测或临时造题 |
| 学生作答为空 | 要求补充作答；空答案不产生诊断 |
| `init` 报分值不一致 | 按提示改 `rubric` 权重；不改标签体系来“凑分” |
| 变式校验不通过 | 丢弃该变式并说明原因；不要绕过校验 |
| 组卷题量不足 | 如实说明题库覆盖不足，给出已选题目与缺口维度 |

## 数据与隐私

- 题库与台账均在本地：`data/geodoctor.db`（SQLite），不自动上传。
- 仅当显式配置 `GEO_LLM_API_KEY` 并加 `--llm` 时，才会把题目/情境发送到所配模型服务。
- 学生作答属于学习数据，展示时避免附带真实姓名、学校等身份信息。

## 文件导航

- `data/taxonomy.json`：三层标签体系（8 模块 / 23 维度 / 8 设问 / 7 失分类型）
- `data/questions.json`：题库与评分细则（含变式模板）
- `geodoctor/diagnose.py`：诊断引擎（证据匹配、审题偏差、术语/逻辑）
- `geodoctor/similar.py`：同类题检索（标签 + 文本混合排序）
- `geodoctor/variant.py`：变式生成与六项校验
- `geodoctor/paper.py`：贪心组卷
- `geodoctor/mastery.py`：Elo + 遗忘衰减
- `geodoctor/web.py` + `geodoctor/web_assets/`：学生端本地演示页（`python -m geodoctor web`）
- `docs/DESIGN.md`：算法与数据模型细节
- `docs/API.md`：CLI/Python API 与 JSON 契约
- `docs/PLATFORM.md`：联通 AI 平台 / 上海智慧教育平台接入
- `docs/COMPETITION.md`：赛项评分项 → 证据映射
