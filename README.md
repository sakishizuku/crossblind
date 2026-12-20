# Plan Council

**Model-agnostic, cross-model multi-agent planning council for project kickoff, problem framing, and high-stakes feasibility evaluation.**

[English](README.md) | [简体中文](README.zh-CN.md)

[![CI](https://github.com/sakishizuku/plan-council/actions/workflows/ci.yml/badge.svg)](https://github.com/sakishizuku/plan-council/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.9+](https://img.shields.io/badge/Python-3.9%2B%20(Zero%20Deps)-green.svg)](#installation)

---

## Why Plan Council?

Most AI failures happen **before code is written**: solving the wrong problem, missing hidden constraints, or letting a single model talk itself into a flawed architecture.

Free-form AI debates often fail for three well-documented reasons:
1. **Same-model blind spots** — Splitting one model into "red/blue" roles shares the same training biases.
2. **Anchoring & host self-bias** — Showing Model B what Model A wrote biases Model B; letting Model A judge its own proposal biases the verdict.
3. **Rhetoric beats correctness** — Without grounding probes or bounded rounds, models either agree politely or argue in circles.

**Plan Council** fixes all three at the **problem definition and solution planning** stages using a zero-dependency deterministic Python orchestrator (`council.py`) paired with a universal `SKILL.md` protocol.

---

## Works With Any Model / Agent Pair

No vendor lock-in. Mix and match **any** two distinct models or harnesses:

| Backend (`--peer`) | Example Models / Harnesses | Auth / Cost | Read-Only Safeguard |
| :--- | :--- | :--- | :--- |
| **`codex`** | OpenAI Codex CLI (GPT family) | Existing Codex login or `OPENAI_API_KEY` | `--sandbox read-only --ephemeral --no-subagents` |
| **`claude`** | Anthropic Claude Code CLI | Existing Claude login or `ANTHROPIC_API_KEY` | `--permission-mode plan` |
| **`gemini`** | Google Gemini CLI | Existing Gemini login or `GEMINI_API_KEY` | Read-only prompt & isolated cwd |
| **`agy`** | Google Antigravity CLI | Existing Antigravity OAuth | `--disable-slash-commands` & read-only prompt |
| **`deepseek`** | DeepSeek API (`deepseek-reasoner` / `deepseek-chat`) | `DEEPSEEK_API_KEY` (stdlib `urllib`, zero pip deps) | Pure text API (no filesystem access) |
| **`openai-compat`** | OpenRouter, OpenAI, SiliconFlow, Groq, vLLM, LM Studio | `COUNCIL_API_BASE` + `COUNCIL_API_KEY` + `COUNCIL_API_MODEL` | Pure text API (no filesystem access) |
| **`ollama`** | Local `deepseek-r1`, `qwen2.5`, `llama3.3`, etc. | 100% free & offline | Pure stdin/stdout |
| **`cmd`** | **Any custom CLI** (OpenCode, Aider, Qwen CLI, custom script) | `--peer-cmd "<command>"` or `COUNCIL_PEER_CMD` | Stdin UTF-8 in -> stdout out |
| **`auto`** | Auto-detects the best ready **cross-family** peer | Excludes caller host via `--exclude` | Inherits peer safeguard |

> Examples: `Claude Code × Codex`, `Codex × Antigravity`, `Claude × Gemini`, `Cursor × DeepSeek`, `Codex × Local Ollama DeepSeek-R1`.

---

## How the 4-Stage Deterministic Pipeline Works

```mermaid
flowchart TD
    U["User Goal / Kickoff"] --> INIT["init: Isolated state.json"]
    INIT --> S0["Stage 0: Silent Fact Check + Cross-Model Framing Critic"]
    S0 --> G0{"Schema Gate<br/>(max 1 auto-repair)"}
    G0 --> S1A["Stage 1A: Local Isolated Subagent Blind Draft"]
    G0 --> S1B["Stage 1B: Cross-Model Peer Blind Draft"]
    S1A --> ANON["anonymize: secrets.choice -> Proposal Alpha / Beta<br/>(origins sealed in .blind_map.secret.json)"]
    S1B --> ANON
    ANON --> S2["Stage 2: Orthogonal Divergence Critique (<=2 Rounds)<br/>Engineering: <=10m Probe | Open Decision: Pre-mortem + Fact vs Value"]
    S2 --> S3["Stage 3: Blind Evidence-Gated Verdict"]
    S3 --> ARC["archive: Save Decision Record + Legally Unlock Origins"]
```

### Key Deterministic Safeguards
- **Stage 0 Cross-Model Framing Check**: Catches XY problems and missing hard constraints *before* any model proposes a solution.
- **Cryptographic Blind Anonymization**: `council.py anonymize` uses `secrets.choice` to assign `Proposal Alpha` / `Proposal Beta`, strips accidental self-identifying headers, and seals `.blind_map.secret.json`. Calling `reveal` before `archive` is **hard-blocked (`exit code 4`)**.
- **Schema Validation Gates**: Enforces mandatory sections at Stage 0, Stage 1, and Stage 2 (bilingual EN/ZH rules), with bounded 1-shot auto-repair if a peer omits required fields.
- **Anti-Handwaving Fork**: Verifiable engineering disputes require code/doc evidence or a <=10-minute read-only probe; open strategic decisions require a **Pre-mortem** and explicit `[Fact Disagreement]` vs `[Value Trade-off]` tagging.
- **Recursion & Windows-Safe Guardrails**: Injects `AGENT_BRIDGE_DEPTH=1` to prevent A->B->A infinite loops, passes prompts via UTF-8 files/stdin to avoid Windows shell escaping failures, and degrades gracefully to local isolated review with an explicit warning if a peer hits quota limits or is offline.
- **Decision Archiving**: Saves a clean Markdown record (with Appendix A: Origin Reveal, Appendix B: Schema Audit Trail, Appendix C: Stage 0 Raw Feedback) to `~/.plan-council/archives/` or a project's `docs/plans/`.

---

## Installation

### Option A: Let Your AI Agent Install It Automatically
Paste this into Claude Code, Codex, Antigravity, Cursor, or any coding agent:

> "Clone `https://github.com/sakishizuku/plan-council`, run `python install.py --target auto`, and show me the `doctor` output."

### Option B: Manual CLI Install (Zero Dependencies, Python 3.9+)

```bash
git clone https://github.com/sakishizuku/plan-council.git
cd plan-council

# Auto-detect installed agents (~/.claude, ~/.codex, ~/.gemini, ~/.cursor, ~/.config/opencode)
python install.py --target auto

# Or install for specific agent(s)
python install.py --target claude codex

# Or install project-locally into <repo>/.agents/skills/plan-council
python install.py --project /path/to/your-project
```

### Option C: Claude Code Plugin Marketplace Format
This repository includes `.claude-plugin/plugin.json` and `.claude-plugin/marketplace.json`, as well as standard `skills/plan-council/SKILL.md` compatible with Claude Code, Codex, Antigravity, Cursor, and open Agent Skills loaders.

---

## Quick Verification (`doctor`)

```bash
python skills/plan-council/scripts/council.py doctor --exclude claude
```

Example output:
```json
{
  "ok": true,
  "version": "2.0.0",
  "ready_peers": ["codex", "deepseek"],
  "recommended_peer": "codex",
  "peers": { ... }
}
```

### Optional API Configuration (DeepSeek / OpenRouter / Any OpenAI-Compatible API)

```bash
# DeepSeek (uses deepseek-reasoner by default)
export DEEPSEEK_API_KEY="sk-..."

# Or any OpenAI-compatible provider (OpenRouter, SiliconFlow, vLLM, LM Studio)
export COUNCIL_API_BASE="https://openrouter.ai/api/v1/chat/completions"
export COUNCIL_API_KEY="sk-or-..."
export COUNCIL_API_MODEL="deepseek/deepseek-r1"

# Or any custom stdin/stdout CLI
export COUNCIL_PEER_CMD="opencode run --readonly"
```

---

## Usage

Once installed, simply ask your agent naturally at the start of any serious task:

- *"We're kicking off a new project to build X. Use plan-council to validate the problem framing and find the most feasible direction."*
- Or invoke explicitly via `/plan-council` (Claude Code / Antigravity) or `$plan-council` (Codex).

---

## Repository Structure

```text
plan-council/
├── skills/plan-council/
│   ├── SKILL.md                  # Universal model-agnostic skill protocol
│   └── scripts/council.py        # Zero-dependency deterministic orchestrator & 8 peer adapters
├── .claude-plugin/               # Claude Code plugin & marketplace manifests
├── docs/ARCHITECTURE.md          # Design rationale, red-team findings, and adding new peers
├── tests/test_council.py         # Full zero-dependency unittest suite
├── install.py                    # Cross-platform installer (auto-detects local agents)
├── README.md                     # English documentation
├── README.zh-CN.md               # Simplified Chinese documentation
└── LICENSE                       # MIT
```

## Running Tests

```bash
python -m unittest discover -s tests -v
```

## License

[MIT](LICENSE)
