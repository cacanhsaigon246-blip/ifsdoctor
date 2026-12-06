"""Image views: content listing and shared-library dependency graph."""
from __future__ import annotations

import os


def listing(res) -> str:
    """Tree-like listing of what lands in the image, with host sources and sizes."""
    by_entry = {id(r.entry): r for r in res.resolved}
    rows, total = [], 0
    for e in sorted(res.buildfile.entries, key=lambda x: x.target):
        r = by_entry.get(id(e))
        if e.kind == "inline":
            size = sum(len(t) + 1 for _, t in e.body)
            src = "(inline" + (", script)" if e.attrs.get("script") is True else ")")
        elif e.kind == "link":
            size, src = 0, f"-> {e.host}"
        else:
            hp = r.host_path if r else None
            size = os.path.getsize(hp) if hp and os.path.isfile(hp) else None
            src = _short(hp) if hp else (e.host or "")
        if size:
            total += size
        flags = []
        if r and r.elf:
            flags.append(r.elf.machine_name)
            if r.elf.needed:
                flags.append("needs " + ",".join(r.elf.needed))
        size_txt = "?" if size is None else _human(size)
        rows.append((f"/{e.target}", size_txt, src, " ".join(flags)))
    w0 = max((len(r[0]) for r in rows), default=4)
    w1 = max((len(r[1]) for r in rows), default=4)
    out = [f"{'PATH'.ljust(w0)}  {'SIZE'.rjust(w1)}  SOURCE"]
    for p, s, src, fl in rows:
        out.append(f"{p.ljust(w0)}  {s.rjust(w1)}  {src}" + (f"  [{fl}]" if fl else ""))
    out.append(f"{len(rows)} entries, {_human(total)} known content")
    return "\n".join(out)


def _short(path: str) -> str:
    rel = os.path.relpath(path)
    return path if rel.startswith("..") else rel


def _human(n: int) -> str:
    for unit in ("B", "KiB", "MiB"):
        if n < 1024 or unit == "MiB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return str(n)


def graph(res, fmt: str = "mermaid") -> str:
    """Dependency graph of image binaries -> shared libraries (missing ones flagged)."""
    provided = {}
    for r in res.resolved:
        provided[r.entry.basename] = r.entry.basename
        if r.elf and r.elf.soname:
            provided[r.elf.soname] = r.entry.basename
    edges, missing = [], set()
    for r in res.resolved:
        if not r.elf:
            continue
        for lib in r.elf.needed:
            dst = provided.get(lib)
            if dst is None:
                missing.add(lib)
                dst = lib
            edges.append((r.entry.basename, dst))
        if r.elf.interp:
            interp = r.elf.interp.strip("/")
            ok = any(e.target == interp for e in res.buildfile.entries)
            name = interp.rsplit("/", 1)[-1] if ok else "/" + interp
            if not ok:
                missing.add(name)
            edges.append((r.entry.basename, name))
    nodes = sorted({a for a, _ in edges} | {b for _, b in edges})
    ids = {n: f"n{i}" for i, n in enumerate(nodes)}
    if fmt == "dot":
        out = ["digraph ifs {", "  rankdir=LR;", "  node [shape=box];"]
        for n in nodes:
            style = ' color=red fontcolor=red style=dashed' if n in missing else ""
            out.append(f'  {ids[n]} [label="{n}"{style}];')
        for a, b in sorted(set(edges)):
            out.append(f"  {ids[a]} -> {ids[b]};")
        out.append("}")
        return "\n".join(out)
    out = ["graph LR"]
    for n in nodes:
        out.append(f'  {ids[n]}["{n}"]')
    for a, b in sorted(set(edges)):
        out.append(f"  {ids[a]} --> {ids[b]}")
    if missing:
        out.append("  classDef missing stroke:#d00,stroke-dasharray:4,color:#d00")
        out.append("  class " + ",".join(ids[m] for m in sorted(missing)) + " missing")
    return "\n".join(out)
