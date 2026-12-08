"""Command-line interface: ifsdoctor check|fix|ls|graph|rules|explain."""
from __future__ import annotations

import argparse
import os
import sys

from . import __version__, report, rules, views
from . import fix as fixmod
from .checks import Options, check_file
from .rules import SEVERITY_ORDER


def _common(p: argparse.ArgumentParser) -> None:
    p.add_argument("buildfiles", nargs="+", metavar="BUILDFILE")
    p.add_argument("--qnx-target", metavar="DIR",
                   help="QNX target tree (default: $QNX_TARGET)")
    p.add_argument("-r", "--root", action="append", default=[], metavar="DIR",
                   help="extra root searched like mkifs -r (repeatable)")
    p.add_argument("-s", "--search", action="append", default=[], metavar="DIR",
                   help="extra host search directory (repeatable)")
    p.add_argument("-D", "--define", action="append", default=[], metavar="NAME=VALUE",
                   help="define a ${NAME} variable (repeatable)")
    p.add_argument("--no-host", action="store_true", help="skip host file checks")


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="ifsdoctor",
        description="Static checker for QNX 8.0 mkifs buildfiles: catch boot-image "
                    "mistakes on the host, before you flash or boot.")
    ap.add_argument("--version", action="version", version=f"ifsdoctor {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)

    c = sub.add_parser("check", help="report problems in buildfiles")
    _common(c)
    c.add_argument("-f", "--format", choices=["text", "json", "sarif"], default="text")
    c.add_argument("-o", "--output", metavar="FILE", help="write report to FILE")
    c.add_argument("--min-severity", choices=["info", "warning", "error"], default="info")
    c.add_argument("--disable", default="", metavar="IDS", help="comma-separated rule IDs")
    c.add_argument("--strict", action="store_true", help="exit 1 on warnings too")
    c.add_argument("--no-source", action="store_true", help="do not echo source lines")

    f = sub.add_parser("fix", help="apply safe automatic fixes (prints a diff)")
    _common(f)
    f.add_argument("-w", "--write", action="store_true", help="rewrite files in place")

    ls = sub.add_parser("ls", help="list the image contents")
    _common(ls)

    g = sub.add_parser("graph", help="shared-library dependency graph")
    _common(g)
    g.add_argument("-f", "--format", choices=["mermaid", "dot"], default="mermaid")

    r = sub.add_parser("rules", help="list all rules")
    r.add_argument("--markdown", action="store_true")
    e = sub.add_parser("explain", help="explain one rule")
    e.add_argument("rule")
    return ap


def _options(ns) -> Options:
    env = dict(os.environ)
    for d in ns.define:
        k, _, v = d.partition("=")
        env[k] = v
    host = False if ns.no_host else None
    return Options(qnx_target=ns.qnx_target or env.get("QNX_TARGET"), roots=ns.root,
                   search=ns.search, env=env, host_checks=host)


def main(argv=None) -> int:
    ns = build_parser().parse_args(argv)
    if ns.cmd == "rules":
        if ns.markdown:
            sys.stdout.write(rules.markdown_table())
        else:
            for r in rules.RULES.values():
                print(f"{r.id}  {r.severity:<7}  {r.name:<26} {r.title}")
        return 0
    if ns.cmd == "explain":
        rid = ns.rule.upper()
        r = rules.RULES.get(rid) or next((x for x in rules.RULES.values()
                                          if x.name == ns.rule), None)
        if not r:
            print(f"unknown rule {ns.rule}", file=sys.stderr)
            return 2
        print(f"{r.id} {r.name} ({r.severity})\n{r.title}\n\n{r.help}")
        return 0

    for path in ns.buildfiles:
        if not os.path.isfile(path):
            print(f"ifsdoctor: {path}: no such file", file=sys.stderr)
            return 2
    results = [check_file(p, _options(ns)) for p in ns.buildfiles]

    if ns.cmd == "check":
        disabled = {x.strip().upper() for x in ns.disable.split(",") if x.strip()}
        floor = SEVERITY_ORDER[ns.min_severity]
        for res in results:
            res.diagnostics = [d for d in res.diagnostics if d.rule not in disabled
                               and SEVERITY_ORDER[d.severity] >= floor]
        out = sys.stdout if not ns.output else open(ns.output, "w", encoding="utf-8")
        try:
            if ns.format == "json":
                out.write(report.to_json(results) + "\n")
            elif ns.format == "sarif":
                out.write(report.to_sarif(results) + "\n")
            else:
                report.text(results, out, show_source=not ns.no_source)
        finally:
            if ns.output:
                out.close()
        sev = [d.severity for r in results for d in r.diagnostics]
        if "error" in sev or (ns.strict and "warning" in sev):
            return 1
        return 0

    if ns.cmd == "fix":
        changed = 0
        for res in results:
            path = res.buildfile.path
            with open(path, encoding="utf-8") as fh:
                old = fh.read()
            own = [d for d in res.diagnostics if d.file == path]
            new = fixmod.apply(old, own)
            # Libraries added by the fix can need further libraries (libssl needs
            # libcrypto): check the fixed text again until nothing is missing.
            for _ in range(8):
                again = check_file(path, _options(ns), text=new)
                more = [d for d in again.diagnostics if d.file == path
                        and d.rule in ("IFS012", "IFS013")]
                nxt = fixmod.apply(new, more) if more else new
                if nxt == new:
                    break
                new = nxt
            if new == old:
                continue
            changed += 1
            if ns.write:
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(new)
                print(f"fixed {path}")
            else:
                sys.stdout.write(fixmod.diff(old, new, path))
        if not changed:
            print("nothing to fix")
        return 0

    if ns.cmd == "ls":
        for res in results:
            print(views.listing(res))
        return 0
    if ns.cmd == "graph":
        for res in results:
            print(views.graph(res, ns.format))
        return 0
    return 2


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
