# CrossBlind

**Deterministic cross-model blind review skill for project kickoff, problem framing, and high-stakes planning decisions.**

[English](README.md) | [简体中文](README.zh-CN.md)

[![Release](https://img.shields.io/github/v/release/sakishizuku/crossblind)](https://github.com/sakishizuku/crossblind/releases/tag/v1.0.0)
[![CI](https://github.com/sakishizuku/crossblind/actions/workflows/ci.yml/badge.svg)](https://github.com/sakishizuku/crossblind/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.9+](https://img.shields.io/badge/Python-3.9%2B%20(Zero%20Deps)-green.svg)](#installation)

---

## Why CrossBlind?

Most AI failures happen **before code is written**: solving the wrong problem, missing hidden constraints, or letting a single model talk itself into a flawed architecture.

Free-form AI debates often fail for three well-documented reasons:
1. **Same-model blind spots** — Splitting one model into "red/blue" roles shares the same training biases.
2. **Anchoring & host self-bias** — Showing Model B what Model A wrote biases Model B; letting Model A judge its own proposal biases the verdict.
3. **Rhetoric beats correctness** — Without grounding probes or bounded rounds, models either agree politely or argue in circles.

**CrossBlind** solves all three at the **problem definition and solution planning** stages using a zero-dependency deterministic Python orchestrator (`crossblind.py`) paired with a universal `SKILL.md` protocol.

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
| **`openai-compat`** | OpenRouter, OpenAI, SiliconFlow, Groq, vLLM, LM Studio | `CROSSBLIND_API_BASE` + `CROSSBLIND_API_KEY` + `CROSSBLIND_API_MODEL` | Pure text API (no filesystem access) |
| **`ollama`** | Local `deepseek-r1`, `qwen2.5`, `llama3.3`, etc. | 100% free & offline | Pure stdin/stdout |
| **`cmd`** | **Any custom CLI** (OpenCode, Aider, Qwen CLI, custom script) | `--peer-cmd "<command>"` or `CROSSBLIND_PEER_CMD` | Stdin UTF-8 in -> stdout out |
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
- **Cryptographic Blind Anonymization**: `crossblind.py anonymize` uses `secrets.choice` to assign `Proposal Alpha` / `Proposal Beta`, strips accidental self-identifying headers, and seals `.blind_map.secret.json`. Calling `reveal` before `archive` is **hard-blocked (`exit code 4`)**.
- **Schema Validation Gates**: Enforces mandatory sections at Stage 0, Stage 1, and Stage 2 (bilingual EN/ZH rules), with bounded 1-shot auto-repair if a peer omits required fields.
- **Anti-Handwaving Fork**: Verifiable engineering disputes require code/doc evidence or a <=10-minute read-only probe; open strategic decisions require a **Pre-mortem** and explicit `[Fact Disagreement]` vs `[Value Trade-off]` tagging.
- **Recursion & Windows-Safe Guardrails**: Injects `AGENT_BRIDGE_DEPTH=1` to prevent A->B->A infinite loops, passes prompts via UTF-8 files/stdin to avoid Windows shell escaping failures, and degrades gracefully to local isolated review with an explicit warning if a peer hits quota limits or is offline.
- **Decision Archiving**: Saves a clean Markdown record (with Appendix A: Origin Reveal, Appendix B: Schema Audit Trail, Appendix C: Stage 0 Raw Feedback) to `~/.crossblind/archives/` or a project's `docs/plans/`.

---

## Installation

### Option A: Let Your AI Agent Install It Automatically
Paste this into Claude Code, Codex, Antigravity, Cursor, or any coding agent:

> "Clone `https://github.com/sakishizuku/crossblind`, run `python install.py --target auto`, and show me the `doctor` output."

### Option B: Manual CLI Install (Zero Dependencies, Python 3.9+)

```bash
git clone https://github.com/sakishizuku/crossblind.git
cd crossblind

# Auto-detect installed agents (~/.claude, ~/.codex, ~/.gemini/config, ~/.gemini, ~/.cursor, ~/.config/opencode)
python install.py --target auto

# Or install for specific agent(s)
python install.py --target claude codex

# Or install project-locally into <repo>/.agents/skills/crossblind
python install.py --project /path/to/your-project

# Overwrite an existing install without keeping a timestamped backup
python install.py --target auto --force
```

> **Safe re-install by default**: If a `crossblind` skill folder already exists at the target path, `install.py` preserves it in a sibling timestamped backup (`crossblind.backup.<timestamp>`) unless `--force` is specified.

### Option C: Claude Code Plugin Marketplace Format
This repository includes `.claude-plugin/plugin.json` and `.claude-plugin/marketplace.json`, as well as standard `skills/crossblind/SKILL.md` compatible with Claude Code, Codex, Antigravity, Cursor, and open Agent Skills loaders.

---

## Quick Verification (`doctor`)

```bash
python skills/crossblind/scripts/crossblind.py doctor --exclude claude
```

Example output:
```json
{
  "ok": true,
  "version": "1.0.0",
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
export CROSSBLIND_API_BASE="https://openrouter.ai/api/v1/chat/completions"
export CROSSBLIND_API_KEY="sk-or-..."
export CROSSBLIND_API_MODEL="deepseek/deepseek-r1"

# Or any custom stdin/stdout CLI
export CROSSBLIND_PEER_CMD="opencode run --readonly"
```

---

## Usage

Once installed, simply ask your agent naturally at the start of any serious task:

- *"We're kicking off a new project to build X. Use crossblind to validate the problem framing and find the most feasible direction."*
- Or invoke explicitly via `/crossblind` (Claude Code / Antigravity) or `$crossblind` (Codex).

---

## Repository Structure

```text
crossblind/
├── .github/workflows/ci.yml      # Cross-platform CI matrix (Ubuntu & Windows × Python 3.9/3.10/3.12)
├── .claude-plugin/               # Claude Code plugin & marketplace manifests
├── skills/crossblind/
│   ├── SKILL.md                  # Universal model-agnostic skill protocol
│   └── scripts/crossblind.py     # Zero-dependency deterministic orchestrator & 8 peer adapters
├── docs/ARCHITECTURE.md          # Design rationale, state machine table, and adding new peers
├── tests/test_crossblind.py      # Full zero-dependency unittest suite
├── install.py                    # Cross-platform installer with safe backup & --force option
├── README.md                     # English documentation
├── README.zh-CN.md               # Simplified Chinese documentation
├── .gitignore                    # Secret blind-map & temp artifact exclusions
└── LICENSE                       # MIT
```

## Running Tests

```bash
python -m unittest discover -s tests -v
```

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the complete 8-command state machine lifecycle (`doctor`, `init`, `status`, `invoke`, `validate`, `anonymize`, `reveal`, `archive`) and how to add custom peer adapters.

## License

[MIT](LICENSE)
