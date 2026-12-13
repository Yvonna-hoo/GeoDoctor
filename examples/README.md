# 示例产物

| 文件 | 生成命令 | 说明 |
| --- | --- | --- |
| `demo_output.txt` | `python -m geodoctor demo` | 端到端终端演示：4 次诊断 + 掌握度 + 组卷 + 同类题检索 + 2 个变式 |
| `diagnosis.json` | `python -m geodoctor diagnose --qid Q-AG-001 --student s001 --json ...` | 单题诊断结构化结果（含 mastery_updates） |
| `similar.json` | `python -m geodoctor similar --qid Q-AG-001 -n 3 --json` | 同类题检索结果与“为什么像” |
| `variants.json` | `python -m geodoctor variant --qid Q-TRANS-001 -n 3 --json` | 3 个同维度变式及六项校验明细 |
| `paper.json` | `python -m geodoctor paper --student demo -n 6 --json` | 6 题诊断卷、逐题理由、覆盖统计 |
| `mastery.json` | `python -m geodoctor mastery --student demo --json` | 23 维掌握度快照 + 模块聚合 |
| `graph.json` | `python -m geodoctor graph --student demo --out examples/graph.json` | ECharts graph 可用的 nodes/links |

这些文件由 `demo` 学生（4 次作答）与 `s001` 学生（1 次作答）生成，可重复执行命令覆盖。
数据仅用于功能演示，不代表真实学情。
