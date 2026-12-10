"""Check every `fixed/NN-name` branch: its exploit test must pass there (attack blocked) and the full
suite must stay green. Uses temporary git worktrees; run from the repo root:

    python scripts/check_fixed_branches.py
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, check=True, capture_output=True, text=True).stdout


def main() -> int:
    branches = [
        b.strip() for b in git("branch", "--list", "fixed/*", "--format=%(refname:short)").splitlines()
    ]
    if not branches:
        print("no fixed/* branches")
        return 1
    failed = []
    for branch in branches:
        with tempfile.TemporaryDirectory() as tmp:
            wt = Path(tmp) / "wt"
            git("worktree", "add", "--detach", str(wt), branch)
            try:
                env = dict(os.environ, PYTHONPATH=str(wt / "src"))  # the branch's code, not the installed one
                proc = subprocess.run(
                    [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"],
                    cwd=wt,
                    env=env,
                    capture_output=True,
                    text=True,
                )
                flipped = "VULNERABLE = False" in "".join(
                    p.read_text(encoding="utf-8") for p in wt.glob("exploits/*/test_exploit.py")
                )
            finally:
                git("worktree", "remove", "--force", str(wt))
        ok = proc.returncode == 0 and flipped
        last = (proc.stdout.strip().splitlines() or ["?"])[-1]
        print(f"{'OK  ' if ok else 'FAIL'} {branch:28} {last}")
        if not ok:
            failed.append(branch)
            print(proc.stdout[-2000:])
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
