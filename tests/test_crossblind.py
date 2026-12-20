"""Zero-dependency unit test suite for CrossBlind."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parent.parent
CROSSBLIND_SCRIPT = REPO_ROOT / "skills" / "crossblind" / "scripts" / "crossblind.py"
INSTALL_SCRIPT = REPO_ROOT / "install.py"


def run_crossblind(*args: str, env_extra: dict[str, str] | None = None) -> tuple[int, dict, str]:
    env = os.environ.copy()
    env.pop("AGENT_BRIDGE_DEPTH", None)
    if env_extra:
        env.update(env_extra)
    res = subprocess.run(
        [sys.executable, str(CROSSBLIND_SCRIPT), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        timeout=30,
    )
    payload = json.loads(res.stdout) if res.stdout.strip().startswith("{") else {}
    return res.returncode, payload, res.stdout


class CrossBlindTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_root = Path(tempfile.mkdtemp(prefix="test_crossblind_"))
        self.archive_dir = self.tmp_root / "archives"

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp_root, ignore_errors=True)

    def test_doctor_lists_all_backends(self) -> None:
        rc, data, _ = run_crossblind("doctor", "--exclude", "claude")
        self.assertEqual(rc, 0)
        self.assertEqual(data["version"], "1.0.0")
        for backend in ("codex", "claude", "gemini", "agy", "deepseek", "openai-compat", "ollama", "cmd"):
            self.assertIn(backend, data["peers"])

    def test_recursion_guard_blocks_nested_calls(self) -> None:
        prompt = self.tmp_root / "p.md"
        prompt.write_text("hello", encoding="utf-8")
        rc, data, _ = run_crossblind(
            "invoke", "--peer", "codex", "--prompt-file", str(prompt),
            env_extra={"AGENT_BRIDGE_DEPTH": "1"},
        )
        self.assertEqual(rc, 2)
        self.assertFalse(data["ok"])
        self.assertEqual(data["error"], "recursion_blocked")

    def test_full_state_machine_blind_seal_and_archive(self) -> None:
        rc, init_data, _ = run_crossblind(
            "init", "--topic", "Auth Migration: Plan/v2?", "--archive-dir", str(self.archive_dir)
        )
        self.assertEqual(rc, 0)
        run_dir = Path(init_data["run_dir"])
        self.addCleanup(lambda: shutil.rmtree(run_dir, ignore_errors=True))

        # Negative schema test
        bad_file = run_dir / "bad.md"
        bad_file.write_text("Looks good to me.", encoding="utf-8")
        rc, v_bad, _ = run_crossblind("validate", "--stage", "stage1", "--file", str(bad_file), "--run-dir", str(run_dir))
        self.assertEqual(rc, 3)
        self.assertFalse(v_bad["ok"])

        # Bilingual positive stage1 drafts with accidental identity headers
        local_f = run_dir / "stage1_local.md"
        peer_f = run_dir / "stage1_peer.md"
        local_f.write_text(
            "Author: Claude\nAs Claude, here is my view.\n"
            "## Proposal & Architecture\nAdopt a modular adapter pattern with explicit read-only sandboxing, step 1 state init, step 2 blind review.\n"
            "## Core Assumptions\n1. Users already have at least one CLI or API key.\n2. Plans remain under 10k tokens.\n"
            "## Failure Modes & Rejected Alternatives\nPrimary risk is slow peer timeout; rejected heavy MCP daemons due to ops trade-offs.",
            encoding="utf-8",
        )
        peer_f.write_text(
            "来源：DeepSeek\n我是 DeepSeek，下面给出独立方案。\n"
            "## 推荐方案与步骤\n采用确定性状态机加本地文件传参，分四阶段推进并附带验证门禁，彻底消除命令行转义问题。\n"
            "## 核心假设\n1. 本机具备 Python 3.10+ 运行时；2. 规划任务优先保证低摩擦与可审计。\n"
            "## 失效风险与替代路线\n最大风险是跨端配额耗尽导致降级；否决了自建 Web 服务方案以降低维护成本。",
            encoding="utf-8",
        )

        # Anonymize must seal origins with zero leakage in stdout
        rc, anon_data, anon_raw = run_crossblind(
            "anonymize",
            "--run-dir", str(run_dir),
            "--local-file", str(local_f),
            "--peer-file", str(peer_f),
            "--local-label", "Claude-Opus",
            "--peer-label", "DeepSeek-R1",
        )
        self.assertEqual(rc, 0)
        self.assertTrue(anon_data["mapping_sealed"])
        self.assertNotIn("Claude-Opus", anon_raw)
        self.assertNotIn("DeepSeek-R1", anon_raw)
        self.assertTrue(anon_data["schema_summary"]["Alpha"]["passed"])
        self.assertTrue(anon_data["schema_summary"]["Beta"]["passed"])

        # Status BEFORE archive must not leak blind origins
        rc, st_pre, st_pre_raw = run_crossblind("status", "--run-dir", str(run_dir))
        self.assertEqual(rc, 0)
        self.assertTrue(st_pre["ok"])
        self.assertNotIn("Claude-Opus", st_pre_raw)
        self.assertNotIn("DeepSeek-R1", st_pre_raw)
        stage3_pre = st_pre["state"]["stages"]["stage3"]
        self.assertFalse(stage3_pre["archived"])
        self.assertFalse(stage3_pre["revealed"])

        bundle_text = Path(anon_data["blind_bundle"]).read_text(encoding="utf-8")
        self.assertNotIn("Author: Claude", bundle_text)
        self.assertNotIn("来源：DeepSeek", bundle_text)
        self.assertNotIn("As Claude", bundle_text)
        self.assertNotIn("我是 DeepSeek", bundle_text)

        # Reveal BEFORE archive MUST fail with exit code 4
        rc, rev_blocked, _ = run_crossblind("reveal", "--run-dir", str(run_dir))
        self.assertEqual(rc, 4)
        self.assertEqual(rev_blocked["error"], "reveal_blocked_before_verdict")

        # Validate stage2 (English)
        s2_f = run_dir / "stage2.md"
        s2_f.write_text(
            "Critique of Proposal Alpha vs Proposal Beta divergence on persistence:\n"
            "Evidence & probe: Run a 5-minute benchmark prototype on SQLite WAL latency; pre-mortem highlights lock contention.\n"
            "Verdict: REVISE — latency is a factual disagreement while deployment footprint is a value trade-off.",
            encoding="utf-8",
        )
        rc, v_s2, _ = run_crossblind("validate", "--stage", "stage2", "--file", str(s2_f), "--run-dir", str(run_dir))
        self.assertEqual(rc, 0)
        self.assertTrue(v_s2["ok"])

        # Archive unlocks mapping legally
        report_f = run_dir / "final_report.md"
        report_f.write_text("## Recommended Plan\nUse the deterministic state machine with UTF-8 file transport.\n", encoding="utf-8")
        rc, arc_data, _ = run_crossblind("archive", "--run-dir", str(run_dir), "--report-file", str(report_f))
        self.assertEqual(rc, 0)
        archive_path = Path(arc_data["archive_file"])
        self.assertTrue(archive_path.is_file())
        archive_text = archive_path.read_text(encoding="utf-8")
        self.assertIn("Appendix A: Blind Origin Reveal", archive_text)
        self.assertIn("Appendix B: Schema Gate & Audit Trail", archive_text)
        self.assertEqual(set(arc_data["revealed_mapping"].keys()), {"Alpha", "Beta"})

        # Status AFTER archive reflects archived & revealed state
        rc, st_post, _ = run_crossblind("status", "--run-dir", str(run_dir))
        self.assertEqual(rc, 0)
        stage3_post = st_post["state"]["stages"]["stage3"]
        self.assertTrue(stage3_post["archived"])
        self.assertTrue(stage3_post["revealed"])

        # Reveal AFTER archive succeeds
        rc, rev_ok, _ = run_crossblind("reveal", "--run-dir", str(run_dir))
        self.assertEqual(rc, 0)
        self.assertTrue(rev_ok["revealed"])

    def test_custom_cmd_peer_and_auto_repair(self) -> None:
        # Mock external CLI that fails schema on first call, succeeds on repair call
        marker = self.tmp_root / "called_once.flag"
        mock_cli = self.tmp_root / "mock_peer.py"
        mock_cli.write_text(
            "import sys, pathlib\n"
            f"flag = pathlib.Path(r'{marker}')\n"
            "_ = sys.stdin.read()\n"
            "if not flag.exists():\n"
            "    flag.write_text('1')\n"
            "    print('Too brief.')\n"
            "else:\n"
            "    print('1. Problem framing: disguises a preset solution as the real need.\\n"
            "2. Missing constraints: memory budget and offline boundary.\\n"
            "3. Unknown to verify first: actual corpus size and latency target.')\n",
            encoding="utf-8",
        )

        rc, init_data, _ = run_crossblind("init", "--topic", "cmd-repair-test", "--archive-dir", str(self.archive_dir))
        self.assertEqual(rc, 0)
        run_dir = Path(init_data["run_dir"])
        self.addCleanup(lambda: shutil.rmtree(run_dir, ignore_errors=True))

        prompt_f = run_dir / "s0_prompt.md"
        prompt_f.write_text("Evaluate problem framing.", encoding="utf-8")
        out_f = run_dir / "s0_reply.md"

        peer_cmd = f'"{sys.executable}" "{mock_cli}"'
        rc, inv_data, _ = run_crossblind(
            "invoke",
            "--peer", "cmd",
            "--peer-cmd", peer_cmd,
            "--run-dir", str(run_dir),
            "--stage", "stage0",
            "--prompt-file", str(prompt_f),
            "--out-file", str(out_f),
        )
        self.assertEqual(rc, 0)
        self.assertTrue(inv_data["ok"])
        self.assertTrue(inv_data["schema_validation"]["passed"])
        self.assertTrue(inv_data["schema_validation"]["repaired"])
        self.assertTrue(out_f.is_file())

    def test_installer_project_mode_backup_and_force(self) -> None:
        proj = self.tmp_root / "demo_proj"
        proj.mkdir()
        skills_dir = proj / ".agents" / "skills"
        installed_dir = skills_dir / "crossblind"

        # 1. Initial install
        res1 = subprocess.run(
            [sys.executable, str(INSTALL_SCRIPT), "--project", str(proj), "--skip-doctor"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=20,
        )
        self.assertEqual(res1.returncode, 0, res1.stderr)
        self.assertTrue((installed_dir / "SKILL.md").is_file())
        self.assertTrue((installed_dir / "scripts" / "crossblind.py").is_file())

        # 2. Re-install without --force must back up existing install preserving custom edits
        marker_backup = installed_dir / "custom_note.txt"
        marker_backup.write_text("keep-me", encoding="utf-8")
        res2 = subprocess.run(
            [sys.executable, str(INSTALL_SCRIPT), "--project", str(proj), "--skip-doctor"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=20,
        )
        self.assertEqual(res2.returncode, 0, res2.stderr)
        self.assertFalse(marker_backup.exists())
        backups = list(skills_dir.glob("crossblind.backup.*"))
        self.assertEqual(len(backups), 1)
        self.assertTrue((backups[0] / "custom_note.txt").is_file())
        self.assertEqual((backups[0] / "custom_note.txt").read_text(encoding="utf-8"), "keep-me")

        # 3. Re-install with --force overwrites cleanly without adding another backup
        marker_force = installed_dir / "discard_me.txt"
        marker_force.write_text("overwrite-me", encoding="utf-8")
        res3 = subprocess.run(
            [sys.executable, str(INSTALL_SCRIPT), "--project", str(proj), "--force", "--skip-doctor"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=20,
        )
        self.assertEqual(res3.returncode, 0, res3.stderr)
        self.assertFalse(marker_force.exists())
        backups_after_force = list(skills_dir.glob("crossblind.backup.*"))
        self.assertEqual(len(backups_after_force), 1)


if __name__ == "__main__":
    unittest.main()
