# Plan Council（异构多智能体规划议会）

**不绑定任何特定智能体与模型家族的跨模型规划 Skill——专为「立项、问题定义与大方向可行性评估」阶段打造。**

[English](README.md) | [简体中文](README.zh-CN.md)

[![CI](https://github.com/sakishizuku/plan-council/actions/workflows/ci.yml/badge.svg)](https://github.com/sakishizuku/plan-council/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.9+](https://img.shields.io/badge/Python-3.9%2B%20(%E9%9B%B6%E4%BE%9D%E8%B5%96)-green.svg)](#安装方式)

---

## 为什么做 Plan Council？

大多数项目返工，不是因为代码写错了，而是**在动工前就把问题定义错了、漏掉了硬约束，或者被单一模型的思维盲区带进了死胡同**。

传统的“让 AI 互相自由辩论”通常存在三个硬伤：
1. **同源盲区**：同一个模型拆成红蓝两队，共享同一套偏见，容易一起错；
2. **锚定效应与裁判自偏见**：把 A 模型的方案喂给 B 模型，B 会被锚定；让主模型自己当裁判，天然偏袒自己的提案；
3. **嘴炮压过事实**：没有验证探针和熔断轮次，模型要么礼貌互夸，要么越辩越偏。

**Plan Council** 把确定性工程门禁写进了一个**纯 Python 标准库、零第三方依赖**的编排脚本 `council.py`，配合通用 `SKILL.md` 协议，让**任意两个异构模型/智能体**在规划阶段全自动完成「审题 → 物理盲审提案 → 分歧定向质询与实证 → 盲态裁决与归档」。

---

## 不限智能体，任意跨模型组合开箱即用

内置 8 类通用后端 + `auto` 自动跨家族选型，复用你本机已有的 CLI 订阅或 API 即可跑通：

| 后端 (`--peer`) | 适用智能体 / 模型 | 认证与成本 | 只读安全护栏 |
| :--- | :--- | :--- | :--- |
| **`codex`** | OpenAI Codex CLI（GPT 家族） | 复用本机 Codex 登录态或 `OPENAI_API_KEY` | `--sandbox read-only --ephemeral --no-subagents` |
| **`claude`** | Anthropic Claude Code CLI | 复用本机 Claude 登录态或 `ANTHROPIC_API_KEY` | `--permission-mode plan` |
| **`gemini`** | Google Gemini CLI | 复用本机 Gemini 登录态或 `GEMINI_API_KEY` | 只读提示与隔离工作目录 |
| **`agy`** | Google Antigravity CLI | 复用本机 Antigravity OAuth | `--disable-slash-commands` 与只读提示 |
| **`deepseek`** | DeepSeek 官方 API（默认 `deepseek-reasoner`） | `DEEPSEEK_API_KEY`（纯标准库 `urllib`，零安装） | 纯文本接口（无本地写权限） |
| **`openai-compat`** | OpenRouter、OpenAI、硅基流动、Groq、vLLM、LM Studio | `COUNCIL_API_BASE` + `COUNCIL_API_KEY` + `COUNCIL_API_MODEL` | 纯文本接口（无本地写权限） |
| **`ollama`** | 本地开源模型（`deepseek-r1`、`qwen2.5`、`llama3.3` 等） | 100% 免费离线 | 纯 stdin/stdout |
| **`cmd`** | **万能自定义 CLI**（OpenCode、Aider、Qwen CLI、自研脚本） | `--peer-cmd "<命令>"` 或 `COUNCIL_PEER_CMD` | UTF-8 stdin 传入 -> stdout 读出 |
| **`auto`** | 自动挑选本机已就绪的**不同家族**异构节点 | 配合 `--exclude` 排除当前宿主 | 继承对应后端安全护栏 |

> 常见组合示例：`Codex × Antigravity`、`Codex × Claude Code`、`Claude × Gemini`、`Cursor × DeepSeek`、`任意宿主 × 本地 Ollama DeepSeek-R1`。

---

## 四段式确定性闭环与硬核门禁

1. **Stage 0｜静默查证 + 10 秒异构「审题官」**：先查本地事实并生成结构化 `brief.md`，再请异构模型专门审题（查是否把预设解法偷换成了需求、漏了哪些隐性硬约束、哪个未知项必须先查清），**防止在错题上求最优解**。
2. **Stage 1｜对称双盲提案 + 密码学物理匿名封存**：本端隔离子 Agent 与远端异构节点基于**一模一样的 `brief_v2.md`** 独立盲写；`council.py anonymize` 使用密码学真随机 `secrets.choice` 分配 **`Proposal Alpha / Proposal Beta`**，清洗自报家门署名行，并将真实映射封存进 `.blind_map.secret.json`——**在 `archive` 落盘最终裁决前，`reveal` 会被代码硬拦截（退出码 `4`）**，从物理上消灭裁判自偏见。
3. **Stage 2｜分歧定向质询 + 分题型反嘴炮（硬上限 2 轮熔断）**：
   - **可验证工程题**：质疑必须附源码/文档证据，或给出 **≤10 分钟最小只读验证探针**，用事实裁决；
   - **开放决策题（研究/产品/个人取舍）**：强制做 **Pre-mortem（前置验尸）**，并显式区分 `[事实分歧]`（查证收敛）与 `[价值分歧]`（交用户拍板，禁止 AI 代吵）。
4. **Stage 3｜盲态证据门禁裁决 + 长期决策归档**：盲态写完《终审决策报告》后调用 `archive`，自动合法解封 `Alpha / Beta` 真实来源并附加 Schema 校验审计记录，保存至 `~/.plan-council/archives/`（或指定项目 `docs/plans/`）。
5. **全程极简打扰 + 优雅降级**：目标清晰时零打断直出终审报告；仅入口极度模糊或存在无证据纯价值分歧时问你 1 次选择题。万一远端限额/断网，自动降级为本端隔离双盲审查并在报告顶部醒目提示，绝不卡死任务。

---

## 安装方式

### 方式一：直接交给你的 AI 自动安装（推荐）
把下面这句话发给你的 Claude Code / Codex / Antigravity / Cursor：

> “帮我克隆 `https://github.com/sakishizuku/plan-council`，运行 `python install.py --target auto` 完成安装，并把 `doctor` 检测结果发给我。”

### 方式二：命令行一键安装（零依赖，仅需 Python 3.9+）

```bash
git clone https://github.com/sakishizuku/plan-council.git
cd plan-council

# 自动探测本机已安装的 AI 宿主（Claude / Codex / Antigravity / Gemini / Cursor / OpenCode）
python install.py --target auto

# 或显式指定宿主
python install.py --target claude codex

# 或仅安装到某个项目目录（<项目>/.agents/skills/plan-council）
python install.py --project /path/to/your-project
```

### 可选：接入 DeepSeek / OpenRouter / 自定义 CLI

```bash
# DeepSeek 官方 API（默认 deepseek-reasoner）
export DEEPSEEK_API_KEY="sk-..."

# 任意 OpenAI 兼容接口（OpenRouter / 硅基流动 / vLLM / LM Studio）
export COUNCIL_API_BASE="https://api.siliconflow.cn/v1/chat/completions"
export COUNCIL_API_KEY="sk-..."
export COUNCIL_API_MODEL="deepseek-ai/DeepSeek-R1"

# 任意支持 stdin -> stdout 的自定义 CLI
export COUNCIL_PEER_CMD="opencode run --readonly"
```

---

## 日常使用

安装后无需任何手动脚本操作：
- **自然语言自动触发**：开启新项目、评估大方向可行性或定义模糊问题时直接说需求即可；
- **显式触发**：在 Claude Code / Antigravity 输入 `/plan-council`，在 Codex 输入 `$plan-council`。

---

## 开源协议

[MIT License](LICENSE)
