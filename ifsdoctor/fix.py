"""Mechanical, safe rewrites for common buildfile mistakes."""
from __future__ import annotations

import difflib
import re

from .parser import find_comment, leading_groups

HEADER = "# Added by ifsdoctor fix: files required by binaries in this image"
FIXABLE = {"IFS002", "IFS003", "IFS006", "IFS007", "IFS010", "IFS012", "IFS013"}


def apply(text: str, diagnostics: list) -> str:
    """Return fixed text. Line-local fixes first, then missing files appended."""
    lines = text.splitlines(keepends=True)
    hashes = sorted({(d.line, d.col) for d in diagnostics if d.rule == "IFS010"},
                    reverse=True)
    for ln, col in hashes:
        ln_text = lines[ln - 1]
        if ln_text[col - 1:col] == "#":
            lines[ln - 1] = ln_text[:col - 1] + " " + ln_text[col - 1:]
    syntax_lines = {d.line for d in diagnostics if d.rule in ("IFS002", "IFS003")}
    for ln in sorted(syntax_lines):
        lines[ln - 1] = _fix_brackets(lines[ln - 1])
    for d in diagnostics:
        if d.rule == "IFS006":
            lines[d.line - 1] = lines[d.line - 1].replace("physical=", "virtual=", 1)
        elif d.rule == "IFS007":
            m = re.search(r"CPU '([^']+)'.*did you mean '([^']+)'", d.message)
            if m:
                lines[d.line - 1] = lines[d.line - 1].replace(
                    f"={m.group(1)},", f"={m.group(2)},", 1)

    additions, seen = [], set()
    for d in diagnostics:
        if d.rule == "IFS012":
            m = re.search(r"needs '([^']+)'", d.message)
            if m and m.group(1) not in seen:
                seen.add(m.group(1))
                additions.append(m.group(1))
        elif d.rule == "IFS013" and d.fix:
            spec = d.fix.split("'")[1]
            if spec not in seen:
                seen.add(spec)
                additions.append(spec)
    out = "".join(lines)
    if additions:
        if out and not out.endswith("\n"):
            out += "\n"
        if not _ends_with_fix_block(out):
            out += "\n" + HEADER + "\n"
        out += "".join(a + "\n" for a in additions)
    return out


def _ends_with_fix_block(text: str) -> bool:
    """True when the file ends with the block an earlier fix pass appended."""
    i = text.rfind(HEADER)
    if i < 0:
        return False
    tail = text[i + len(HEADER):].strip("\n").splitlines()
    return all(t.strip() and not t.lstrip().startswith("#") for t in tail)


def _fix_brackets(line: str) -> str:
    cpos, _ = find_comment(line)
    head, comment = (line, "") if cpos < 0 else (line[:cpos], line[cpos:])
    nl = ""
    if head.endswith("\n") and not comment:
        head, nl = head[:-1], "\n"
    indent = head[:len(head) - len(head.lstrip())]
    groups, rest, _ = leading_groups(head)
    if not groups:
        return line
    tokens = []
    for inner, _ in groups:
        inner = re.sub(r"\s*=\s*", "=", inner.strip())
        tokens.append(inner)
    merged = "[" + " ".join(t for t in tokens if t) + "]"
    new = indent + merged + (" " + rest if rest else "")
    if comment:
        new = new.rstrip() + " " + comment
    return new + nl


def diff(old: str, new: str, path: str) -> str:
    return "".join(difflib.unified_diff(old.splitlines(keepends=True),
                                        new.splitlines(keepends=True),
                                        fromfile=f"a/{path}", tofile=f"b/{path}"))
