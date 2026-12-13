# 题库与评分细则编写指南

GeoDoctor 的诊断质量由 `questions.json` 的评分细则决定。新增题目请严格按下面的约定，
否则 `python -m geodoctor init` 会报错，或诊断结果不可解释。

## 1. 题目字段

```jsonc
{
  "id": "Q-AG-002",                    // 全局唯一，建议 Q-模块-序号
  "title": "……",                       // 短标题，用于列表/组卷
  "source": "原创题 / 改编自……",        // 来源必须可交代
  "modules": ["M-AGRI"],               // 必须是 taxonomy.modules 的 id
  "type": "区位分析",                   // 必须是 taxonomy.question_types 的 name
  "difficulty": 3,                     // 1~5
  "estimated_minutes": 8,
  "total_score": 10,                   // 必须等于 rubric 权重之和
  "material": "……",                    // 不含“材料：”前缀
  "prompt": "分析……。（10分）",
  "constraints": {
    "angle": [],                       // 限定角度，填维度名；无则空数组
    "polarity": "优势",                 // 优势/不利/影响/原因/措施
    "compound": []                     // 复合设问，如 ["原因分析","措施建议"]
  },
  "rubric": [ /* 见下 */ ],
  "model_answer": "……",                // 讲评时使用，不参与判定
  "variant_spec": { /* 见下，可省略 */ }
}
```

## 2. 采分点字段

```jsonc
{
  "id": "Q-AG-002-R1",
  "dimension": "自然-气候",             // 必须是标签体系中的维度 code
  "weight": 3,
  "statement": "热量充足、降水丰沛，水热条件优越",  // 通用表述，不要绑定母题情境
  "keywords": ["热量", "降水", "水热"],  // 精确命中，长度 ≥2 更稳
  "aliases": ["天气热", "雨水多"],       // 口语同义，命中给 0.75 分并触发术语提示
  "terms": ["水热条件优越", "雨热同期"], // 术语达标判定
  "logic": "低纬高原→热量充足＋降水丰沛→作物生长良好"
}
```

编写原则：

1. **一个采分点只承载一个判定意图**。不要把“市场广阔 + 交通便利”塞进同一个点。
2. **statement 要“去情境化”**。变式会复用这条细则，写“红壤”“咖啡”会让换情境后的评分点失真。
3. **keywords 用学科词，aliases 用学生话**。二者不要重复；aliases 命中本身就是“术语不达标”的信号。
4. **terms 是该点的高分表达**，2~4 个即可，不要写成整句。
5. **weight 体现区分度**：核心维度 2~3 分，铺垫维度 1 分；权重之和 = 满分。
6. **role 不用手写**：引擎按设问类型与 statement 首动词推断 condition/measure/impact。

## 3. 变式模板（可选）

```jsonc
"variant_spec": {
  "template": "材料：{region}地处{terrain}，{climate}……\n问题：分析……。（{score}分）",
  "contexts": [
    {"region": "黔北某县", "terrain": "低山丘陵", "climate": "……", "score": 10}
  ]
}
```

- 模板里的 `{score}` 必须与 `total_score` 一致。
- `contexts` 至少 3 组，且**不能包含母题情境**：变式校验要求至少一个槽位值不在母题材料中、
  整体相似度 <0.97，否则判“情境未变化”。
- 模板必须能独立成题（材料 + 设问），不要依赖母题补充信息。

## 4. 录入后自检

```bash
python -m geodoctor init          # 分值合计、维度、模块、设问类型校验
python -m geodoctor tags --qid Q-AG-002
python -m geodoctor variant --qid Q-AG-002 -n 3   # 有 variant_spec 时
python -m unittest discover -s tests
```

## 5. 常见错误

| 报错 | 原因 | 修法 |
| --- | --- | --- |
| 细则分值合计与满分不一致 | weight 相加不等于 total_score | 调整权重，不要改满分 |
| 未知维度 | 用了简写（社科-土地） | 用标准 code（社科-土地地价），或加到 `DIMENSION_ALIASES` |
| 变式校验 context_changed 失败 | 第一组情境就是母题 | 换地域/对象/数据 |
| 变式校验 no_answer_leak 失败 | 材料里写了评分细则原句 | 改写成情境事实 |
| 诊断总是半分 | 只有 aliases 命中，没有 terms | 补 terms，或检查 keywords 是否过于书面 |
