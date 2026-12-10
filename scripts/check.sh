#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

echo "==> [1/8] Anti-tampering check (# noqa / # type: ignore must include '- <reason>')"
.venv/bin/python - <<'PY'
import pathlib
import re
import sys

SUPPRESSION_RE = re.compile(r"#\s*(?:noqa|type:\s*ignore)\b")
REASON_RE = re.compile(r"#\s*(?:noqa|type:\s*ignore)\b[^\n]*\s-\s+\S")

targets = [pathlib.Path("chatbot.py")]
targets.extend(sorted(pathlib.Path("src").rglob("*.py")))

violations: list[str] = []
for path in targets:
    if not path.exists():
        continue
    for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if SUPPRESSION_RE.search(line) and not REASON_RE.search(line):
            violations.append(f"{path}:{lineno}: {line.strip()}")

if violations:
    print("ERROR: Bare suppression comments without '- <reason>' are forbidden:", file=sys.stderr)
    for item in violations:
        print(f"  {item}", file=sys.stderr)
    sys.exit(1)
print("OK: No bare suppression comments found.")
PY

echo "==> [2/8] Ruff lint"
.venv/bin/ruff check src chatbot.py tests evals

echo "==> [3/8] Ruff format check"
.venv/bin/ruff format --check src chatbot.py tests evals

echo "==> [4/8] Mypy strict type check"
.venv/bin/mypy src chatbot.py

echo "==> [5/8] Vulture dead-code check"
.venv/bin/vulture src chatbot.py --min-confidence 80

echo "==> [6/8] Deptry dependency hygiene check"
.venv/bin/deptry .

echo "==> [7/8] Import-linter architectural boundary check"
.venv/bin/lint-imports

echo "==> [8/8] Pytest unit + integration suites"
.venv/bin/pytest tests/unit tests/integration -q
