# CrossBlind Architecture

## Design Philosophy

CrossBlind was designed around five empirical findings from multi-agent review workflows:

1. **Problem framing errors dominate downstream cost.** If a single model frames an XY problem poorly, cross-model solution debates merely optimize the wrong objective. Stage 0 runs a fast cross-model framing check before any solution is drafted.
2. **Information asymmetry creates fake blind reviews.** If the host reads the full chat while the peer sees a tiny summary, the host always "wins." Stage 1 feeds the exact same `brief_v2.md` to both a clean local subagent and the external peer.
3. **Prompt-only anonymization leaks self-bias.** `crossblind.py anonymize` uses `secrets.choice` to seal the `Alpha / Beta` mapping in `.blind_map.secret.json`, strips self-identifying headers, and blocks `reveal` (`exit code 4`) until `archive` commits the final verdict.
4. **Rhetoric must be grounded.** Verifiable engineering disputes require evidence or a <=10-minute read-only probe; non-runnable open decisions require a Pre-mortem and an explicit Fact vs. Value split so models never debate user preferences on the user's behalf.
5. **Zero-dependency portability beats heavyweight orchestration frameworks.** Everything runs in a single Python 3.10+ standard-library script with UTF-8 file/stdin transport (preventing Windows PowerShell escaping/length issues) and `AGENT_BRIDGE_DEPTH` recursion protection.

## State Machine Lifecycle

| Subcommand | Input | Output / Side Effect | Deterministic Guard |
| :--- | :--- | :--- | :--- |
| `doctor` | Optional `--exclude` | JSON readiness matrix across 8 peer types | Never prints secret values |
| `init` | `--topic`, optional `--cwd` | Isolated `<temp>/crossblind/<run_id>/state.json` | Keeps user Git tree untouched |
| `status` | `--run-dir` | Current session metadata and stage flags JSON | Read-only; never exposes `.blind_map.secret.json` |
| `invoke` | `--peer`, `--prompt-file`, optional `--stage` | UTF-8 `--out-file` + structured JSON | `AGENT_BRIDGE_DEPTH` guard, read-only flags, 1-shot schema auto-repair |
| `validate` | `--stage`, `--file` | Schema compliance JSON (`rc=0` or `rc=3`) | Bilingual EN/ZH mandatory section rules |
| `anonymize` | `--local-file`, `--peer-file` | `blind_bundle.md` + sealed `.blind_map.secret.json` | Zero identity leakage in stdout |
| `reveal` | `--run-dir` | Origin mapping JSON | Hard-blocked (`rc=4`) prior to `archive` |
| `archive` | `--run-dir`, `--report-file` | Timestamped Markdown decision record | Unlocks origins post-verdict + appends audit trail |

## Adding a New Peer Adapter

All peer adapters live in `skills/crossblind/scripts/crossblind.py`:
- For any CLI that accepts a UTF-8 prompt on `stdin` and prints its response on `stdout`, no code changes are needed—use `--peer cmd --peer-cmd "<your command>"` or `CROSSBLIND_PEER_CMD`.
- For any OpenAI-compatible HTTP endpoint, use `--peer openai-compat` with `CROSSBLIND_API_BASE`, `CROSSBLIND_API_KEY`, and `CROSSBLIND_API_MODEL`.
- To add a first-class named adapter, register discovery in `discover_peers()` and execution in `_call_peer_once()`, then add unit tests in `tests/test_crossblind.py`.
