"""Output formats: human text, JSON and SARIF 2.1.0."""
from __future__ import annotations

import json
import os
import sys

from . import __version__, rules

_COLORS = {"error": "\033[31m", "warning": "\033[33m", "info": "\033[36m"}
_RESET, _BOLD, _DIM = "\033[0m", "\033[1m", "\033[2m"


def _use_color(stream) -> bool:
    return hasattr(stream, "isatty") and stream.isatty() and "NO_COLOR" not in os.environ


def text(results, stream=sys.stdout, color: bool | None = None, show_source=True) -> None:
    color = _use_color(stream) if color is None else color
    totals = {"error": 0, "warning": 0, "info": 0}
    cache: dict = {}
    for res in results:
        for dg in res.diagnostics:
            totals[dg.severity] += 1
            sev = dg.severity
            if color:
                sev = f"{_COLORS[sev]}{_BOLD}{sev}{_RESET}"
            loc = f"{os.path.relpath(dg.file)}:{dg.line}:{dg.col}"
            stream.write(f"{loc}: {sev}[{dg.rule}] {dg.message}\n")
            if show_source and dg.rule != "IFS000":
                src = _source_line(dg.file, dg.line, cache)
                if src is not None:
                    caret = " " * (max(dg.col, 1) - 1) + "^"
                    stream.write(f"    {src}\n    {caret}\n")
            if dg.fix:
                stream.write(f"    {_DIM if color else ''}fix: {dg.fix}{_RESET if color else ''}\n")
            for f, ln, msg in dg.related:
                stream.write(f"    note: {os.path.relpath(f)}:{ln}: {msg}\n")
    summary = (f"{totals['error']} error(s), {totals['warning']} warning(s), "
               f"{totals['info']} note(s)")
    stream.write(summary + "\n")


def _source_line(path, line, cache):
    if path not in cache:
        try:
            with open(path, encoding="utf-8", errors="replace") as fh:
                cache[path] = fh.read().splitlines()
        except OSError:
            cache[path] = []
    lines = cache[path]
    return lines[line - 1].expandtabs(4) if 0 < line <= len(lines) else None


def to_json(results) -> str:
    out = []
    for res in results:
        out.append({"buildfile": res.buildfile.path, "cpu": res.buildfile.cpu,
                    "host_checked": res.host_checked,
                    "entries": len(res.buildfile.entries),
                    "diagnostics": [d.to_dict() for d in res.diagnostics]})
    return json.dumps({"tool": "ifsdoctor", "version": __version__, "results": out},
                      indent=2)


_SARIF_LEVEL = {"error": "error", "warning": "warning", "info": "note"}


def to_sarif(results) -> str:
    used = sorted({d.rule for r in results for d in r.diagnostics})
    rule_index = {rid: i for i, rid in enumerate(used)}
    sarif_rules = []
    for rid in used:
        r = rules.get(rid)
        sarif_rules.append({
            "id": r.id, "name": r.name,
            "shortDescription": {"text": r.title},
            "fullDescription": {"text": r.help},
            "defaultConfiguration": {"level": _SARIF_LEVEL[r.severity]},
            "helpUri": "https://github.com/cacanhsaigon246-blip/ifsdoctor/blob/main/docs/RULES.md",
        })
    sarif_results = []
    for res in results:
        for d in res.diagnostics:
            item = {
                "ruleId": d.rule, "ruleIndex": rule_index[d.rule],
                "level": _SARIF_LEVEL[d.severity],
                "message": {"text": d.message + (f" (fix: {d.fix})" if d.fix else "")},
                "locations": [{"physicalLocation": {
                    "artifactLocation": {"uri": os.path.relpath(d.file).replace(os.sep, "/")},
                    "region": {"startLine": d.line, "startColumn": max(d.col, 1)}}}],
            }
            if d.related:
                item["relatedLocations"] = [{
                    "id": i, "message": {"text": m},
                    "physicalLocation": {
                        "artifactLocation": {"uri": os.path.relpath(f).replace(os.sep, "/")},
                        "region": {"startLine": ln}}} for i, (f, ln, m) in enumerate(d.related)]
            sarif_results.append(item)
    doc = {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": [{"tool": {"driver": {
            "name": "ifsdoctor", "version": __version__,
            "informationUri": "https://github.com/cacanhsaigon246-blip/ifsdoctor",
            "rules": sarif_rules}}, "results": sarif_results}],
    }
    return json.dumps(doc, indent=2)
