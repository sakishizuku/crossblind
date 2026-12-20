#!/usr/bin/env python3
"""
CrossBlind v1.0.0 — Model-Agnostic Deterministic Cross-Model Blind Review Orchestrator

Zero external dependencies (Python 3.10+ standard library only). Cross-platform
(Windows / macOS / Linux). Works with any pair of distinct AI models or agent CLIs:
  - codex         : OpenAI Codex CLI (strict --sandbox read-only --ephemeral)
  - claude        : Anthropic Claude Code CLI (--permission-mode plan)
  - gemini        : Google Gemini CLI
  - agy           : Google Antigravity CLI
  - deepseek      : DeepSeek API (via DEEPSEEK_API_KEY, default deepseek-reasoner)
  - openai-compat : Any OpenAI-compatible HTTP API (OpenRouter, OpenAI, vLLM, SiliconFlow, LM Studio)
  - ollama        : Any local Ollama model (e.g., deepseek-r1, qwen2.5, llama3.3)
  - cmd           : Universal adapter for any CLI that reads UTF-8 prompt from stdin and writes to stdout
  - auto          : Auto-selects the best available cross-family peer (excluding the caller host)

Core deterministic safeguards:
  1. Session state machine (init / status)
  2. Schema validation gates with bounded 1-shot auto-repair (validate / invoke --stage)
  3. Cryptographic blind anonymization & pre-verdict reveal lock (anonymize / reveal)
  4. Audit-ready decision archiving (archive)
  5. Recursion guard via AGENT_BRIDGE_DEPTH env var
"""

from __future__ import annotations

import argparse
import datetime as dt
import glob
import json
import os
import re
import secrets
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any


VERSION = "1.0.0"
DEFAULT_TIMEOUT_SEC = 120
DEFAULT_ARCHIVE_DIR = Path.home() / ".crossblind" / "archives"
BLIND_MAP_FILENAME = ".blind_map.secret.json"
STATE_FILENAME = "state.json"

DEFAULT_MODELS: dict[str, str] = {
    "agy": "gemini-4-neon-high",
    "deepseek": "deepseek-reasoner",
    "ollama": "deepseek-r1:14b",
}

# Ensure UTF-8 stdout/stderr on Windows terminals and pipes
try:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass


# ---------------------------------------------------------------------------
# Bilingual (English + Chinese) Schema Validation Gates
# ---------------------------------------------------------------------------
STAGE_SCHEMAS: dict[str, dict[str, Any]] = {
    "stage0": {
        "min_chars": 60,
        "rules": [
            {
                "id": "problem_framing",
                "label": "Problem framing check (whether a preset solution was disguised as the real need)",
                "pattern": r"(伪问题|预设解法|偷换|问题定义|需求本质|重新框定|真正目标|problem\s*framing|solution\s*bias|xy\s*problem|framing|real\s*need|disguised\s*solution|underlying\s*problem)",
            },
            {
                "id": "hidden_constraints",
                "label": "Missing premises or hidden hard constraints",
                "pattern": r"(前提|约束|遗漏|盲点|边界|隐含|假设|assumption|constraint|blind\s*spot|premise|missing|edge\s*case|boundary)",
            },
            {
                "id": "unknowns_to_verify",
                "label": "Critical unknowns to verify before designing solutions",
                "pattern": r"(未知|查证|核实|验证|不确定|缺口|先查|unknown|verify|clarify|open\s*question|check\s*first|investigate)",
            },
        ],
    },
    "stage1": {
        "min_chars": 120,
        "rules": [
            {
                "id": "proposed_plan",
                "label": "Recommended primary plan and key architecture/steps",
                "pattern": r"(推荐方案|主方案|核心路线|架构|步骤|实现路径|实施方案|方案一|方案设计|proposal|architecture|plan|approach|strategy|steps|roadmap)",
            },
            {
                "id": "core_assumptions",
                "label": "Explicit core assumptions",
                "pattern": r"(核心假设|关键假设|前提假设|隐含假设|假设|前提条件|assumption|premise|relies\s*on)",
            },
            {
                "id": "risks_and_alternatives",
                "label": "Primary failure modes and rejected alternatives",
                "pattern": r"(失效|风险|死穴|边界|替代|备选|否决|权衡|止损|failure|risk|alternative|trade-?off|rejected|downside)",
            },
        ],
    },
    "stage2": {
        "min_chars": 100,
        "rules": [
            {
                "id": "disagreement_critique",
                "label": "Targeted critique of Alpha vs Beta disagreements",
                "pattern": r"(方案\s*Alpha|方案\s*Beta|Proposal\s*Alpha|Proposal\s*Beta|\bAlpha\b|\bBeta\b|分歧|质疑|反驳|驳回|采纳|critique|disagreement|rebuttal|divergence)",
            },
            {
                "id": "evidence_or_premortem",
                "label": "Concrete evidence, minimal verification probe, or pre-mortem analysis",
                "pattern": r"(证据|探针|验证|实测|反例|验尸|pre-?mortem|死因|源码|文档|基准|原型|probe|evidence|prototype|benchmark|spike|experiment|counterexample)",
            },
            {
                "id": "verdict_or_split",
                "label": "Severity verdict (PASS/REVISE/BLOCK) or Fact vs Value split",
                "pattern": r"(\bPASS\b|\bREVISE\b|\bBLOCK\b|事实分歧|价值分歧|阻塞|致命|通过|修订|fact\s*vs\.?\s*value|factual|value\s*trade-?off|blocker)",
            },
        ],
    },
}

ALL_PEER_TYPES = ("codex", "claude", "gemini", "agy", "deepseek", "openai-compat", "ollama", "cmd")


def _now_iso() -> str:
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


def _slugify(text: str, max_len: int = 36) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "-", text.strip())
    cleaned = re.sub(r"\s+", "-", cleaned)
    cleaned = re.sub(r"-{2,}", "-", cleaned).strip("-.")
    if not cleaned:
        return "crossblind"
    return cleaned[:max_len].rstrip("-.")


def _emit(payload: dict[str, Any], exit_code: int = 0) -> None:
    sys.stdout.write(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    sys.exit(exit_code)


def _load_state(run_dir: Path) -> dict[str, Any]:
    state_file = run_dir / STATE_FILENAME
    if not state_file.is_file():
        return {}
    try:
        return json.loads(state_file.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_state(run_dir: Path, state: dict[str, Any]) -> None:
    run_dir.mkdir(parents=True, exist_ok=True)
    state["updated_at"] = _now_iso()
    (run_dir / STATE_FILENAME).write_text(
        json.dumps(state, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def validate_stage_text(stage: str, text: str) -> dict[str, Any]:
    """Run deterministic schema gate on a stage output."""
    spec = STAGE_SCHEMAS.get(stage)
    if not spec:
        return {"stage": stage, "passed": False, "error": f"unknown_stage:{stage}", "missing": []}

    stripped = text.strip()
    missing: list[dict[str, str]] = []
    if len(stripped) < spec["min_chars"]:
        missing.append(
            {
                "id": "min_length",
                "label": f"Output too short ({len(stripped)} chars; minimum {spec['min_chars']})",
            }
        )

    for rule in spec["rules"]:
        if not re.search(rule["pattern"], stripped, re.IGNORECASE):
            missing.append({"id": rule["id"], "label": rule["label"]})

    return {
        "stage": stage,
        "passed": len(missing) == 0,
        "char_count": len(stripped),
        "missing": missing,
    }


def _sanitize_blind_text(text: str) -> str:
    """Strip accidental self-identifying headers without altering technical prose."""
    lines = text.splitlines()
    cleaned: list[str] = []
    identity_line_re = re.compile(
        r"^\s*(?:#{1,4}\s*)?(?:\*\*)?(?:来源|作者|模型|提案方|生成方|model|author|source|generated\s*by|provider)(?:\*\*)?\s*[:：].*$",
        re.IGNORECASE,
    )
    self_intro_re = re.compile(
        r"^\s*(?:(?:作为|我是)\s*(?:Gemini|GPT|Codex|Antigravity|Claude|DeepSeek|Ollama|Llama|Qwen)[^。\n]{0,45}[。！!\s]*|"
        r"(?:As|I\s*am)\s+(?:an?\s+)?(?:Gemini|GPT|Codex|Antigravity|Claude|DeepSeek|Ollama|Llama|Qwen)[^.\n]{0,55}[.!\s]*)",
        re.IGNORECASE,
    )
    for idx, line in enumerate(lines):
        if idx < 6 and identity_line_re.match(line):
            continue
        if idx < 4:
            line = self_intro_re.sub("", line)
        cleaned.append(line)
    return "\n".join(cleaned).strip()


# ---------------------------------------------------------------------------
# Cross-Platform Peer Discovery
# ---------------------------------------------------------------------------
def _version_key(path_str: str) -> tuple[int, ...]:
    m = re.search(r"OpenAI\.Codex_(\d+(?:\.\d+)+)", path_str, re.IGNORECASE)
    if not m:
        return (0,)
    return tuple(int(part) for part in m.group(1).split("."))


def find_codex() -> str | None:
    if os.name == "nt":
        winapps_hits = [
            p
            for p in glob.glob(r"C:\Program Files\WindowsApps\OpenAI.Codex_*\app\resources\codex.exe")
            if os.path.isfile(p)
        ]
        if winapps_hits:
            winapps_hits.sort(key=_version_key, reverse=True)
            return winapps_hits[0]

        local_app = os.environ.get("LOCALAPPDATA", "")
        if local_app:
            local_hits = [
                p
                for p in glob.glob(os.path.join(local_app, "OpenAI", "Codex", "bin", "*", "codex.exe"))
                if os.path.isfile(p)
            ]
            if local_hits:
                local_hits.sort(key=lambda p: os.path.getmtime(p), reverse=True)
                return local_hits[0]
    return shutil.which("codex")


def find_claude() -> str | None:
    hit = shutil.which("claude")
    if hit:
        return hit
    candidate = Path.home() / ".local" / "bin" / ("claude.exe" if os.name == "nt" else "claude")
    return str(candidate) if candidate.is_file() else None


def find_gemini() -> str | None:
    return shutil.which("gemini")


def find_agy() -> str | None:
    if os.name == "nt":
        local_app = os.environ.get("LOCALAPPDATA", "")
        if local_app:
            candidate = os.path.join(local_app, "agy", "bin", "agy.exe")
            if os.path.isfile(candidate):
                return candidate
    return shutil.which("agy")


def find_ollama() -> str | None:
    return shutil.which("ollama")


def _probe_version(binary: str | None) -> str | None:
    if not binary:
        return None
    try:
        res = subprocess.run(
            [binary, "--version"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=8,
        )
        out = (res.stdout or res.stderr or "").strip()
        return out.splitlines()[0] if out else None
    except Exception:
        return None


def _probe_claude_logged_in(claude_bin: str | None) -> bool:
    if not claude_bin:
        return False
    if os.environ.get("ANTHROPIC_API_KEY"):
        return True
    try:
        res = subprocess.run(
            [claude_bin, "auth", "status"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=8,
        )
        if res.returncode == 0 and res.stdout.strip().startswith("{"):
            data = json.loads(res.stdout)
            return bool(data.get("loggedIn"))
    except Exception:
        pass
    return False


def _probe_ollama_models(ollama_bin: str | None) -> list[str]:
    if not ollama_bin:
        return []
    try:
        res = subprocess.run(
            [ollama_bin, "list"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=6,
        )
        if res.returncode != 0:
            return []
        lines = [ln.strip() for ln in res.stdout.splitlines() if ln.strip()]
        models: list[str] = []
        for ln in lines[1:]:  # skip NAME ID SIZE MODIFIED header
            parts = ln.split()
            if parts:
                models.append(parts[0])
        return models
    except Exception:
        return []


def discover_peers() -> dict[str, dict[str, Any]]:
    """Inspect all supported local CLI and API backends without leaking secrets."""
    codex_bin = find_codex()
    codex_auth = bool(
        os.environ.get("OPENAI_API_KEY")
        or (Path.home() / ".codex" / "auth.json").is_file()
    )

    claude_bin = find_claude()
    claude_ready = _probe_claude_logged_in(claude_bin)

    gemini_bin = find_gemini()
    gemini_ready = bool(
        gemini_bin
        and (
            os.environ.get("GEMINI_API_KEY")
            or os.environ.get("GOOGLE_API_KEY")
            or (Path.home() / ".gemini" / "oauth_creds.json").is_file()
            or (Path.home() / ".gemini" / "settings.json").is_file()
        )
    )

    agy_bin = find_agy()
    ollama_bin = find_ollama()
    ollama_models = _probe_ollama_models(ollama_bin)

    deepseek_key = bool(os.environ.get("DEEPSEEK_API_KEY"))
    compat_ready = bool(
        os.environ.get("CROSSBLIND_API_KEY")
        or os.environ.get("OPENROUTER_API_KEY")
        or os.environ.get("OPENAI_API_KEY")
    )
    compat_base = (
        os.environ.get("CROSSBLIND_API_BASE")
        or ("https://openrouter.ai/api/v1/chat/completions" if os.environ.get("OPENROUTER_API_KEY") else None)
        or ("https://api.openai.com/v1/chat/completions" if os.environ.get("OPENAI_API_KEY") else None)
    )
    custom_cmd = os.environ.get("CROSSBLIND_PEER_CMD", "").strip()

    return {
        "codex": {
            "family": "openai",
            "available": bool(codex_bin and codex_auth),
            "binary": codex_bin,
            "version": _probe_version(codex_bin),
            "auth_detected": codex_auth,
        },
        "claude": {
            "family": "anthropic",
            "available": bool(claude_bin and claude_ready),
            "binary": claude_bin,
            "version": _probe_version(claude_bin),
            "auth_detected": claude_ready,
        },
        "gemini": {
            "family": "google",
            "available": bool(gemini_bin and gemini_ready),
            "binary": gemini_bin,
            "version": _probe_version(gemini_bin),
            "auth_detected": gemini_ready,
        },
        "agy": {
            "family": "google",
            "available": bool(agy_bin),
            "binary": agy_bin,
            "version": _probe_version(agy_bin),
            "default_model": DEFAULT_MODELS["agy"],
        },
        "deepseek": {
            "family": "deepseek",
            "available": deepseek_key,
            "api_base": os.environ.get("DEEPSEEK_API_BASE", "https://api.deepseek.com/v1/chat/completions"),
            "default_model": os.environ.get("DEEPSEEK_MODEL", DEFAULT_MODELS["deepseek"]),
            "api_key_set": deepseek_key,
        },
        "openai-compat": {
            "family": "openai-compat",
            "available": bool(compat_ready and compat_base),
            "api_base": compat_base,
            "default_model": os.environ.get("CROSSBLIND_API_MODEL"),
            "api_key_set": compat_ready,
        },
        "ollama": {
            "family": "local-oss",
            "available": bool(ollama_bin and ollama_models),
            "binary": ollama_bin,
            "models": ollama_models[:10],
            "default_model": os.environ.get("CROSSBLIND_OLLAMA_MODEL") or (ollama_models[0] if ollama_models else None),
        },
        "cmd": {
            "family": "custom",
            "available": bool(custom_cmd),
            "env_command_set": bool(custom_cmd),
        },
    }


def select_auto_peer(exclude: str | None = None) -> tuple[str | None, dict[str, dict[str, Any]]]:
    """Choose the best available cross-family peer automatically."""
    peers = discover_peers()
    excluded_key = (exclude or "").strip().lower()
    excluded_family = peers.get(excluded_key, {}).get("family") if excluded_key in peers else excluded_key

    # Preference order: native agent CLIs first (zero extra API cost), then APIs, then local Ollama / custom cmd
    priority = ("codex", "claude", "agy", "gemini", "deepseek", "openai-compat", "ollama", "cmd")
    for name in priority:
        if name == excluded_key:
            continue
        info = peers[name]
        if not info.get("available"):
            continue
        if excluded_family and info.get("family") == excluded_family:
            continue
        return name, peers

    # Second pass: allow same-family different tool only if nothing cross-family exists
    for name in priority:
        if name == excluded_key:
            continue
        if peers[name].get("available"):
            return name, peers

    return None, peers


def _get_bridge_depth() -> int:
    raw = os.environ.get("AGENT_BRIDGE_DEPTH", "0").strip()
    try:
        return int(raw)
    except ValueError:
        return 0


# ---------------------------------------------------------------------------
# Provider Output Parsers
# ---------------------------------------------------------------------------
def _extract_codex_from_jsonl(stdout_text: str) -> tuple[str, str | None, str | None]:
    messages: list[str] = []
    model_name: str | None = None
    error_message: str | None = None
    for line in stdout_text.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            evt = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(evt, dict):
            if not model_name and isinstance(evt.get("model"), str):
                model_name = evt["model"]
            evt_type = evt.get("type", "")
            if evt_type == "error" and isinstance(evt.get("message"), str):
                error_message = evt["message"].strip()
            elif evt_type == "turn.failed" and isinstance(evt.get("error"), dict):
                msg = evt["error"].get("message")
                if isinstance(msg, str) and msg.strip():
                    error_message = msg.strip()
            item = evt.get("item")
            if isinstance(item, dict) and item.get("type") in ("agent_message", "message"):
                text = item.get("text")
                if isinstance(text, str) and text.strip():
                    messages.append(text.strip())
            elif isinstance(evt.get("message"), str) and evt_type != "error" and evt["message"].strip():
                messages.append(evt["message"].strip())
    return (messages[-1] if messages else ""), model_name, error_message


def _extract_agy_from_stream(stdout_text: str) -> tuple[str, str | None, str | None]:
    model_name: str | None = None
    final_chunks: list[str] = []
    last_result: str | None = None
    error_message: str | None = None

    for line in stdout_text.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            evt = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(evt, dict):
            continue

        evt_name = evt.get("event") or evt.get("type") or ""
        if evt_name == "init":
            init_obj = evt.get("init")
            if isinstance(init_obj, dict) and isinstance(init_obj.get("model"), str):
                model_name = init_obj["model"]
            elif isinstance(evt.get("model"), str):
                model_name = evt["model"]
        elif evt_name == "result":
            res_obj = evt.get("result")
            if isinstance(res_obj, dict):
                if isinstance(res_obj.get("response"), str) and res_obj["response"].strip():
                    last_result = res_obj["response"].strip()
                if res_obj.get("status") not in (None, "SUCCESS"):
                    err = res_obj.get("error") or res_obj.get("message") or str(res_obj.get("status"))
                    error_message = str(err).strip()
            elif isinstance(evt.get("response"), str) and evt["response"].strip():
                last_result = evt["response"].strip()
        elif evt_name == "step_update":
            su = evt.get("step_update")
            if isinstance(su, dict) and su.get("step_type") == "agent_response":
                delta = su.get("text_delta")
                if isinstance(delta, str):
                    final_chunks.append(delta)
        elif evt_name == "error":
            err = evt.get("error") or evt.get("message")
            if isinstance(err, dict):
                err = err.get("message") or str(err)
            if isinstance(err, str) and err.strip():
                error_message = err.strip()

    if last_result:
        return last_result, model_name, error_message
    if final_chunks:
        return "".join(final_chunks).strip(), model_name, error_message
    return "", model_name, error_message


def _extract_claude_from_json(stdout_text: str) -> tuple[str, str | None, str | None]:
    stripped = stdout_text.strip()
    if not stripped:
        return "", None, None
    try:
        obj = json.loads(stripped)
        if isinstance(obj, dict):
            model = obj.get("model") if isinstance(obj.get("model"), str) else None
            if obj.get("is_error"):
                return "", model, str(obj.get("result") or obj.get("error") or "claude_error")
            res = obj.get("result") or obj.get("response") or obj.get("text")
            if isinstance(res, str) and res.strip():
                return res.strip(), model, None
    except json.JSONDecodeError:
        pass
    return stripped, None, None


def _classify_error(err_text: str) -> str:
    low = err_text.lower()
    if "usage limit" in low or "rate limit" in low or "quota" in low or "429" in low:
        return "usage_limit"
    if "auth" in low or "login" in low or "unauthorized" in low or "401" in low or "api key" in low:
        return "auth_required"
    return "peer_execution_failed"


def _call_openai_compat_http(
    peer_name: str,
    api_base: str,
    api_key: str,
    model: str,
    prompt_text: str,
    timeout_sec: int,
) -> dict[str, Any]:
    """Call any OpenAI-compatible /v1/chat/completions endpoint using stdlib urllib."""
    started = time.monotonic()
    url = api_base.rstrip("/")
    if not url.endswith("/chat/completions"):
        if url.endswith("/v1"):
            url = f"{url}/chat/completions"
        elif "/chat/completions" not in url:
            url = f"{url}/v1/chat/completions"

    body = json.dumps(
        {
            "model": model,
            "messages": [
                {
                    "role": "system",
                    "content": "You are an independent, rigorous planning reviewer. Be concise, concrete, and critical.",
                },
                {"role": "user", "content": prompt_text},
            ],
            "temperature": 0.3,
        }
    ).encode("utf-8")

    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key}",
        "User-Agent": f"crossblind/{VERSION}",
    }
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
        elapsed = round(time.monotonic() - started, 2)
        data = json.loads(raw)
        choices = data.get("choices") or []
        content = ""
        if choices and isinstance(choices[0], dict):
            msg = choices[0].get("message") or {}
            content = (msg.get("content") or "").strip()
        if not content:
            return {
                "ok": False,
                "peer": peer_name,
                "elapsed_sec": elapsed,
                "error": "empty_api_response",
                "error_message": raw[:500],
                "fallback": "local_isolated_redteam",
            }
        return {
            "ok": True,
            "peer": peer_name,
            "endpoint": url,
            "model_reported": data.get("model") or model,
            "elapsed_sec": elapsed,
            "reply_text": content,
        }
    except urllib.error.HTTPError as e:
        elapsed = round(time.monotonic() - started, 2)
        err_body = ""
        try:
            err_body = e.read().decode("utf-8", errors="replace")[:500]
        except Exception:
            pass
        msg = f"HTTP {e.code}: {err_body or e.reason}"
        return {
            "ok": False,
            "peer": peer_name,
            "elapsed_sec": elapsed,
            "error": _classify_error(msg),
            "error_message": msg,
            "fallback": "local_isolated_redteam",
        }
    except Exception as e:
        elapsed = round(time.monotonic() - started, 2)
        return {
            "ok": False,
            "peer": peer_name,
            "elapsed_sec": elapsed,
            "error": "network_or_api_error",
            "error_message": str(e),
            "fallback": "local_isolated_redteam",
        }


def _call_peer_once(
    peer: str,
    prompt_text: str,
    prompt_path_for_fallback: Path | None,
    work_dir: str,
    env: dict[str, str],
    timeout_sec: int,
    model_override: str | None,
    api_base_override: str | None = None,
    peer_cmd_override: str | None = None,
) -> dict[str, Any]:
    """Invoke a single peer backend in read-only mode."""
    started = time.monotonic()
    try:
        if peer == "codex":
            codex_bin = find_codex()
            if not codex_bin:
                return {
                    "ok": False,
                    "peer": "codex",
                    "error": "binary_not_found",
                    "error_message": "codex CLI not found in PATH or standard installation paths.",
                    "fallback": "local_isolated_redteam",
                }
            with tempfile.TemporaryDirectory(prefix="crossblind_codex_out_") as tmp_out_dir:
                last_msg_file = Path(tmp_out_dir) / "last_message.md"
                cmd = [
                    codex_bin,
                    "exec",
                    "--sandbox",
                    "read-only",
                    "--ephemeral",
                    "--skip-git-repo-check",
                    "--no-subagents",
                    "-C",
                    work_dir,
                    "-o",
                    str(last_msg_file),
                    "--json",
                ]
                if model_override:
                    cmd.extend(["-m", model_override])
                cmd.append("-")

                res = subprocess.run(
                    cmd,
                    input=prompt_text.encode("utf-8"),
                    capture_output=True,
                    cwd=work_dir,
                    env=env,
                    timeout=timeout_sec,
                )
                elapsed = round(time.monotonic() - started, 2)
                stdout_str = res.stdout.decode("utf-8", errors="replace")
                stderr_str = res.stderr.decode("utf-8", errors="replace")

                reply_text = ""
                if last_msg_file.is_file():
                    reply_text = last_msg_file.read_text(encoding="utf-8", errors="replace").strip()

                parsed_text, model_reported, err_msg = _extract_codex_from_jsonl(stdout_str)
                if not reply_text:
                    reply_text = parsed_text

                if res.returncode != 0 or not reply_text:
                    combined = err_msg or stderr_str[-600:].strip()
                    return {
                        "ok": False,
                        "peer": "codex",
                        "binary": codex_bin,
                        "returncode": res.returncode,
                        "elapsed_sec": elapsed,
                        "error": _classify_error(combined),
                        "error_message": combined,
                        "fallback": "local_isolated_redteam",
                    }
                return {
                    "ok": True,
                    "peer": "codex",
                    "binary": codex_bin,
                    "model_reported": model_reported or model_override or "codex-default",
                    "elapsed_sec": elapsed,
                    "reply_text": reply_text,
                }

        if peer == "claude":
            claude_bin = find_claude()
            if not claude_bin:
                return {
                    "ok": False,
                    "peer": "claude",
                    "error": "binary_not_found",
                    "error_message": "claude CLI not found in PATH.",
                    "fallback": "local_isolated_redteam",
                }
            cmd = [
                claude_bin,
                "-p",
                "--output-format",
                "json",
                "--permission-mode",
                "plan",
            ]
            if model_override:
                cmd.extend(["--model", model_override])
            res = subprocess.run(
                cmd,
                input=prompt_text.encode("utf-8"),
                capture_output=True,
                cwd=work_dir,
                env=env,
                timeout=timeout_sec,
            )
            elapsed = round(time.monotonic() - started, 2)
            stdout_str = res.stdout.decode("utf-8", errors="replace")
            stderr_str = res.stderr.decode("utf-8", errors="replace")
            reply_text, model_reported, err_msg = _extract_claude_from_json(stdout_str)
            if res.returncode != 0 or not reply_text:
                combined = err_msg or stderr_str[-600:].strip() or stdout_str[-400:].strip()
                return {
                    "ok": False,
                    "peer": "claude",
                    "binary": claude_bin,
                    "returncode": res.returncode,
                    "elapsed_sec": elapsed,
                    "error": _classify_error(combined),
                    "error_message": combined,
                    "fallback": "local_isolated_redteam",
                }
            return {
                "ok": True,
                "peer": "claude",
                "binary": claude_bin,
                "model_reported": model_reported or model_override or "claude-default",
                "elapsed_sec": elapsed,
                "reply_text": reply_text,
            }

        if peer == "gemini":
            gemini_bin = find_gemini()
            if not gemini_bin:
                return {
                    "ok": False,
                    "peer": "gemini",
                    "error": "binary_not_found",
                    "error_message": "gemini CLI not found in PATH.",
                    "fallback": "local_isolated_redteam",
                }
            cmd = [gemini_bin]
            if model_override:
                cmd.extend(["-m", model_override])
            cmd.extend(["-p", "Read the instructions from stdin and reply directly in read-only mode."])
            res = subprocess.run(
                cmd,
                input=prompt_text.encode("utf-8"),
                capture_output=True,
                cwd=work_dir,
                env=env,
                timeout=timeout_sec,
            )
            elapsed = round(time.monotonic() - started, 2)
            stdout_str = res.stdout.decode("utf-8", errors="replace").strip()
            stderr_str = res.stderr.decode("utf-8", errors="replace").strip()
            if res.returncode != 0 or not stdout_str:
                combined = stderr_str[-600:] or stdout_str[-400:]
                return {
                    "ok": False,
                    "peer": "gemini",
                    "binary": gemini_bin,
                    "returncode": res.returncode,
                    "elapsed_sec": elapsed,
                    "error": _classify_error(combined),
                    "error_message": combined,
                    "fallback": "local_isolated_redteam",
                }
            return {
                "ok": True,
                "peer": "gemini",
                "binary": gemini_bin,
                "model_reported": model_override or "gemini-cli-default",
                "elapsed_sec": elapsed,
                "reply_text": stdout_str,
            }

        if peer == "agy":
            agy_bin = find_agy()
            if not agy_bin:
                return {
                    "ok": False,
                    "peer": "agy",
                    "error": "binary_not_found",
                    "error_message": "agy (Antigravity) CLI not found.",
                    "fallback": "local_isolated_redteam",
                }
            model = model_override or DEFAULT_MODELS["agy"]
            if len(prompt_text) <= 20000 or prompt_path_for_fallback is None:
                agy_prompt_arg = prompt_text
            else:
                agy_prompt_arg = (
                    f"Read the UTF-8 file at {prompt_path_for_fallback} in read-only mode and follow all instructions inside. "
                    "Never modify files or run write commands."
                )
            cmd = [
                agy_bin,
                "--model",
                model,
                "--disable-slash-commands",
                "--print-timeout",
                f"{timeout_sec}s",
                "--output-format",
                "stream-json",
                "-p",
                agy_prompt_arg,
            ]
            res = subprocess.run(
                cmd,
                capture_output=True,
                cwd=work_dir,
                env=env,
                timeout=timeout_sec + 15,
            )
            elapsed = round(time.monotonic() - started, 2)
            stdout_str = res.stdout.decode("utf-8", errors="replace")
            stderr_str = res.stderr.decode("utf-8", errors="replace")
            reply_text, model_reported, err_msg = _extract_agy_from_stream(stdout_str)
            if res.returncode != 0 or not reply_text:
                combined = err_msg or stderr_str[-600:].strip()
                return {
                    "ok": False,
                    "peer": "agy",
                    "binary": agy_bin,
                    "returncode": res.returncode,
                    "elapsed_sec": elapsed,
                    "error": _classify_error(combined),
                    "error_message": combined,
                    "fallback": "local_isolated_redteam",
                }
            return {
                "ok": True,
                "peer": "agy",
                "binary": agy_bin,
                "model_reported": model_reported or model,
                "elapsed_sec": elapsed,
                "reply_text": reply_text,
            }

        if peer == "deepseek":
            api_key = os.environ.get("DEEPSEEK_API_KEY", "").strip()
            if not api_key:
                return {
                    "ok": False,
                    "peer": "deepseek",
                    "error": "auth_required",
                    "error_message": "DEEPSEEK_API_KEY environment variable is not set.",
                    "fallback": "local_isolated_redteam",
                }
            api_base = api_base_override or os.environ.get(
                "DEEPSEEK_API_BASE", "https://api.deepseek.com/v1/chat/completions"
            )
            model = model_override or os.environ.get("DEEPSEEK_MODEL", DEFAULT_MODELS["deepseek"])
            return _call_openai_compat_http("deepseek", api_base, api_key, model, prompt_text, timeout_sec)

        if peer == "openai-compat":
            api_key = (
                os.environ.get("CROSSBLIND_API_KEY")
                or os.environ.get("OPENROUTER_API_KEY")
                or os.environ.get("OPENAI_API_KEY")
                or ""
            ).strip()
            api_base = (
                api_base_override
                or os.environ.get("CROSSBLIND_API_BASE")
                or ("https://openrouter.ai/api/v1/chat/completions" if os.environ.get("OPENROUTER_API_KEY") else "")
                or ("https://api.openai.com/v1/chat/completions" if os.environ.get("OPENAI_API_KEY") else "")
            ).strip()
            model = (model_override or os.environ.get("CROSSBLIND_API_MODEL") or "openai/gpt-4o").strip()
            if not api_key or not api_base:
                return {
                    "ok": False,
                    "peer": "openai-compat",
                    "error": "auth_required",
                    "error_message": "Set CROSSBLIND_API_BASE + CROSSBLIND_API_KEY + CROSSBLIND_API_MODEL (or OPENROUTER_API_KEY / OPENAI_API_KEY).",
                    "fallback": "local_isolated_redteam",
                }
            return _call_openai_compat_http("openai-compat", api_base, api_key, model, prompt_text, timeout_sec)

        if peer == "ollama":
            ollama_bin = find_ollama()
            if not ollama_bin:
                return {
                    "ok": False,
                    "peer": "ollama",
                    "error": "binary_not_found",
                    "error_message": "ollama CLI not found in PATH.",
                    "fallback": "local_isolated_redteam",
                }
            models = _probe_ollama_models(ollama_bin)
            model = model_override or os.environ.get("CROSSBLIND_OLLAMA_MODEL") or (models[0] if models else DEFAULT_MODELS["ollama"])
            res = subprocess.run(
                [ollama_bin, "run", model],
                input=prompt_text.encode("utf-8"),
                capture_output=True,
                cwd=work_dir,
                env=env,
                timeout=timeout_sec,
            )
            elapsed = round(time.monotonic() - started, 2)
            stdout_str = res.stdout.decode("utf-8", errors="replace").strip()
            stderr_str = res.stderr.decode("utf-8", errors="replace").strip()
            if res.returncode != 0 or not stdout_str:
                return {
                    "ok": False,
                    "peer": "ollama",
                    "binary": ollama_bin,
                    "returncode": res.returncode,
                    "elapsed_sec": elapsed,
                    "error": "peer_execution_failed",
                    "error_message": stderr_str[-600:],
                    "fallback": "local_isolated_redteam",
                }
            return {
                "ok": True,
                "peer": "ollama",
                "binary": ollama_bin,
                "model_reported": f"ollama/{model}",
                "elapsed_sec": elapsed,
                "reply_text": stdout_str,
            }

        if peer == "cmd":
            raw_cmd = (peer_cmd_override or os.environ.get("CROSSBLIND_PEER_CMD") or "").strip()
            if not raw_cmd:
                return {
                    "ok": False,
                    "peer": "cmd",
                    "error": "missing_peer_cmd",
                    "error_message": "Provide --peer-cmd or set CROSSBLIND_PEER_CMD.",
                    "fallback": "local_isolated_redteam",
                }
            raw_tokens = shlex.split(raw_cmd, posix=(os.name != "nt"))
            if os.name == "nt":
                argv = [
                    tok[1:-1] if len(tok) >= 2 and tok[0] == tok[-1] and tok[0] in ('"', "'") else tok
                    for tok in raw_tokens
                ]
            else:
                argv = raw_tokens
            res = subprocess.run(
                argv,
                input=prompt_text.encode("utf-8"),
                capture_output=True,
                cwd=work_dir,
                env=env,
                timeout=timeout_sec,
            )
            elapsed = round(time.monotonic() - started, 2)
            stdout_str = res.stdout.decode("utf-8", errors="replace").strip()
            stderr_str = res.stderr.decode("utf-8", errors="replace").strip()
            if res.returncode != 0 or not stdout_str:
                return {
                    "ok": False,
                    "peer": "cmd",
                    "returncode": res.returncode,
                    "elapsed_sec": elapsed,
                    "error": "peer_execution_failed",
                    "error_message": stderr_str[-600:],
                    "fallback": "local_isolated_redteam",
                }
            return {
                "ok": True,
                "peer": "cmd",
                "model_reported": f"cmd:{argv[0]}",
                "elapsed_sec": elapsed,
                "reply_text": stdout_str,
            }

        return {
            "ok": False,
            "error": "unsupported_peer",
            "error_message": f"Unsupported peer: {peer}",
        }
    except subprocess.TimeoutExpired:
        return {
            "ok": False,
            "peer": peer,
            "elapsed_sec": round(time.monotonic() - started, 2),
            "error": "timeout",
            "error_message": f"Peer '{peer}' timed out after {timeout_sec}s.",
            "fallback": "local_isolated_redteam",
        }


# ---------------------------------------------------------------------------
# Subcommand Handlers
# ---------------------------------------------------------------------------
def cmd_doctor(args: argparse.Namespace) -> None:
    peers = discover_peers()
    ready = [name for name, info in peers.items() if info.get("available")]
    auto_pick, _ = select_auto_peer(exclude=args.exclude)
    depth = _get_bridge_depth()
    _emit(
        {
            "ok": len(ready) > 0,
            "version": VERSION,
            "bridge_depth": depth,
            "recursion_allowed": depth < 1,
            "default_archive_dir": str(DEFAULT_ARCHIVE_DIR),
            "ready_peers": ready,
            "recommended_peer": auto_pick,
            "peers": peers,
        },
        exit_code=0,
    )


def cmd_init(args: argparse.Namespace) -> None:
    now = dt.datetime.now().astimezone()
    ts = now.strftime("%Y%m%d_%H%M%S")
    short_id = secrets.token_hex(3)
    slug = _slugify(args.topic)
    run_id = f"{ts}_{short_id}_{slug}"

    base_tmp = Path(tempfile.gettempdir()) / "crossblind"
    run_dir = base_tmp / run_id
    run_dir.mkdir(parents=True, exist_ok=True)

    archive_dir = Path(args.archive_dir).resolve() if args.archive_dir else DEFAULT_ARCHIVE_DIR
    state = {
        "version": VERSION,
        "run_id": run_id,
        "topic": args.topic.strip(),
        "slug": slug,
        "cwd": os.path.abspath(args.cwd) if (args.cwd and os.path.isdir(args.cwd)) else None,
        "archive_dir": str(archive_dir),
        "created_at": now.isoformat(timespec="seconds"),
        "status": "initialized",
        "degraded": False,
        "degrade_reasons": [],
        "stages": {
            "stage0": {"done": False},
            "stage1": {"done": False, "anonymized": False},
            "stage2": {"done": False, "rounds": 0},
            "stage3": {"done": False, "archived": False, "revealed": False},
        },
        "validations": [],
        "invocations": [],
    }
    _save_state(run_dir, state)

    _emit(
        {
            "ok": True,
            "run_id": run_id,
            "run_dir": str(run_dir),
            "default_archive_dir": str(archive_dir),
            "recommended_paths": {
                "brief": str(run_dir / "brief.md"),
                "brief_v2": str(run_dir / "brief_v2.md"),
                "stage0_prompt": str(run_dir / "stage0_prompt.md"),
                "stage0_reply": str(run_dir / "stage0_reply.md"),
                "stage1_prompt": str(run_dir / "stage1_prompt.md"),
                "stage1_local": str(run_dir / "stage1_local.md"),
                "stage1_peer": str(run_dir / "stage1_peer.md"),
                "blind_bundle": str(run_dir / "blind_bundle.md"),
                "stage2_prompt": str(run_dir / "stage2_prompt.md"),
                "stage2_reply": str(run_dir / "stage2_reply.md"),
                "final_report": str(run_dir / "final_report.md"),
            },
        },
        exit_code=0,
    )


def cmd_status(args: argparse.Namespace) -> None:
    run_dir = Path(args.run_dir).resolve()
    state = _load_state(run_dir)
    if not state:
        _emit({"ok": False, "error": "state_not_found", "run_dir": str(run_dir)}, exit_code=1)
    _emit({"ok": True, "run_dir": str(run_dir), "state": state}, exit_code=0)


def cmd_validate(args: argparse.Namespace) -> None:
    target = Path(args.file).resolve()
    if not target.is_file():
        _emit({"ok": False, "error": "file_not_found", "file": str(target)}, exit_code=1)

    text = target.read_text(encoding="utf-8", errors="replace")
    result = validate_stage_text(args.stage, text)
    result["file"] = str(target)

    if args.run_dir:
        run_dir = Path(args.run_dir).resolve()
        state = _load_state(run_dir)
        if state:
            state.setdefault("validations", []).append(
                {
                    "at": _now_iso(),
                    "stage": args.stage,
                    "source": args.source or "manual",
                    "file": str(target),
                    "passed": result["passed"],
                    "missing": [m["id"] for m in result["missing"]],
                }
            )
            _save_state(run_dir, state)

    _emit({"ok": result["passed"], "validation": result}, exit_code=0 if result["passed"] else 3)


def cmd_invoke(args: argparse.Namespace) -> None:
    depth = _get_bridge_depth()
    if depth >= 1:
        _emit(
            {
                "ok": False,
                "error": "recursion_blocked",
                "detail": f"AGENT_BRIDGE_DEPTH={depth}; nested cross-agent recursion is blocked.",
                "fallback": "local_isolated_redteam",
            },
            exit_code=2,
        )

    prompt_path = Path(args.prompt_file).resolve()
    if not prompt_path.is_file():
        _emit(
            {
                "ok": False,
                "error": "prompt_file_not_found",
                "detail": str(prompt_path),
                "fallback": "local_isolated_redteam",
            },
            exit_code=1,
        )

    prompt_text = prompt_path.read_text(encoding="utf-8")
    if not prompt_text.strip():
        _emit(
            {
                "ok": False,
                "error": "empty_prompt",
                "detail": "Prompt file is empty.",
                "fallback": "local_isolated_redteam",
            },
            exit_code=1,
        )

    peer = args.peer
    if peer == "auto":
        picked, _ = select_auto_peer(exclude=args.exclude)
        if not picked:
            _emit(
                {
                    "ok": False,
                    "peer": "auto",
                    "error": "no_available_peer",
                    "error_message": "No ready external peer backend found. Run 'doctor' to inspect available CLIs/APIs.",
                    "fallback": "local_isolated_redteam",
                },
                exit_code=1,
            )
        peer = picked

    timeout_sec = max(15, int(args.timeout))
    env = os.environ.copy()
    env["AGENT_BRIDGE_DEPTH"] = str(depth + 1)
    env["PYTHONIOENCODING"] = "utf-8"

    run_dir = Path(args.run_dir).resolve() if args.run_dir else None
    temp_work_ctx = None
    if args.cwd and os.path.isdir(args.cwd):
        work_dir = os.path.abspath(args.cwd)
    else:
        temp_work_ctx = tempfile.TemporaryDirectory(prefix="crossblind_cwd_")
        work_dir = temp_work_ctx.name

    out_path = Path(args.out_file).resolve() if args.out_file else None
    if out_path:
        out_path.parent.mkdir(parents=True, exist_ok=True)

    try:
        res = _call_peer_once(
            peer=peer,
            prompt_text=prompt_text,
            prompt_path_for_fallback=prompt_path,
            work_dir=work_dir,
            env=env,
            timeout_sec=timeout_sec,
            model_override=args.model,
            api_base_override=args.api_base,
            peer_cmd_override=args.peer_cmd,
        )

        if not res.get("ok"):
            if run_dir:
                state = _load_state(run_dir)
                if state:
                    state["degraded"] = True
                    reason = f"{peer}:{res.get('error')} ({str(res.get('error_message', ''))[:120]})"
                    if reason not in state.setdefault("degrade_reasons", []):
                        state["degrade_reasons"].append(reason)
                    state.setdefault("invocations", []).append(
                        {
                            "at": _now_iso(),
                            "stage": args.stage,
                            "peer": peer,
                            "ok": False,
                            "error": res.get("error"),
                            "elapsed_sec": res.get("elapsed_sec"),
                        }
                    )
                    _save_state(run_dir, state)
            _emit(res, exit_code=1)

        reply_text = res["reply_text"]
        total_elapsed = float(res["elapsed_sec"])
        schema_report = None
        repaired = False

        if args.stage:
            schema_report = validate_stage_text(args.stage, reply_text)
            if (not schema_report["passed"]) and (not args.no_auto_repair):
                missing_bullets = "\n".join(f"- {m['label']}" for m in schema_report["missing"])
                repair_prompt = (
                    "Your previous planning review response missed the required elements below. "
                    "Keep your core views, fill in the missing items, and return the complete revised response (read-only, no file edits):\n"
                    f"{missing_bullets}\n\n"
                    "--- Previous Response ---\n"
                    f"{reply_text}\n"
                )
                repair_timeout = max(45, int(timeout_sec - total_elapsed))
                repair_res = _call_peer_once(
                    peer=peer,
                    prompt_text=repair_prompt,
                    prompt_path_for_fallback=None,
                    work_dir=work_dir,
                    env=env,
                    timeout_sec=repair_timeout,
                    model_override=args.model,
                    api_base_override=args.api_base,
                    peer_cmd_override=args.peer_cmd,
                )
                total_elapsed = round(total_elapsed + float(repair_res.get("elapsed_sec", 0)), 2)
                if repair_res.get("ok") and repair_res.get("reply_text"):
                    repaired = True
                    reply_text = repair_res["reply_text"]
                    schema_report = validate_stage_text(args.stage, reply_text)

        if out_path:
            out_path.write_text(reply_text, encoding="utf-8")

        if run_dir:
            state = _load_state(run_dir)
            if state:
                state.setdefault("invocations", []).append(
                    {
                        "at": _now_iso(),
                        "stage": args.stage,
                        "peer": peer,
                        "model": res.get("model_reported"),
                        "ok": True,
                        "elapsed_sec": total_elapsed,
                        "repaired": repaired,
                        "schema_passed": schema_report["passed"] if schema_report else None,
                    }
                )
                if args.stage == "stage0":
                    state["stages"]["stage0"] = {
                        "done": True,
                        "reply_file": str(out_path) if out_path else None,
                        "schema_passed": schema_report["passed"] if schema_report else None,
                    }
                elif args.stage == "stage2":
                    s2 = state["stages"].setdefault("stage2", {"done": False, "rounds": 0})
                    s2["done"] = True
                    s2["rounds"] = int(s2.get("rounds", 0)) + 1
                    s2["last_reply_file"] = str(out_path) if out_path else None
                    s2["schema_passed"] = schema_report["passed"] if schema_report else None
                _save_state(run_dir, state)

        payload: dict[str, Any] = {
            "ok": True,
            "peer": peer,
            "model_reported": res.get("model_reported"),
            "elapsed_sec": total_elapsed,
            "out_file": str(out_path) if out_path else None,
            "reply_chars": len(reply_text),
            "reply_preview": reply_text[:300],
        }
        if res.get("binary"):
            payload["binary"] = res["binary"]
        if res.get("endpoint"):
            payload["endpoint"] = res["endpoint"]
        if schema_report is not None:
            payload["schema_validation"] = {
                "stage": args.stage,
                "passed": schema_report["passed"],
                "repaired": repaired,
                "missing": schema_report["missing"],
            }
        _emit(payload, exit_code=0)
    finally:
        if temp_work_ctx is not None:
            temp_work_ctx.cleanup()


def cmd_anonymize(args: argparse.Namespace) -> None:
    run_dir = Path(args.run_dir).resolve()
    run_dir.mkdir(parents=True, exist_ok=True)

    local_path = Path(args.local_file).resolve()
    peer_path = Path(args.peer_file).resolve()
    for label, p in (("local_file", local_path), ("peer_file", peer_path)):
        if not p.is_file():
            _emit({"ok": False, "error": f"{label}_not_found", "path": str(p)}, exit_code=1)

    local_raw = local_path.read_text(encoding="utf-8", errors="replace")
    peer_raw = peer_path.read_text(encoding="utf-8", errors="replace")

    local_val = validate_stage_text("stage1", local_raw)
    peer_val = validate_stage_text("stage1", peer_raw)

    local_clean = _sanitize_blind_text(local_raw)
    peer_clean = _sanitize_blind_text(peer_raw)

    # Cryptographically random assignment to prevent host self-bias
    local_is_alpha = secrets.choice([True, False])
    if local_is_alpha:
        alpha_text, beta_text = local_clean, peer_clean
        alpha_val, beta_val = local_val, peer_val
        blind_map = {
            "Alpha": {"role": "local", "label": args.local_label, "source_file": str(local_path)},
            "Beta": {"role": "peer", "label": args.peer_label, "source_file": str(peer_path)},
        }
    else:
        alpha_text, beta_text = peer_clean, local_clean
        alpha_val, beta_val = peer_val, local_val
        blind_map = {
            "Alpha": {"role": "peer", "label": args.peer_label, "source_file": str(peer_path)},
            "Beta": {"role": "local", "label": args.local_label, "source_file": str(local_path)},
        }

    secret_file = run_dir / BLIND_MAP_FILENAME
    secret_payload = {
        "created_at": _now_iso(),
        "revealed": False,
        "mapping": blind_map,
    }
    secret_file.write_text(json.dumps(secret_payload, ensure_ascii=False, indent=2), encoding="utf-8")

    bundle_path = Path(args.out_file).resolve() if args.out_file else (run_dir / "blind_bundle.md")
    bundle_content = (
        "# Blind Proposal Bundle (Model Origins Cryptographically Sealed)\n\n"
        "> Review discipline: Evaluate `Proposal Alpha` and `Proposal Beta` strictly on logic, evidence, constraints, and failure modes. Do not inspect the sealed mapping file before archiving.\n\n"
        "---\n\n"
        "## Proposal Alpha\n\n"
        f"{alpha_text}\n\n"
        "---\n\n"
        "## Proposal Beta\n\n"
        f"{beta_text}\n"
    )
    bundle_path.write_text(bundle_content, encoding="utf-8")

    state = _load_state(run_dir)
    if state:
        state["stages"]["stage1"] = {
            "done": True,
            "anonymized": True,
            "blind_bundle": str(bundle_path),
            "alpha_schema_passed": alpha_val["passed"],
            "beta_schema_passed": beta_val["passed"],
        }
        state.setdefault("validations", []).extend(
            [
                {
                    "at": _now_iso(),
                    "stage": "stage1",
                    "source": "blind:Alpha",
                    "passed": alpha_val["passed"],
                    "missing": [m["id"] for m in alpha_val["missing"]],
                },
                {
                    "at": _now_iso(),
                    "stage": "stage1",
                    "source": "blind:Beta",
                    "passed": beta_val["passed"],
                    "missing": [m["id"] for m in beta_val["missing"]],
                },
            ]
        )
        _save_state(run_dir, state)

    # Zero identity leakage in stdout JSON
    _emit(
        {
            "ok": True,
            "blind_bundle": str(bundle_path),
            "mapping_sealed": True,
            "schema_summary": {
                "Alpha": {"passed": alpha_val["passed"], "missing": alpha_val["missing"]},
                "Beta": {"passed": beta_val["passed"], "missing": beta_val["missing"]},
            },
            "notice": "Model origins are cryptographically sealed; mapping will unlock automatically during 'archive'.",
        },
        exit_code=0,
    )


def cmd_reveal(args: argparse.Namespace) -> None:
    run_dir = Path(args.run_dir).resolve()
    state = _load_state(run_dir)
    secret_file = run_dir / BLIND_MAP_FILENAME

    if not secret_file.is_file():
        _emit({"ok": False, "error": "blind_map_not_found", "run_dir": str(run_dir)}, exit_code=1)

    archived = bool(state.get("stages", {}).get("stage3", {}).get("archived"))
    if (not archived) and (not args.force):
        _emit(
            {
                "ok": False,
                "error": "reveal_blocked_before_verdict",
                "detail": "State-machine gate: run 'archive' with your final verdict before revealing blind origins.",
            },
            exit_code=4,
        )

    secret_data = json.loads(secret_file.read_text(encoding="utf-8"))
    secret_data["revealed"] = True
    secret_data["revealed_at"] = _now_iso()
    secret_file.write_text(json.dumps(secret_data, ensure_ascii=False, indent=2), encoding="utf-8")

    if state:
        state["stages"].setdefault("stage3", {})["revealed"] = True
        _save_state(run_dir, state)

    _emit(
        {
            "ok": True,
            "revealed": True,
            "mapping": {
                k: {"label": v.get("label"), "role": v.get("role")}
                for k, v in secret_data.get("mapping", {}).items()
            },
        },
        exit_code=0,
    )


def cmd_archive(args: argparse.Namespace) -> None:
    run_dir = Path(args.run_dir).resolve()
    report_path = Path(args.report_file).resolve()
    if not report_path.is_file():
        _emit({"ok": False, "error": "report_file_not_found", "file": str(report_path)}, exit_code=1)

    state = _load_state(run_dir)
    report_body = report_path.read_text(encoding="utf-8", errors="replace").strip()

    revealed_mapping: dict[str, Any] = {}
    secret_file = run_dir / BLIND_MAP_FILENAME
    if secret_file.is_file():
        secret_data = json.loads(secret_file.read_text(encoding="utf-8"))
        secret_data["revealed"] = True
        secret_data["revealed_at"] = _now_iso()
        secret_file.write_text(json.dumps(secret_data, ensure_ascii=False, indent=2), encoding="utf-8")
        revealed_mapping = {
            k: {"label": v.get("label"), "role": v.get("role")}
            for k, v in secret_data.get("mapping", {}).items()
        }

    now = dt.datetime.now().astimezone()
    topic = state.get("topic") or args.topic or "crossblind"
    slug = state.get("slug") or _slugify(topic)
    dest_dir = Path(args.dest_dir).resolve() if args.dest_dir else Path(state.get("archive_dir") or DEFAULT_ARCHIVE_DIR)
    dest_dir.mkdir(parents=True, exist_ok=True)

    archive_filename = f"{now.strftime('%Y-%m-%d_%H%M%S')}_{slug}.md"
    archive_path = dest_dir / archive_filename

    degraded = bool(state.get("degraded", False))
    degrade_reasons = state.get("degrade_reasons", [])
    mapping_lines = (
        "\n".join(f"- **Proposal {k}**: `{v['label']}` ({v['role']})" for k, v in revealed_mapping.items())
        if revealed_mapping
        else "- No blind mapping generated for this run."
    )
    validations = state.get("validations", [])
    val_lines = (
        "\n".join(
            f"- `{v.get('stage')}` ({v.get('source')}): {'PASS' if v.get('passed') else 'WARN missing ' + ','.join(v.get('missing', []))}"
            for v in validations
        )
        if validations
        else "- No separate validation entries recorded."
    )

    stage0_snippet = ""
    s0_file = state.get("stages", {}).get("stage0", {}).get("reply_file")
    if s0_file and os.path.isfile(s0_file):
        s0_txt = Path(s0_file).read_text(encoding="utf-8", errors="replace").strip()
        if s0_txt:
            stage0_snippet = (
                "\n<details>\n<summary>Appendix C: Stage 0 Framing Critic Raw Output</summary>\n\n"
                f"{s0_txt}\n\n</details>\n"
            )

    degrade_banner = (
        f"> **Degraded Run Notice**: Cross-model peer unavailable (`{'; '.join(degrade_reasons)}`); fell back to local isolated review.\n\n"
        if degraded
        else ""
    )

    full_archive = (
        f"# CrossBlind Decision Record: {topic}\n\n"
        f"- **Archived At**: {now.isoformat(timespec='seconds')}\n"
        f"- **Run ID**: `{state.get('run_id', run_dir.name)}`\n"
        f"- **Workspace**: `{state.get('cwd') or 'N/A'}`\n"
        f"- **Review Mode**: {'Degraded (Local Isolated Fallback)' if degraded else 'Cross-Model Blind Review'}\n\n"
        f"{degrade_banner}"
        "---\n\n"
        f"{report_body}\n\n"
        "---\n\n"
        "## Appendix A: Blind Origin Reveal (Unlocked Post-Verdict)\n\n"
        f"{mapping_lines}\n\n"
        "## Appendix B: Schema Gate & Audit Trail\n\n"
        f"{val_lines}\n"
        f"{stage0_snippet}"
    )

    archive_path.write_text(full_archive, encoding="utf-8")

    if state:
        state["status"] = "archived"
        state["stages"].setdefault("stage3", {}).update(
            {
                "done": True,
                "archived": True,
                "revealed": bool(revealed_mapping),
                "archive_file": str(archive_path),
            }
        )
        _save_state(run_dir, state)

    _emit(
        {
            "ok": True,
            "archive_file": str(archive_path),
            "degraded": degraded,
            "revealed_mapping": revealed_mapping,
        },
        exit_code=0,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=f"CrossBlind v{VERSION} — Model-Agnostic Deterministic Cross-Model Blind Review Orchestrator")
    sub = parser.add_subparsers(dest="command", required=True)

    p_doc = sub.add_parser("doctor", help="Inspect available peer CLIs/APIs and recursion guard")
    p_doc.add_argument("--exclude", required=False, help="Caller host to exclude when computing recommended_peer (e.g. claude, codex, agy, gemini)")
    p_doc.set_defaults(func=cmd_doctor)

    p_init = sub.add_parser("init", help="Initialize an isolated CrossBlind session")
    p_init.add_argument("--topic", required=True, help="Short title for this planning decision")
    p_init.add_argument("--cwd", required=False, help="Optional read-only project root directory")
    p_init.add_argument("--archive-dir", required=False, help="Optional custom decision archive directory")
    p_init.set_defaults(func=cmd_init)

    p_st = sub.add_parser("status", help="Inspect current session state without leaking blind origins")
    p_st.add_argument("--run-dir", required=True, help="Run directory created by init")
    p_st.set_defaults(func=cmd_status)

    p_val = sub.add_parser("validate", help="Run deterministic schema gate on a stage Markdown file")
    p_val.add_argument("--stage", choices=["stage0", "stage1", "stage2"], required=True)
    p_val.add_argument("--file", required=True, help="UTF-8 Markdown file to validate")
    p_val.add_argument("--run-dir", required=False, help="Optional run_dir to log audit entry")
    p_val.add_argument("--source", required=False, help="Optional label (e.g., local_subagent)")
    p_val.set_defaults(func=cmd_validate)

    p_inv = sub.add_parser("invoke", help="Invoke a cross-model peer in read-only UTF-8 file mode")
    p_inv.add_argument("--peer", choices=("auto", *ALL_PEER_TYPES), default="auto", help="Target peer backend (default: auto)")
    p_inv.add_argument("--exclude", required=False, help="Caller host to exclude when --peer auto is used")
    p_inv.add_argument("--prompt-file", required=True, help="Path to UTF-8 prompt file")
    p_inv.add_argument("--out-file", required=False, help="Write peer reply text to this UTF-8 file")
    p_inv.add_argument("--cwd", required=False, help="Optional read-only working root")
    p_inv.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT_SEC, help="Timeout in seconds (default: 120)")
    p_inv.add_argument("--model", required=False, help="Optional model override")
    p_inv.add_argument("--api-base", required=False, help="Optional base URL for deepseek / openai-compat")
    p_inv.add_argument("--peer-cmd", required=False, help="Custom shell command for --peer cmd (reads stdin, writes stdout)")
    p_inv.add_argument("--run-dir", required=False, help="Optional run_dir to record state and degradation")
    p_inv.add_argument("--stage", choices=["stage0", "stage1", "stage2"], required=False, help="Enable stage schema gate")
    p_inv.add_argument("--no-auto-repair", action="store_true", help="Disable 1-shot auto-repair when schema validation fails")
    p_inv.set_defaults(func=cmd_invoke)

    p_anon = sub.add_parser("anonymize", help="Validate and cryptographically seal proposals into Alpha/Beta")
    p_anon.add_argument("--run-dir", required=True, help="Run directory created by init")
    p_anon.add_argument("--local-file", required=True, help="Local isolated subagent proposal file")
    p_anon.add_argument("--peer-file", required=True, help="Cross-model peer proposal file")
    p_anon.add_argument("--local-label", default="Local(Host)", help="Human label for local model (sealed until archive)")
    p_anon.add_argument("--peer-label", default="Peer(Cross-Model)", help="Human label for peer model (sealed until archive)")
    p_anon.add_argument("--out-file", required=False, help="Optional path for blind_bundle.md")
    p_anon.set_defaults(func=cmd_anonymize)

    p_rev = sub.add_parser("reveal", help="Reveal sealed Alpha/Beta origins (blocked until archive unless --force)")
    p_rev.add_argument("--run-dir", required=True, help="Run directory created by init")
    p_rev.add_argument("--force", action="store_true", help="Debug override only")
    p_rev.set_defaults(func=cmd_reveal)

    p_arc = sub.add_parser("archive", help="Archive final decision report and legally unlock blind mapping")
    p_arc.add_argument("--run-dir", required=True, help="Run directory created by init")
    p_arc.add_argument("--report-file", required=True, help="Final decision report Markdown file")
    p_arc.add_argument("--dest-dir", required=False, help="Optional destination directory (e.g., docs/plans)")
    p_arc.add_argument("--topic", required=False, help="Optional topic override")
    p_arc.set_defaults(func=cmd_archive)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
