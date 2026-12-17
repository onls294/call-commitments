"""The PreToolUse hook that keeps Claude out of data/gold/holdout/ and away from writing data/gold/.
Runs the script as Claude Code does: JSON on stdin, exit code 2 = blocked."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

HOOK = Path(__file__).resolve().parent.parent / ".claude/hooks/protect_gold.py"
ROOT = "C:\\Users\\Luis Angel\\call-commitments"          # a path with a space, as on Luis's PC


def run(tool, **args):
    event = {"tool_name": tool, "tool_input": args}
    return subprocess.run([sys.executable, str(HOOK)], input=json.dumps(event), capture_output=True, text=True)


@pytest.mark.parametrize("tool, args", [
    ("Read", {"file_path": f"{ROOT}\\data\\gold\\holdout\\call-21.json"}),
    ("Read", {"file_path": "data/gold/holdout/call-21.json"}),
    ("Grep", {"pattern": "owner", "path": f"{ROOT}\\data\\gold\\holdout"}),
    ("Glob", {"pattern": "data/gold/holdout/**/*"}),
    ("Bash", {"command": "cat data/gold/holdout/call-21.json"}),
    ("PowerShell", {"command": "Get-Content data\\gold\\HoldOut\\call-21.json"}),
    ("Bash", {"command": "cat data/gold/*/*.json"}),                       # wildcard reaches the held-out set
    ("Bash", {"command": "grep -r owner data/gold"}),
    ("Edit", {"file_path": f"{ROOT}\\data\\gold\\tune\\call-01.json", "old_string": "a", "new_string": "b"}),
    ("Write", {"file_path": "data/gold/tune/call-01.json", "content": "{}"}),
    ("Bash", {"command": "echo '{}' > data/gold/tune/call-01.json"}),
    ("PowerShell", {"command": "Set-Content data/gold/tune/call-01.json '{}'"}),
    ("Read", {"file_path": f"{ROOT}\\eval\\proposed\\c16-llamada-larga-con-ruido.json"}),   # future held-out answers
    ("Grep", {"pattern": "owner", "path": "eval/proposed"}),
    ("Bash", {"command": "cat eval/proposed/*.json"}),
])
def test_blocked(tool, args):
    result = run(tool, **args)
    assert result.returncode == 2 and result.stderr.strip()


@pytest.mark.parametrize("tool, args", [
    ("Read", {"file_path": f"{ROOT}\\data\\gold\\tune\\call-01.json"}),      # reading the tuning labels is fine
    ("Bash", {"command": "cat data/gold/tune/call-01.json"}),
    ("Read", {"file_path": f"{ROOT}\\app\\queue.py"}),
    ("Edit", {"file_path": f"{ROOT}\\app\\ui.py", "old_string": "a", "new_string": "b"}),
    ("Bash", {"command": ".venv/Scripts/python -m pytest -q"}),
    ("Grep", {"pattern": "SKIP LOCKED", "path": f"{ROOT}\\app"}),
    ("Bash", {"command": ".venv/Scripts/python -m scripts.propose_labels"}),     # running the script is fine
    ("Read", {"file_path": f"{ROOT}\\eval\\calls\\c16-llamada-larga-con-ruido.txt"}),
])
def test_allowed(tool, args):
    assert run(tool, **args).returncode == 0
