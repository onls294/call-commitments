"""PreToolUse hook: Claude does not write the labels in data/gold/ and does not READ the held-out set in
data/gold/holdout/.

Why: the labels are Luis's (the same model must not write the code and its answer key), and the session that tunes
the prompt must not see the held-out calls it will be tested on (AT-19). Claude Code sends the tool call as JSON on
stdin; exit code 2 blocks it and stderr is shown to Claude as the reason.

A guard rail, not a sandbox: a shell command that never names the folder (e.g. `grep -r . .` from the root) is not
caught here. The `.ignore` file at the root keeps ripgrep-based search (Grep, Glob) out of the held-out folder.

eval/proposed/ (added 16 Dec) holds the labels a separate model proposed for all 30 calls, before Luis reviews them and
picks the 10 he holds out: so it holds the future held-out answers too. Claude does not open, list or search it. The
script that writes it (scripts/propose_labels.py) is run by naming the script, which does not name the folder.
"""
import json
import re
import sys

GOLD = "data/gold"
HOLDOUT = "holdout"
PROPOSED = "eval/proposed"
WRITE = re.compile(r">|\bsed\s+-i|\brm\b|\bmv\b|\btee\b|\bcp\b|Set-Content|Out-File|Remove-Item|Move-Item|Add-Content"
                   r"|Copy-Item|New-Item|\bopen\(|write_text|\bgit\s+(checkout|restore|reset|rm|mv)\b", re.IGNORECASE)
# Case-insensitive: the command is lowercased before matching, so "-R" is "-r" here.
RECURSIVE = re.compile(r"\*|\s-[a-z]*r|\bfind\b|Get-ChildItem|\bls\b|\bdir\b|\btar\b|\bzip\b", re.IGNORECASE)


def reason(tool: str, args: dict) -> str | None:
    text = json.dumps(args, ensure_ascii=False).replace("\\\\", "/").lower()
    if HOLDOUT in text:
        return "data/gold/holdout/ is the held-out set: Claude does not open it, list it or search it."
    if PROPOSED in text:
        return ("eval/proposed/ holds the model's proposals for all 30 calls, the future held-out ones included: "
                "Claude does not open, list, search or change it. Luis reviews it.")
    if tool in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
        path = (args.get("file_path") or args.get("notebook_path") or "").replace("\\", "/").lower()
        if f"{GOLD}/" in path:
            return "data/gold/ holds Luis's labels: Claude does not change them. If a test fails, fix the code."
    if tool in ("Bash", "PowerShell"):
        command = args.get("command", "").replace("\\", "/").lower()
        if GOLD in command and WRITE.search(command):
            return "data/gold/ holds Luis's labels: Claude does not change them from the shell either."
        if GOLD in command and RECURSIVE.search(command):
            return "A recursive or wildcard command over data/gold/ would reach the held-out set: name the file."
    return None


if __name__ == "__main__":
    event = json.load(sys.stdin)
    why = reason(event.get("tool_name", ""), event.get("tool_input", {}) or {})
    if why:
        print(why, file=sys.stderr)
        sys.exit(2)
