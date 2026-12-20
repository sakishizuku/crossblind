#!/usr/bin/env python3
"""
Plan Council Cross-Platform Installer (Zero Dependencies)

Deploys skills/plan-council into one or more AI coding agent skill directories
(Claude Code, Codex, Antigravity, Gemini CLI, Cursor, OpenCode, or a project-local
.agents/skills directory) and immediately runs `council.py doctor` to verify
available cross-model peers.

Usage:
  python install.py --target auto
  python install.py --target claude codex
  python install.py --target all
  python install.py --project /path/to/repo
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parent
SKILL_SRC = REPO_ROOT / "skills" / "plan-council"
HOME = Path.home()

HOST_TARGETS: dict[str, tuple[Path, Path]] = {
    # host_key: (detect_root_dir, target_skill_dir)
    "claude": (HOME / ".claude", HOME / ".claude" / "skills" / "plan-council"),
    "codex": (HOME / ".codex", HOME / ".codex" / "skills" / "plan-council"),
    "antigravity": (HOME / ".gemini" / "config", HOME / ".gemini" / "config" / "skills" / "plan-council"),
    "gemini": (HOME / ".gemini", HOME / ".gemini" / "skills" / "plan-council"),
    "cursor": (HOME / ".cursor", HOME / ".cursor" / "skills" / "plan-council"),
    "opencode": (HOME / ".config" / "opencode", HOME / ".config" / "opencode" / "skills" / "plan-council"),
}


def install_to(dest: Path, dry_run: bool = False) -> None:
    if dry_run:
        print(f"[dry-run] Would install plan-council -> {dest}")
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(SKILL_SRC, dest)
    print(f"[installed] {dest}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Install Plan Council skill into local AI coding agents.")
    parser.add_argument(
        "--target",
        nargs="+",
        choices=("auto", "all", *HOST_TARGETS.keys()),
        default=["auto"],
        help="Target agent(s) to install into (default: auto-detect installed hosts).",
    )
    parser.add_argument(
        "--project",
        required=False,
        help="Install project-locally into <project>/.agents/skills/plan-council instead of global home dirs.",
    )
    parser.add_argument("--dry-run", action="store_true", help="Print target paths without copying files.")
    parser.add_argument("--skip-doctor", action="store_true", help="Skip running `council.py doctor` after install.")
    args = parser.parse_args()

    if not (SKILL_SRC / "SKILL.md").is_file() or not (SKILL_SRC / "scripts" / "council.py").is_file():
        print(f"Error: skill source not found at {SKILL_SRC}", file=sys.stderr)
        sys.exit(1)

    installed_paths: list[Path] = []

    if args.project:
        proj_dest = Path(args.project).resolve() / ".agents" / "skills" / "plan-council"
        install_to(proj_dest, dry_run=args.dry_run)
        installed_paths.append(proj_dest)
    else:
        targets: list[str] = []
        if "all" in args.target:
            targets = list(HOST_TARGETS.keys())
        elif "auto" in args.target:
            for host, (detect_dir, _) in HOST_TARGETS.items():
                if detect_dir.exists():
                    targets.append(host)
            if not targets:
                print(
                    "No known global agent config directories detected (~/.claude, ~/.codex, ~/.gemini, ~/.cursor, ~/.config/opencode).\n"
                    "Tip: specify explicitly, e.g. `python install.py --target claude` or `python install.py --project .`"
                )
                sys.exit(0)
        else:
            targets = list(dict.fromkeys(args.target))

        for host in targets:
            _, dest = HOST_TARGETS[host]
            install_to(dest, dry_run=args.dry_run)
            installed_paths.append(dest)

    if (not args.dry_run) and (not args.skip_doctor) and installed_paths:
        council_script = installed_paths[0] / "scripts" / "council.py"
        print("\n--- Running cross-model peer doctor ---")
        subprocess.run([sys.executable, str(council_script), "doctor"], check=False)


if __name__ == "__main__":
    main()
