# 平台接入说明（联通 AI 平台 / 上海智慧教育平台）

赛项规程的“核心要求”写明：**基于联通 AI 平台或上海智慧教育平台接口**，围绕学习、教学、科研和校园服务开发教育应用。
GeoDoctor 的接入策略是：**规则引擎完全离线，模型能力做成可替换适配层**。

## 1. 当前架构

```text
CLI / Skill
   │
   ├── 规则引擎（诊断、变式校验、组卷、掌握度）—— 不依赖任何模型，离线可跑
   │
   └── llm.py（可选）
          └── OpenAI 兼容 /chat/completions
                 ├── 联通 AI 平台（若提供兼容端点）
                 ├── 上海智慧教育平台（若提供兼容端点）
                 └── DeepSeek / 其他兼容服务
```

这样做的原因：

- 诊断结论必须可复现，不能依赖模型随机性；
- 平台接口或模型变更时，只替换 `LLMClient.chat`，业务层不动；
- 未配置 Token 时仍可完整演示，降低现场风险。

## 2. 配置方式

通过环境变量注入，不把 Key 写入仓库：

```powershell
# 以平台实际文档为准，下面为 OpenAI 兼容端点的通用写法
$env:GEO_LLM_BASE_URL="https://<平台网关>/v1"
$env:GEO_LLM_API_KEY="<申请到的 Token>"
$env:GEO_LLM_MODEL="deepseek-v4-flash"

python -m geodoctor variant --qid Q-AG-001 --llm
python -m geodoctor web --port 8765 --open
```

### 2.1 在网页里直接配置

打开 `http://127.0.0.1:8765`，点左下角“规则模式 → 设置”，填 `Base URL`、模型名、API Key，
点“保存并测试”。服务端会发一条测试消息，成功后才切换；Key 只存在当前 Python 进程内，不写磁盘。
若同一个 Key 对 DeepSeek 端点返回 401，说明它不属于该平台或已失效，需要换平台网关/模型名。

### 2.2 图片/拍摄：优先本地 OCR

“诊断我的试卷”的图片识别默认走 **Windows 自带 OCR（`zh-Hans-CN`）**，不消耗模型 Token；
`geodoctor/ocr_windows.ps1` 通过 Windows.Media.Ocr 识别，`geodoctor/ocr.py` 清理汉字间空格。
本地 OCR 失败时，如果配置了支持 `image_url` 的视觉模型，会回退到模型识别。
纯文本模型（如 `deepseek-flash`）不能识图；没有视觉模型时，页面会提示手动粘贴。

| 变量 | 必填 | 说明 |
| --- | --- | --- |
| `GEO_LLM_BASE_URL` | 是 | 平台网关地址 |
| `GEO_LLM_API_KEY` | 是 | 平台申请的 Token；不要提交到仓库 |
| `GEO_LLM_MODEL` | 是 | 平台模型名，如 `deepseek-v4-flash` |
| `GEO_LLM_CHAT_PATH` | 否 | 默认 `/chat/completions`；平台路径不同时覆盖 |
| `GEO_LLM_AUTH_HEADER` | 否 | 默认 `Authorization`；平台用 `token`/`X-API-Key` 时覆盖 |
| `GEO_LLM_AUTH_SCHEME` | 否 | 默认 `Bearer`；平台要求裸 Token 时设为空 |
| `DEEPSEEK_API_KEY` | 否 | DeepSeek 官方 Key 的兼容回退 |

### 2.3 组委会发放的 Token

如果 Token 是“联通杯 / 上海智慧教育平台组委会”绑在参赛账号上的，它通常绑定平台网关，
不能直接拿来请求 `api.deepseek.com`（会 401）。先登录参赛账号，找到“API 调用说明 / 模型服务”页面，
确认三件事：

1. `base_url`（例如某个 `/openapi` 或 `/v1` 网关地址）；
2. 模型名（如 `deepseek-v4-flash`）；
3. 鉴权头格式（`Authorization: Bearer`、`token` 或平台自定义）。

页面参考（需要登录，可能无法直接抓取）：[上海智慧教育平台开放平台 API 调用说明](https://sp-smile.shec.edu.cn/open/toRightPage?url=connectToUs2.action)。

> 如果同一个 Key 对 DeepSeek 端点返回 `401 Authorization Required`，说明它不是 DeepSeek 的 Key，
> 或者已失效/被重置。此时不要反复换端点试，先确认平台文档里的 `base_url`、模型名与鉴权头；
> 未确认前网页会自动使用规则讲评，不影响演示。

## 3. 如果平台不是 OpenAI 兼容协议

只需改一个方法：

```python
class LLMClient:
    def chat(self, system: str, user: str, temperature: float = 0.2) -> str:
        # 调用平台 SDK / HTTP API
        # 返回模型生成的纯文本
        ...
```

约束：

- 入参是 system/user 两段文本，出参是字符串；
- 结构化结果仍由 `chat_json` 解析并交给规则层校验；
- 不把平台 SDK 引入核心诊断模块，保持离线可运行。

## 4. 赛项材料中的表述建议

- “作品基于 EduWork/DSH 的 Skill 机制开发；模型调用通过可替换适配层接入联通 AI 平台（或上海智慧教育平台）。”
- “核心诊断与判定在本地规则引擎完成，平台模型用于情境改写与讲评话术，保证结果可复现。”
- “未配置平台 Token 时，规则路径完整可用；配置后启用 LLM 增强。”

## 5. 待办

- [ ] 拿到平台文档后，确认网关地址、模型名、鉴权方式
- [ ] 用真实 Token 跑一次 `variant --llm`，记录调用日志（脱敏）
- [ ] 在演示视频中展示“平台模型 + 本地规则校验”的分工
- [ ] 申请免费 Token 的入口与步骤以赛事通知为准
