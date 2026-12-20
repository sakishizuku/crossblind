---
name: crossblind
description: Deterministic cross-model blind review skill for project kickoff, problem framing, and high-stakes feasibility evaluation. Automatically coordinates two distinct AI models/CLIs (Claude Code, Codex, Gemini, Antigravity, DeepSeek, OpenAI-compatible APIs, Ollama, or any custom CLI) through framing check, cryptographically blind dual proposals, evidence-gated critique (max 2 rounds), and archived verdicts. Use when starting a project, defining an ambiguous problem, or evaluating major technical/product/research directions before committing.
---

# CrossBlind (Model-Agnostic Cross-Model Blind Review Protocol)

Eliminate single-model blind spots, anchoring bias, and polite sycophancy **during problem definition and solution planning**—before a single line of production code is written.

Works with **any combination of distinct models or agent harnesses**: Codex × Claude Code, Codex × Antigravity, Claude × Gemini, any host × DeepSeek API, any host × local Ollama, or any custom stdin/stdout CLI.

## When to Use (and When to Skip)
- **Use**: Project kickoffs, ambiguous problem framing, irreversible architecture/product/research choices, or whenever the user asks to stress-test a direction before committing.
- **Skip**: Simple bug fixes, trivial edits, routine Q&A, or tasks with an obvious single execution path.

## Interaction Budget (Minimal User Friction)
- **Clear goal -> Zero interruptions**: Run Stage 0 through Stage 3 end-to-end automatically and present one final Decision Report.
- **At most 1 clarifying round**:
  1. Only ask 2–4 concise multiple-choice questions (with recommended defaults) upfront if the user's request is too vague to state a goal or hard constraints.
  2. Only escalate back to the user at the end for **pure value trade-offs** that cannot be resolved by evidence (never let models silently bury cross-model disagreements).

## Orchestrator Script (`scripts/crossblind.py`)
Zero external dependencies (Python 3.10+ standard library only). Locate `scripts/crossblind.py` relative to this `SKILL.md` file (referred to below as `<CROSSBLIND>`).

1. **Discover available cross-model peers**:
   ```bash
   python "<CROSSBLIND>" doctor --exclude <your_host: claude|codex|gemini|agy>
   ```
   - Supports `--peer auto` (picks a ready cross-family peer automatically) or explicit `--peer codex|claude|gemini|agy|deepseek|openai-compat|ollama|cmd`.
   - Built-in safeguards: UTF-8 file I/O (safe on Windows/macOS/Linux), read-only execution mode, `AGENT_BRIDGE_DEPTH=1` recursion guard, and configurable timeout.
2. **Graceful degradation**: If `invoke` returns `ok: false` (e.g., quota limit, unauthenticated peer, offline), fall back to running **2 clean, isolated local subagents** with opposing lenses, still run `anonymize -> Stage 2 -> archive`, and display a prominent warning banner at the top of the report explaining that cross-model review degraded to local isolated review.

---

## Deterministic 4-Stage Protocol (Do Not Skip Steps)

### Initialize Session
```bash
python "<CROSSBLIND>" init --topic "<short topic>" [--cwd "<optional project root>"]
```
Capture `<run_dir>` from the JSON output. Store all intermediate prompts and drafts inside `<run_dir>` (in the OS temp directory) so the user's Git working tree stays completely clean. You can inspect safe session metadata anytime via `python "<CROSSBLIND>" status --run-dir "<run_dir>"`.

### Stage 0: Silent Fact-Gathering + Cross-Model Framing Check
1. Inspect directly relevant local files/configs silently (never ask the user for facts you can verify yourself). If requirements are still fundamentally unclear, ask one short multiple-choice clarifying round.
2. Write `<run_dir>/brief.md` (300–800 words; include objective, success criteria, hard constraints, irreversible boundaries, read-only file paths for code tasks, and unknowns). **Never include emotional framing or your preferred solution.**
3. Write `<run_dir>/stage0_prompt.md` embedding `brief.md` and ask the cross-model peer to answer concisely (<=300 words):
   - Is this framing disguising a preset solution as the real need?
   - What 2–3 critical premises or hidden constraints are missing?
   - Which unknown must be verified before designing solutions?
4. Run with the deterministic schema gate:
   ```bash
   python "<CROSSBLIND>" invoke --peer auto --exclude <your_host> --run-dir "<run_dir>" --stage stage0 \
     --prompt-file "<run_dir>/stage0_prompt.md" --out-file "<run_dir>/stage0_reply.md" [--cwd "<cwd>"] --timeout 90
   ```
5. Read `stage0_reply.md`, silently verify any checkable unknowns, and write the refined `<run_dir>/brief_v2.md`.

### Stage 1: Symmetric Blind Proposals + Cryptographic Anonymization
Run both paths **in parallel** using the **exact same `brief_v2.md`** (require: recommended primary plan & steps, <=3 core assumptions, primary failure modes & rejected alternatives, <=600 words):
- **Cross-model peer**: write `<run_dir>/stage1_prompt.md` and run `invoke --peer <peer> --run-dir "<run_dir>" --stage stage1 --prompt-file ... --out-file "<run_dir>/stage1_peer.md" --timeout 120`.
- **Local isolated subagent**: spawn a brand-new isolated subagent receiving **only** `stage1_prompt.md` (no conversation history or user bias), save its output to `<run_dir>/stage1_local.md`, and optionally check it via `validate --stage stage1 --file "<run_dir>/stage1_local.md" --run-dir "<run_dir>"`.
- **Seal into blind Alpha/Beta bundle (mandatory)**:
  ```bash
  python "<CROSSBLIND>" anonymize --run-dir "<run_dir>" \
    --local-file "<run_dir>/stage1_local.md" --peer-file "<run_dir>/stage1_peer.md" \
    --local-label "<host model label>" --peer-label "<peer model label>"
  ```
  - **Hard rule**: Do **not** inspect `.blind_map.secret.json` or re-check raw `stage1_local.md` / `stage1_peer.md` to guess origins. All Stage 2–3 analysis must read **only** `<run_dir>/blind_bundle.md`.

### Stage 2: Targeted Divergence Critique + Anti-Handwaving Gates (Max 2 Rounds)
1. From `<run_dir>/blind_bundle.md`, extract areas of consensus (skip debating these) and **<=5 key divergence points**.
2. Run Round 1 critique via `invoke --stage stage2` + local isolated review across 3 orthogonal axes:
   - **Logic & Feasibility** (do assumptions hold end-to-end?)
   - **Worst-Case Failure Modes** (security, edge cases, irreversible damage)
   - **Delivery & Maintenance Cost** (complexity, operational friction)
3. **Anti-Handwaving Gate (branch by task type)**:
   - **Verifiable tasks (engineering, architecture, data, tooling)**: Every objection must cite local code/official docs or propose a **<=10-minute read-only verification probe / minimal prototype**. Execute cheap read-only probes directly to settle disputes with facts.
   - **Open / Non-runnable decisions (strategy, research direction, product trade-offs)**: Require a **Pre-mortem** ("Assume this fails badly in 3 months—what are the top 2 causes, and what <=1-hour reality check tests them today?") and tag every dispute as either `[Fact Disagreement]` (verify with primary sources) or `[Value Trade-off]` (escalate to user; do not argue on the user's behalf).
4. **Hard Circuit Breaker**:
   - No `BLOCK` findings -> **stop immediately after Round 1** and move to Stage 3.
   - `BLOCK` findings present -> revise once and run at most **1 additional round** (strict ceiling: 2 rounds total). Unresolved deadlocks go to the user.

### Stage 3: Evidence-Gated Blind Verdict + Archiving & Origin Reveal
1. While still blind to which model wrote `Proposal Alpha` vs `Proposal Beta`, write `<run_dir>/final_report.md`:
   - Every accepted or rejected critique must cite evidence; any unresolved dispute without decisive evidence must be surfaced honestly for the user rather than smoothed over.
   - Include 6 sections: **Review Metadata**, **Problem Framing Calibration**, **Recommended Plan**, **Key Divergences & Rejected Paths**, **Valid-Until Assumptions & Stop-Loss Triggers**, and **Decisions Needed From User** (only if pure value trade-offs remain).
2. **Archive and legally unlock origins**:
   ```bash
   python "<CROSSBLIND>" archive --run-dir "<run_dir>" --report-file "<run_dir>/final_report.md" [--dest-dir "<optional docs/plans>"]
   ```
   This saves a timestamped decision record (with Appendix A: Origin Reveal, Appendix B: Schema Audit Trail, Appendix C: Stage 0 Raw Feedback) to `~/.crossblind/archives/` (or `--dest-dir`).
3. Present the final Decision Report to the user along with the revealed `Alpha / Beta` model origins and the clickable archive path.
