#!/usr/bin/env python3
"""
CrossBlind Cross-Platform Installer (Zero Dependencies)

Deploys skills/crossblind into one or more AI coding agent skill directories
(Claude Code, Codex, Antigravity, Gemini CLI, Cursor, OpenCode, or a project-local
.agents/skills directory) and immediately runs `crossblind.py doctor` to verify
available cross-model peers.

By default, an existing installation is preserved in a timestamped sibling backup
directory (`crossblind.backup.<timestamp>`). Pass `--force` to overwrite without
creating a backup.

Usage:
  python install.py --target auto
  python install.py --target claude codex
  python install.py --target all
  python install.py --project /path/to/repo
  python install.py --project /path/to/repo --force
"""

from __future__ import annotations

import argparse
import datetime as dt
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Optional


REPO_ROOT = Path(__file__).resolve().parent
SKILL_SRC = REPO_ROOT / "skills" / "crossblind"
HOME = Path.home()

HOST_TARGETS: dict[str, tuple[Path, Path]] = {
    # host_key: (detect_root_dir, target_skill_dir)
    "claude": (HOME / ".claude", HOME / ".claude" / "skills" / "crossblind"),
    "codex": (HOME / ".codex", HOME / ".codex" / "skills" / "crossblind"),
    "antigravity": (HOME / ".gemini" / "config", HOME / ".gemini" / "config" / "skills" / "crossblind"),
    "gemini": (HOME / ".gemini", HOME / ".gemini" / "skills" / "crossblind"),
    "cursor": (HOME / ".cursor", HOME / ".cursor" / "skills" / "crossblind"),
    "opencode": (HOME / ".config" / "opencode", HOME / ".config" / "opencode" / "skills" / "crossblind"),
}


def _next_backup_path(dest: Path) -> Path:
    ts = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    candidate = dest.parent / f"{dest.name}.backup.{ts}"
    counter = 1
    while candidate.exists():
        candidate = dest.parent / f"{dest.name}.backup.{ts}_{counter}"
        counter += 1
    return candidate


def install_to(dest: Path, dry_run: bool = False, force: bool = False) -> Optional[Path]:
    backup_dir: Optional[Path] = None
    if dest.exists():
        if force:
            if dry_run:
                print(f"[dry-run] Would overwrite existing install at {dest} (--force)")
            else:
                shutil.rmtree(dest)
                print(f"[overwrite] Replacing existing install at {dest} (--force)")
        else:
            backup_dir = _next_backup_path(dest)
            if dry_run:
                print(f"[dry-run] Would back up existing install {dest} -> {backup_dir}")
            else:
                shutil.move(str(dest), str(backup_dir))
                print(f"[backup] Preserved existing install at {backup_dir}")

    if dry_run:
        print(f"[dry-run] Would install crossblind -> {dest}")
        return backup_dir

    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(SKILL_SRC, dest)
    print(f"[installed] {dest}")
    return backup_dir


def main() -> None:
    parser = argparse.ArgumentParser(description="Install CrossBlind skill into local AI coding agents.")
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
        help="Install project-locally into <project>/.agents/skills/crossblind instead of global home dirs.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Overwrite existing crossblind installation without creating a timestamped backup.",
    )
    parser.add_argument("--dry-run", action="store_true", help="Print target paths without copying files.")
    parser.add_argument("--skip-doctor", action="store_true", help="Skip running `crossblind.py doctor` after install.")
    args = parser.parse_args()

    if not (SKILL_SRC / "SKILL.md").is_file() or not (SKILL_SRC / "scripts" / "crossblind.py").is_file():
        print(f"Error: skill source not found at {SKILL_SRC}", file=sys.stderr)
        sys.exit(1)

    installed_paths: list[Path] = []

    if args.project:
        proj_dest = Path(args.project).resolve() / ".agents" / "skills" / "crossblind"
        install_to(proj_dest, dry_run=args.dry_run, force=args.force)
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
                    "No known global agent config directories detected "
                    "(~/.claude, ~/.codex, ~/.gemini/config, ~/.gemini, ~/.cursor, ~/.config/opencode).\n"
                    "Tip: specify explicitly, e.g. `python install.py --target claude` or `python install.py --project .`"
                )
                sys.exit(0)
        else:
            targets = list(dict.fromkeys(args.target))

        for host in targets:
            _, dest = HOST_TARGETS[host]
            install_to(dest, dry_run=args.dry_run, force=args.force)
            installed_paths.append(dest)

    if (not args.dry_run) and (not args.skip_doctor) and installed_paths:
        script_path = installed_paths[0] / "scripts" / "crossblind.py"
        print("\n--- Running cross-model peer doctor ---")
        subprocess.run([sys.executable, str(script_path), "doctor"], check=False)


if __name__ == "__main__":
    main()
