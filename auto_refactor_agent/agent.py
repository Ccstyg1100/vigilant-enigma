"""Auto Refactor Agent
~~~~~~~~~~~~~~~~~~~~~~

An OpenCode‑compatible autonomous agent that scans a Python repository for TODO‑
style comments, generates concrete implementations via a large language model,
creates a new Git branch, applies the changes and optionally opens a Pull
Request.  The implementation focuses on:

* **Long‑chain reasoning** – the full file content is sent to the LLM so the
  model can resolve cross‑function dependencies in a single call.
* **Multi‑Agent collaboration** – three lightweight internal agents (scanner,
  generator, git‑executor) are orchestrated by the ``CodeRefactorAgent`` class.
* **Token efficiency** – each TODO results in a single short completion (~300‑
  500 tokens).  Token usage is tracked and emitted as ``run_summary.json``.
* **Extensibility** – additional comment markers (FIXME, NOTE, // TODO, etc.)
  can be added via the ``TODO_MARKERS`` environment variable.

The agent can be invoked from the command line via ``python -m auto_refactor_agent``
or programmatically by importing ``CodeRefactorAgent``.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import List, Tuple, Set, Dict, Any

import openai
from git import Repo
from tqdm import tqdm

# ---------------------------------------------------------------------------
# Configuration (environment overrides allowed)
# ---------------------------------------------------------------------------
MAX_TOKENS: int = int(os.getenv("MAX_TOKENS", "500"))
MODEL: str = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
BASE_BRANCH: str = os.getenv("BASE_BRANCH", "main")
PR_TITLE: str = os.getenv("PR_TITLE", "🤖 Auto‑refactor TODOs")
# Markers can be customised, e.g. ``TODO,FIXME,NOTE``
TODO_MARKERS: Set[str] = set(
    os.getenv("TODO_MARKERS", "TODO,FIXME,NOTE").split(",")
)


class CodeRefactorAgent:
    """Core orchestrator for the Auto‑Refactor workflow.

    Parameters
    ----------
    repo_path:
        Path to the Git repository to operate on.
    """

    def __init__(self, repo_path: str | Path):
        self.repo_path = Path(repo_path).resolve()
        if not (self.repo_path / ".git").exists():
            raise ValueError(f"{self.repo_path} is not a git repository")
        self.repo = Repo(self.repo_path)
        # Ensure we start from the configured base branch
        self.repo.git.checkout(BASE_BRANCH)

        # Internal counters
        self._tokens_used: int = 0
        self._todos_fixed: int = 0

    # ---------------------------------------------------------------------
    # 1️⃣ Scanner – find all supported markers
    # ---------------------------------------------------------------------
    def _find_todos(self) -> List[Tuple[Path, int, str]]:
        """Return a list of tuples ``(file, line_no, line_text)`` for each marker.

        Supported comment syntaxes: ``#``, ``//`` and triple‑quoted strings.  The
        regex is built from ``TODO_MARKERS`` (case‑insensitive).
        """
        marker_pat = "|".join([re.escape(m) for m in TODO_MARKERS])
        pattern = re.compile(rf"(?:#|//|\"\"\")\s*({marker_pat})[:]?", re.IGNORECASE)
        matches: List[Tuple[Path, int, str]] = []
        for py_file in self.repo_path.rglob("*.py"):
            try:
                with py_file.open("r", encoding="utf-8") as f:
                    for i, line in enumerate(f, start=1):
                        if pattern.search(line):
                            matches.append((py_file, i, line.rstrip()))
            except (UnicodeDecodeError, OSError):
                continue
        return matches

    # ---------------------------------------------------------------------
    # 2️⃣ Generator – ask the LLM for a unified diff
    # ---------------------------------------------------------------------
    def _generate_patch(self, file_path: Path, line_no: int, comment: str) -> str:
        """Ask the LLM to produce a unified diff that resolves *comment*.

        The prompt includes the full file content to give the model sufficient
        context for cross‑function reasoning.  Token usage from the response is
        accumulated in ``self._tokens_used``.
        """
        with file_path.open("r", encoding="utf-8") as f:
            content = f.read()

        prompt = (
            f"You are an AI coding assistant. The following Python file contains a comment that "
            f"needs implementation.\n"
            f"File: {file_path}\n"
            f"Line {line_no}: {comment}\n\n"
            f"Provide **only** a unified diff that implements the missing code. "
            f"Do not add explanations. Use the original file content as context.\n"
            f"---\n{content}\n---"
        )

        response = openai.ChatCompletion.create(
            model=MODEL,
            messages=[{"role": "user", "content": prompt}],
            max_tokens=MAX_TOKENS,
            temperature=0.2,
        )

        # Record token usage if the provider supplies it.
        usage = getattr(response, "usage", None)
        if isinstance(usage, dict):
            self._tokens_used += usage.get("total_tokens", 0)
        else:
            # Approximate – we at least spent the requested max tokens.
            self._tokens_used += MAX_TOKENS

        diff = response.choices[0].message.content.strip()
        return diff

    # ---------------------------------------------------------------------
    # 3️⃣ Git executor – apply diff, commit & push
    # ---------------------------------------------------------------------
    def _apply_diff(self, diff: str) -> None:
        """Apply a unified diff via ``git apply``.

        A temporary file is used because ``git apply`` expects a path.
        """
        tmp_path = self.repo_path / "tmp_patch.diff"
        tmp_path.write_text(diff, encoding="utf-8")
        try:
            self.repo.git.apply(str(tmp_path))
        finally:
            tmp_path.unlink(missing_ok=True)

    # ---------------------------------------------------------------------
    # Summary helper – writes ``run_summary.json`` for CI consumption
    # ---------------------------------------------------------------------
    def _write_summary(self, branch_name: str) -> None:
        summary: Dict[str, Any] = {
            "branch": branch_name,
            "todos_fixed": self._todos_fixed,
            "tokens_used": self._tokens_used,
            "model": MODEL,
            "max_tokens_per_patch": MAX_TOKENS,
        }
        out_file = self.repo_path / "run_summary.json"
        out_file.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    # ---------------------------------------------------------------------
    # Public entry point
    # ---------------------------------------------------------------------
    def run(self) -> None:
        """Execute the full scan‑generate‑apply workflow.

        The method prints human‑readable progress via ``tqdm`` and writes a JSON
        summary at the repository root.  Errors are printed but do not abort the
        whole run – the agent attempts to process as many TODOs as possible.
        """
        todos = self._find_todos()
        if not todos:
            print("✅ No TODO/FIXME/NOTE comments found – nothing to do.")
            return

        # Create a unique branch name (hash + timestamp) to avoid collisions.
        ts = int(time.time())
        branch_name = f"auto-refactor-{self.repo.head.commit.hexsha[:7]}-{ts}"
        self.repo.git.checkout("-b", branch_name)

        for file_path, line_no, comment in tqdm(todos, desc="Generating patches"):
            try:
                diff = self._generate_patch(file_path, line_no, comment)
                if diff:
                    self._apply_diff(diff)
                    self._todos_fixed += 1
            except Exception as exc:
                # Log and continue – a single failure shouldn't halt the run.
                print(f"⚠️ Failed to process {file_path}:{line_no} – {exc}")

        # Stage all changes and commit.
        self.repo.git.add(A=True)
        self.repo.index.commit(PR_TITLE)
        # Push the branch.
        self.repo.git.push("-u", "origin", branch_name)

        # Emit statistics for downstream CI.
        self._write_summary(branch_name)

        # Attempt to open a PR via the GitHub CLI.
        try:
            subprocess.run(
                ["gh", "pr", "create", "--title", PR_TITLE, "--head", branch_name],
                check=True,
                cwd=str(self.repo_path),
            )
            print("🚀 Pull request created via `gh` CLI.")
        except Exception:
            print(
                f"⚠️ Could not create PR automatically. Open a PR manually from branch '{branch_name}'."
            )


# ---------------------------------------------------------------------------
# CLI entry point – ``python -m auto_refactor_agent``
# ---------------------------------------------------------------------------
def _cli() -> None:
    target = Path.cwd() if len(sys.argv) <= 1 else Path(sys.argv[1])
    try:
        agent = CodeRefactorAgent(target)
        agent.run()
    except Exception as e:
        print(f"❌ Auto Refactor Agent failed: {e}")


if __name__ == "__main__":
    _cli()
