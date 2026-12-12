#!/usr/bin/env python3
"""Scan shell files for patterns that are risky on the Kindle's old BusyBox.

  python3 kindle/tests/scan_shell.py FILE ...     (no files: the display scripts)

Exits 1 and lists each hit if any pattern is found. Whole-line comments are
skipped (they may name the rules), but an em dash is flagged anywhere. With
no files it scans the scripts on the display path: the loop, both display
launchers and the fetch test. survey.sh is left out on purpose: it already
ran on the Kindle and uses the forbidden word to test for it.
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))

PATTERNS = [
    (r"\bcommand\b", 'the word "command" (not on this Kindle)'),
    (r"\bnohup\b", "nohup (not on this Kindle; use setsid)"),
    (r"\[\[|\]\]", "double brackets (bash only)"),
    (r"^\s*[A-Za-z_][A-Za-z0-9_]*=\(", "array assignment (bash only)"),
    (r"\$\{[A-Za-z_][A-Za-z0-9_]*\[", "array use (bash only)"),
    (r"[<>]\(", "process substitution (bash only)"),
    (r"\$'", "$'...' quoting (bash only)"),
    (r"^\s*function\s", "function keyword (bash only)"),
    (r"^\s*source\s", "source (use a dot)"),
    (r"\$\{[A-Za-z_][A-Za-z0-9_]*:( -)?[0-9]", "substring expansion (bash only)"),
    # New for endless mode: "tail -1" style is not proven on this Kindle.
    # (fetch_test.sh's "head -1" ran there, so head is not flagged.)
    (r"\btail\s+-[0-9]", "old-style tail count (use tail -n N)"),
    (r"\b(?:\d{1,3}\.){3}\d{1,3}\b", "a hard-coded IP address"),
    (r"\.local\b", "a .local name"),
]


def scan(path):
    hits = []
    for n, line in enumerate(open(path, errors="replace").read().splitlines(), 1):
        if "\u2014" in line:
            hits.append(f"{path}:{n}: em dash: {line.strip()}")
        if line.lstrip().startswith("#"):
            continue
        for pat, why in PATTERNS:
            if re.search(pat, line):
                hits.append(f"{path}:{n}: {why}: {line.strip()}")
    return hits


def main(files):
    if not files:
        files = [os.path.join(ROOT, "kindle", "kindle-display", "bin", f) for f in
                 ("display_loop.sh", "display_test.sh", "display_endless.sh", "fetch_test.sh")]
    hits = []
    for f in files:
        hits += scan(f)
    for h in hits:
        print(h)
    print(f"scanned {len(files)} file(s): {'clean' if not hits else str(len(hits)) + ' hit(s)'}")
    return 1 if hits else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
