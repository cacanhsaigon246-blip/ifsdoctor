"""Parser for QNX mkifs buildfiles (QNX 8.0 grammar).

Produces a flat list of image entries with their effective attributes plus
syntax diagnostics. The grammar follows the mkifs documentation:

* ``#`` starts a comment when it begins a line or follows whitespace.
* A trailing backslash joins the next line.
* ``[attrs]`` on a line by itself changes the defaults for later files;
  ``[attrs] file`` applies to that file only.
* File specifications: ``path``, ``target=host`` and inline files
  ``target = { ... }`` (literal ``}`` escaped as ``\\}``).
* ``${NAME}`` is expanded from the environment.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field

from .diagnostics import Diagnostic

BUILDFILE_ATTRS = {
    "autolink", "autoso", "big_pages", "bigendian", "cd", "chain", "cksum", "compress",
    "dperms", "drop", "dupignore", "filter", "followlink", "gid", "ifs_csa", "image",
    "include", "keeplinked", "keepsection", "linker", "module", "mount", "mtime",
    "optional", "page_align", "pagesizes", "perms", "phys_align", "physical", "prefix",
    "ram", "raw", "script", "search", "sha256", "sha512", "type", "uid", "virtual",
}
# Script-file modifiers accepted inside a [+script] inline file.
SCRIPT_MODIFIERS = {"argv0", "cpu", "critical", "external", "pri", "session"}
BOOLEAN_ONLY = {"autolink", "big_pages", "bigendian", "dupignore", "followlink",
                "include", "keeplinked", "optional", "page_align", "raw", "script",
                "critical", "external", "session"}
BARE_OK = {"ifs_csa"}
# Attributes that describe the image, not individual files.
IMAGE_ATTRS = {"virtual", "physical", "image", "ram", "bigendian", "pagesizes", "big_pages",
               "phys_align", "ifs_csa", "mount", "chain", "module", "linker", "compress"}

_VAR_RE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")
_INLINE_RE = re.compile(r"^(?P<target>[^\s=]+)\s*=\s*\{(?P<rest>.*)$")
_MAP_RE = re.compile(r"^(?P<target>[^\s=]+)\s*=\s*(?P<host>\S.*)$")


@dataclass
class Attr:
    name: str
    value: object          # True/False for booleans, str for value attributes
    raw: str
    line: int
    col: int


@dataclass
class Entry:
    kind: str              # "file" | "inline" | "link" | "include"
    spec: str
    target: str            # path in the image, no leading slash
    host: str | None
    attrs: dict            # effective attributes (name -> value)
    local: list            # Attr objects written on this line
    file: str
    line: int
    col: int
    body: list = field(default_factory=list)   # [(line_no, text)] for inline files
    base_dir: str = "."

    @property
    def basename(self) -> str:
        return self.target.rsplit("/", 1)[-1]


@dataclass
class Buildfile:
    path: str
    entries: list = field(default_factory=list)
    diagnostics: list = field(default_factory=list)
    boot_attr: Attr | None = None
    boot_entry: Entry | None = None
    image_attrs: dict = field(default_factory=dict)
    suppress: dict = field(default_factory=dict)  # (file, line) -> set(rule ids)

    @property
    def cpu(self) -> str | None:
        if self.boot_attr and isinstance(self.boot_attr.value, str):
            return self.boot_attr.value.split(",", 1)[0].split()[0]
        return None


def find_comment(text: str) -> tuple[int, list[int]]:
    """Return (comment_start or -1, positions of '#' glued to a word)."""
    depth = 0
    quote = False
    glued = []
    for i, ch in enumerate(text):
        if ch == '"':
            quote = not quote
        elif quote:
            continue
        elif ch == "[":
            depth += 1
        elif ch == "]":
            depth = max(0, depth - 1)
        elif ch == "#" and depth == 0:
            if i == 0 or text[i - 1].isspace():
                return i, glued
            if not (i > 0 and text[i - 1] == "\\"):
                glued.append(i)
    return -1, glued


def split_quoted(text: str) -> list[tuple[str, int]]:
    """Split on whitespace, keeping double-quoted runs together. Returns (token, col)."""
    out, cur, start, quote = [], "", None, False
    for i, ch in enumerate(text):
        if ch == '"':
            quote = not quote
            if start is None:
                start = i
            cur += ch
        elif ch.isspace() and not quote:
            if cur:
                out.append((cur, start))
                cur, start = "", None
        else:
            if start is None:
                start = i
            cur += ch
    if cur:
        out.append((cur, start))
    return out


def leading_groups(text: str) -> tuple[list[tuple[str, int]], str, int]:
    """Peel leading [..] groups. Returns ([(inner, col)], rest, rest_col)."""
    groups = []
    pos = 0
    n = len(text)
    while True:
        while pos < n and text[pos].isspace():
            pos += 1
        if pos >= n or text[pos] != "[":
            break
        end, quote = pos + 1, False
        while end < n:
            if text[end] == '"':
                quote = not quote
            elif text[end] == "]" and not quote:
                break
            end += 1
        if end >= n:  # unterminated bracket: treat rest as group content
            groups.append((text[pos + 1:], pos + 1))
            pos = n
            break
        groups.append((text[pos + 1:end], pos + 1))
        pos = end + 1
    while pos < n and text[pos].isspace():
        pos += 1
    return groups, text[pos:], pos


def parse_attr_group(inner: str, line: int, col: int, file: str, allowed: set,
                     diags: list) -> list[Attr]:
    attrs = []
    if re.search(r"[\w\"]\s+=|=\s+\S", inner):
        diags.append(Diagnostic("IFS003", f"spaces around '=' in [{inner.strip()}]",
                                file, line, col))
        inner = re.sub(r"\s*=\s*", "=", inner)
    for tok, tcol in split_quoted(inner):
        c = col + tcol
        if tok[0] in "+-":
            name, value = tok[1:], tok[0] == "+"
        elif "=" in tok:
            name, value = tok.split("=", 1)
            value = value.strip('"')
        else:
            name, value = tok, True
            if name in allowed and name not in BARE_OK:
                diags.append(Diagnostic(
                    "IFS016", f"attribute '{name}' needs '+{name}', '-{name}' or "
                    f"'{name}=value'", file, line, c))
        if name not in allowed:
            hint = _suggest(name, allowed)
            diags.append(Diagnostic("IFS001", f"unknown attribute '{name}'"
                                    + (f" (did you mean '{hint}'?)" if hint else ""),
                                    file, line, c))
        elif isinstance(value, str) and name in BOOLEAN_ONLY:
            diags.append(Diagnostic("IFS016", f"'{name}' is a boolean attribute; "
                                    f"write +{name} or -{name}", file, line, c))
        attrs.append(Attr(name, value, tok, line, c))
    return attrs


def _suggest(name: str, choices: set) -> str | None:
    import difflib
    m = difflib.get_close_matches(name, sorted(choices), n=1, cutoff=0.7)
    return m[0] if m else None


def expand_vars(text: str, env: dict, file: str, line: int, diags: list,
                seen: set) -> str:
    def repl(m):
        name = m.group(1)
        if name in env:
            return env[name]
        if name not in seen:
            seen.add(name)
            diags.append(Diagnostic("IFS018", f"variable ${{{name}}} is not defined",
                                    file, line, m.start() + 1))
        return m.group(0)
    return _VAR_RE.sub(repl, text)


def _join_prefix(prefix: str, name: str) -> str:
    if name.startswith("/"):
        return name.strip("/")
    prefix = prefix.strip("/")
    return f"{prefix}/{name}".strip("/") if prefix else name.strip("/")


class _State:
    def __init__(self):
        self.globals: dict = {}


def parse(path: str, env: dict | None = None, search: list | None = None,
          text: str | None = None) -> Buildfile:
    env = dict(os.environ if env is None else env)
    bf = Buildfile(path=path)
    _parse_into(bf, path, text, env, search or [], _State(), depth=0, seen_vars=set())
    return bf


def _parse_into(bf: Buildfile, path: str, text: str | None, env: dict, search: list,
                state: _State, depth: int, seen_vars: set) -> None:
    if text is None:
        with open(path, encoding="utf-8", errors="replace") as fh:
            text = fh.read()
    base_dir = os.path.dirname(os.path.abspath(path))
    lines = text.splitlines()
    diags = bf.diagnostics
    for n, ln_text in enumerate(lines, 1):
        m = re.search(r"#\s*ifsdoctor:\s*disable=([\w,]+)", ln_text)
        if m:
            bf.suppress.setdefault((path, n), set()).update(m.group(1).split(","))
    i = 0
    while i < len(lines):
        line_no = i + 1
        raw = lines[i]
        i += 1
        # line continuation
        while raw.endswith("\\") and i < len(lines) and not re.search(r"=\s*\{", raw):
            raw = raw[:-1] + " " + lines[i].lstrip()
            i += 1
        cpos, glued = find_comment(raw)
        head = raw if cpos < 0 else raw[:cpos]
        if not head.strip():
            continue
        head = expand_vars(head, env, path, line_no, diags, seen_vars)
        groups, rest, rest_col = leading_groups(head)
        local: list[Attr] = []
        for inner, gcol in groups:
            local += parse_attr_group(inner, line_no, gcol, path, BUILDFILE_ATTRS, diags)
        if not rest.strip():
            for a in local:
                if a.name in ("virtual", "physical"):
                    _boot_attr(bf, a, path)
                state.globals[a.name] = a.value
            continue
        if len(groups) > 1:
            diags.append(Diagnostic("IFS002", "combine attributes into one bracket "
                                    "group, e.g. [" + " ".join(a.raw for a in local) + "]",
                                    path, line_no, groups[1][1]))
        for g in glued:
            if g >= rest_col:
                diags.append(Diagnostic("IFS010", "'#' is not preceded by a space, so it "
                                        "is read as part of the file name",
                                        path, line_no, g + 1))
        eff = dict(state.globals)
        for a in local:
            eff[a.name] = a.value
            if a.name in ("virtual", "physical"):
                _boot_attr(bf, a, path)
        for k in IMAGE_ATTRS:
            if k in eff:
                bf.image_attrs[k] = eff[k]
        prefix = eff.get("prefix", "proc/boot")
        if not isinstance(prefix, str):
            prefix = "proc/boot"
        col = rest_col + 1

        # include handling
        if eff.get("include") is True:
            tok = rest.split()[0]
            inc = _find_include(tok, base_dir, eff, search, env)
            if inc is None:
                diags.append(Diagnostic("IFS017", f"included buildfile '{tok}' not found",
                                        path, line_no, col))
            elif depth > 16:
                diags.append(Diagnostic("IFS017", "include nesting too deep", path,
                                        line_no, col))
            else:
                saved = dict(state.globals)
                state.globals.pop("include", None)
                _parse_into(bf, inc, None, env, search, state, depth + 1, seen_vars)
                if any(a.name == "include" for a in local):
                    state.globals = saved
            continue

        mi = _INLINE_RE.match(rest)
        if mi:
            target = mi.group("target")
            body: list = []
            content = mi.group("rest")
            start_line = line_no
            closed = False
            cur_line = line_no
            while True:
                close = _find_close(content)
                if close >= 0:
                    if content[:close].strip():
                        body.append((cur_line, content[:close]))
                    tail = content[close + 1:].strip()
                    if tail and not tail.startswith("#"):
                        diags.append(Diagnostic("IFS015", f"text after '}}' ignored: "
                                                f"'{tail}'", path, cur_line, close + 2))
                    closed = True
                    break
                if content.strip():
                    body.append((cur_line, content))
                if i >= len(lines):
                    break
                content = lines[i]
                i += 1
                cur_line = i
            if not closed:
                diags.append(Diagnostic("IFS014", f"inline file '{target}' opened here is "
                                        "never closed with '}'", path, start_line, col))
            entry = Entry("inline", rest.strip(), _join_prefix(prefix, target), None, eff,
                          local, path, start_line, col, body, base_dir)
            _add_entry(bf, entry)
            continue

        tokens = split_quoted(rest)
        spec = rest.strip()
        mm = _MAP_RE.match(spec)
        if mm:
            target, host = mm.group("target"), mm.group("host").strip()
            parts = split_quoted(host)
            if len(parts) > 1:
                diags.append(Diagnostic("IFS015", "only one file per line; ignoring '"
                                        + " ".join(p for p, _ in parts[1:]) + "'",
                                        path, line_no, col + len(spec) - len(host)
                                        + parts[1][1]))
            host = parts[0][0].strip('"') if parts else host
        else:
            if len(tokens) > 1:
                diags.append(Diagnostic("IFS015", "only one file per line; ignoring '"
                                        + " ".join(t for t, _ in tokens[1:]) + "'",
                                        path, line_no, rest_col + tokens[1][1] + 1))
            host = tokens[0][0].strip('"')
            target = host.rsplit("/", 1)[-1] if eff.get("type") != "dir" else host
        kind = "link" if eff.get("type") == "link" else "file"
        entry = Entry(kind, spec, _join_prefix(prefix, target), host, eff, local, path,
                      line_no, col, [], base_dir)
        _add_entry(bf, entry)


def _find_close(text: str) -> int:
    """Index of the first unescaped '}' outside a comment, or -1."""
    cpos, _ = find_comment(text)
    scan = text if cpos < 0 else text[:cpos]
    j = 0
    while j < len(scan):
        if scan[j] == "\\":
            j += 2
            continue
        if scan[j] == "}":
            return j
        j += 1
    return -1


def _boot_attr(bf: Buildfile, a: Attr, path: str) -> None:
    if bf.boot_attr is not None and bf.boot_attr is not a:
        bf.diagnostics.append(Diagnostic(
            "IFS005", f"{a.name}= already set at line {bf.boot_attr.line}", path,
            a.line, a.col))
        return
    bf.boot_attr = a


def _add_entry(bf: Buildfile, entry: Entry) -> None:
    if bf.boot_attr is not None and bf.boot_entry is None:
        bf.boot_entry = entry
    bf.entries.append(entry)
    # boot attributes only apply to the bootfile, never to later files
    for k in ("virtual", "physical"):
        entry_attr = entry.attrs.get(k)
        if entry_attr is not None and entry is not bf.boot_entry:
            entry.attrs = {kk: vv for kk, vv in entry.attrs.items() if kk != k}


def _find_include(name: str, base_dir: str, eff: dict, search: list, env: dict):
    if os.path.isabs(name):
        return name if os.path.isfile(name) else None
    dirs = [base_dir, os.getcwd()]
    s = eff.get("search")
    if isinstance(s, str):
        dirs += [d for d in s.split(":") if d]
    dirs += list(search)
    qt, proc = env.get("QNX_TARGET"), env.get("PROCESSOR")
    if qt and proc:
        dirs.append(os.path.join(qt, proc, "boot", "build"))
    for d in dirs:
        p = os.path.join(d, name)
        if os.path.isfile(p):
            return p
    return None
