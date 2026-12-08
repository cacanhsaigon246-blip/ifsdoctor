"""Semantic checks over a parsed buildfile."""
from __future__ import annotations

import os
import re
import shlex
from dataclasses import dataclass, field

from . import elf as elfmod
from .diagnostics import Diagnostic
from .parser import (
    SCRIPT_MODIFIERS,
    Buildfile,
    Entry,
    find_comment,
    leading_groups,
    parse,
    parse_attr_group,
)

SUPPORTED_CPUS = {"x86_64", "aarch64le"}
INTERNAL_COMMANDS = {"display_msg", "procmgr_symlink", "reopen", "waitfor"}
PROCESSOR_BASE = {"x86_64": "x86_64", "aarch64le": "aarch64"}
_ASSIGN_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
_PERMS_RE = re.compile(r"^(\*|[0-7]{3,4}|([ugoa]*[-+=][rwxst]*)(,[ugoa]*[-+=][rwxst]*)*)$")


@dataclass
class Options:
    qnx_target: str | None = None
    roots: list = field(default_factory=list)
    search: list = field(default_factory=list)
    env: dict | None = None
    host_checks: bool | None = None   # None = auto (on when a root is known)


@dataclass
class Resolved:
    entry: Entry
    host_path: str | None
    elf: elfmod.ElfInfo | None


@dataclass
class Result:
    buildfile: Buildfile
    diagnostics: list
    resolved: list
    host_checked: bool


def default_dirs(root: str, cpu: str) -> list:
    """mkifs default search order under a root (QNX_TARGET or an -r rootdir)."""
    base = PROCESSOR_BASE.get(cpu, cpu)
    j = os.path.join
    return [j(root, cpu, "sbin"), j(root, cpu, "usr", "sbin"), j(root, cpu, "boot", "sys"),
            j(root, base, "boot", "sys"), j(root, cpu, "bin"), j(root, cpu, "usr", "bin"),
            j(root, cpu, "lib"), j(root, cpu, "lib", "dll"), j(root, cpu, "usr", "lib")]


class HostResolver:
    def __init__(self, opts: Options, cpu: str):
        self.opts = opts
        self.cpu = cpu
        self.tail: list = []
        for r in opts.roots:
            self.tail += default_dirs(r, cpu)
        if opts.qnx_target:
            self.tail += default_dirs(opts.qnx_target, cpu)

    def resolve(self, entry: Entry) -> str | None:
        host = entry.host
        if not host:
            return None
        cd = entry.attrs.get("cd")
        if os.path.isabs(host):
            return host if os.path.exists(host) else None
        dirs = []
        if isinstance(cd, str):
            dirs.append(cd)
        if "/" in host:
            dirs += [entry.base_dir, os.getcwd()]
        s = entry.attrs.get("search")
        if isinstance(s, str):
            dirs += [d for d in s.split(":") if d]
        dirs += list(self.opts.search)
        dirs += self.tail
        if "/" not in host:
            dirs.append(entry.base_dir)
        for d in dirs:
            p = os.path.join(d, host)
            if os.path.exists(p):
                return p
        return None


def check_file(path: str, opts: Options | None = None, text: str | None = None) -> Result:
    opts = opts or Options()
    env = dict(os.environ if opts.env is None else opts.env)
    if opts.qnx_target:
        env.setdefault("QNX_TARGET", opts.qnx_target)
    elif env.get("QNX_TARGET"):
        opts.qnx_target = env["QNX_TARGET"]
    bf = parse(path, env=env, search=opts.search, text=text)
    if bf.cpu:
        env.setdefault("PROCESSOR", bf.cpu)
    return check(bf, opts)


def check(bf: Buildfile, opts: Options) -> Result:
    d = list(bf.diagnostics)
    _check_boot(bf, d)
    _check_values(bf, d)
    _check_duplicates(bf, d)
    _check_scripts(bf, d)

    host_on = opts.host_checks
    if host_on is None:
        host_on = bool(opts.qnx_target or opts.roots or opts.search)
    resolved = []
    if host_on:
        resolved = _check_host(bf, opts, d)
    else:
        d.append(Diagnostic("IFS000", "host checks skipped (no QNX_TARGET, --qnx-target "
                            "or --root given)", bf.path, 1, 1))
    d = [x for x in d if x.rule not in bf.suppress.get((x.file, x.line), set())]
    d.sort(key=lambda x: x.sort_key())
    return Result(bf, d, resolved, host_on)


def _check_boot(bf: Buildfile, d: list) -> None:
    a = bf.boot_attr
    if a is None:
        return
    if a.name == "physical":
        d.append(Diagnostic("IFS006", "physical= is not implemented in QNX 8.0; use "
                            "virtual=", bf.path, a.line, a.col,
                            fix="replace 'physical=' with 'virtual='"))
    cpu = bf.cpu
    if cpu and cpu not in SUPPORTED_CPUS:
        hint = {"aarch64": "aarch64le", "x86": "x86_64", "armle-v7": "aarch64le"}.get(cpu)
        d.append(Diagnostic("IFS007", f"CPU '{cpu}' is not a QNX 8.0 target"
                            + (f"; did you mean '{hint}'?" if hint else
                               " (use x86_64 or aarch64le)"), bf.path, a.line, a.col))
    if bf.entries and bf.boot_entry is not None and bf.boot_entry is not bf.entries[0]:
        first = bf.entries[0]
        d.append(Diagnostic("IFS004", f"bootfile '{bf.boot_entry.target}' must be the first "
                            f"file, but '{first.target}' comes first", bf.boot_entry.file,
                            bf.boot_entry.line, bf.boot_entry.col,
                            related=[(first.file, first.line, "first file here")]))
    be = bf.boot_entry
    if be is not None and be.kind == "inline":
        words = []
        for _ln, text in be.body:
            for tok in text.split():
                if not _ASSIGN_RE.match(tok):
                    words.append(tok.rsplit("/", 1)[-1])
        missing = []
        if not any(w.startswith("startup-") for w in words):
            missing.append("a startup-* program")
        if not any(w.startswith("procnto") for w in words):
            missing.append("procnto-smp-instr")
        if missing:
            d.append(Diagnostic("IFS019", "bootstrap file lacks " + " and ".join(missing),
                                be.file, be.line, be.col))
    if not any(e.kind == "inline" and e.attrs.get("script") is True for e in bf.entries):
        d.append(Diagnostic("IFS023", "bootable image has no [+script] startup script",
                            bf.path, a.line, a.col))


def _check_values(bf: Buildfile, d: list) -> None:
    seen = set()
    for e in bf.entries:
        for a in e.local:
            seen.add(id(a))
            _validate_attr(a, e.file, d)


def _validate_attr(a, file: str, d: list) -> None:
    v = a.value
    if not isinstance(v, str):
        return
    bad = None
    if a.name in ("uid", "gid") and not (v == "*" or v.isdigit()):
        bad = "must be a number or '*'"
    elif a.name in ("perms", "dperms") and not _PERMS_RE.match(v):
        bad = "must be octal (0755), symbolic (u+x,go-w) or '*'"
    elif a.name == "type" and v not in ("file", "dir", "link", "fifo"):
        bad = "must be file, dir, link or fifo"
    elif a.name == "autoso" and v not in ("add", "list", "none"):
        bad = "must be add, list or none"
    elif a.name == "pri":
        m = re.fullmatch(r"(\d+)([fro]?)", v)
        if not m or not 1 <= int(m.group(1)) <= 255:
            bad = "must be 1-255 with an optional f, r or o policy (e.g. pri=21r)"
    elif a.name == "cpu" and not (v == "*" or v.isdigit()):
        bad = "must be a CPU number or '*'"
    if bad:
        d.append(Diagnostic("IFS016", f"{a.name}={v}: {bad}", file, a.line, a.col))


def _check_duplicates(bf: Buildfile, d: list) -> None:
    seen: dict = {}
    for e in bf.entries:
        if e.attrs.get("type") == "dir":
            continue
        prev = seen.get(e.target)
        if prev is not None and not e.attrs.get("dupignore"):
            d.append(Diagnostic("IFS008", f"'/{e.target}' is already provided at "
                                f"{os.path.basename(prev.file)}:{prev.line}", e.file, e.line,
                                e.col, related=[(prev.file, prev.line, "first definition")]))
        else:
            seen[e.target] = e


def _check_scripts(bf: Buildfile, d: list) -> None:
    names = {e.basename for e in bf.entries}
    targets = {e.target for e in bf.entries}
    seq: list = []   # every startup-script command, in boot order
    for e in bf.entries:
        if e.kind != "inline" or e.attrs.get("script") is not True:
            continue
        sticky: dict = {}
        for ln, raw in e.body:
            cpos, _ = find_comment(raw)
            text = (raw if cpos < 0 else raw[:cpos]).replace("\\}", "}")
            if not text.strip():
                continue
            groups, rest, rest_col = leading_groups(text)
            mods = []
            for inner, gcol in groups:
                mods += parse_attr_group(inner, ln, gcol, e.file, SCRIPT_MODIFIERS, d)
            for m in mods:
                _validate_attr(m, e.file, d)
            if not rest.strip():
                for m in mods:
                    sticky[m.name] = m.value
                continue
            eff = dict(sticky)
            for m in mods:
                eff[m.name] = m.value
            try:
                words = shlex.split(rest, posix=True)
            except ValueError:
                words = rest.split()
            while words and _ASSIGN_RE.match(words[0]):
                words.pop(0)
            if not words:
                continue
            bg = False
            if words[-1] == "&":
                words.pop()
                bg = True
            elif words[-1].endswith("&"):
                words[-1] = words[-1][:-1]
                bg = True
            if not words:
                continue
            cmd, args = words[0], words[1:]
            col = rest_col + 1
            seq.append(ScriptCmd(cmd, args, e.file, ln, col, bg))
            if cmd in INTERNAL_COMMANDS:
                _check_internal(cmd, args, e.file, ln, col, d)
                continue
            if eff.get("external") is True:
                continue
            if cmd.startswith("/"):
                path = cmd.strip("/")
                if path.startswith("proc/boot/") and path not in targets:
                    d.append(Diagnostic("IFS009", f"'{cmd}' is not in the image", e.file,
                                        ln, col, fix=f"add '{cmd.rsplit('/', 1)[-1]}' "
                                        "to the buildfile"))
                continue
            if cmd not in names:
                d.append(Diagnostic("IFS009", f"command '{cmd}' is not in the image; add it "
                                    "to the buildfile or mark the line [+external]", e.file,
                                    ln, col, fix=f"add '{cmd}' to the buildfile"))
    _check_boot_order(seq, d)
    _check_security_policy(seq, targets, d)


@dataclass
class ScriptCmd:
    cmd: str
    args: list
    file: str
    line: int
    col: int
    background: bool


# Resource managers that register well-known paths, by path prefix. Used to check
# that a 'waitfor' or 'reopen' comes after the server that creates the path.
_PROVIDERS = [
    (("/dev/ser",), lambda c: c.startswith("devc-ser"), "devc-ser*"),
    (("/dev/con",), lambda c: c.startswith("devc-con"), "devc-con*"),
    (("/dev/ttyp", "/dev/ptyp"), lambda c: c == "devc-pty", "devc-pty"),
    (("/dev/slog",), lambda c: c == "slogger2", "slogger2"),
    (("/dev/pipe",), lambda c: c == "pipe", "pipe"),
    (("/dev/random", "/dev/urandom"), lambda c: c == "random", "random"),
    (("/dev/socket",), lambda c: c == "io-sock" or c.startswith("io-pkt"), "io-sock"),
    (("/dev/hd", "/dev/cd"), lambda c: c.startswith("devb-"), "devb-*"),
]
# 'on' options that take a value (on -T type, on -u user, ...)
_ON_VALUE_OPTS = {"-A", "-C", "-f", "-n", "-p", "-R", "-t", "-T", "-u", "-W"}
SECPOL_PATH = "/proc/boot/secpol.bin"


def _unwrap_on(c: ScriptCmd) -> tuple:
    """For 'on [opts] cmd ...' return (cmd, security type or None); else (c.cmd, None)."""
    if c.cmd != "on":
        return c.cmd.rsplit("/", 1)[-1], None
    typ, i, a = None, 0, c.args
    while i < len(a) and a[i].startswith("-"):
        opt = a[i]
        if opt in _ON_VALUE_OPTS and i + 1 < len(a):
            if opt == "-T":
                typ = a[i + 1]
            i += 2
            continue
        if opt.startswith("-T") and len(opt) > 2:
            typ = opt[2:]
        i += 1
    return (a[i].rsplit("/", 1)[-1] if i < len(a) else "on"), typ


def _provider_for(path: str):
    for prefixes, match, label in _PROVIDERS:
        if any(path == p or (path.startswith(p) and path[len(p):len(p) + 1] in
                             "0123456789/.") for p in prefixes):
            return match, label
    return None


def _check_boot_order(seq: list, d: list) -> None:
    started = [_unwrap_on(c)[0] for c in seq]
    for i, c in enumerate(seq):
        if c.cmd not in ("waitfor", "reopen") or not c.args:
            continue
        path = c.args[0]
        prov = _provider_for(path)
        if not prov:
            continue
        match, label = prov
        if any(match(name) for name in started[:i]):
            continue
        later = next((j for j in range(i + 1, len(seq)) if match(started[j])), None)
        if later is not None:
            p = seq[later]
            d.append(Diagnostic(
                "IFS024", f"'{c.cmd} {path}' runs before '{started[later]}' (line {p.line}), "
                "the resource manager that registers it; the script waits the full timeout "
                "and goes on without the device", c.file, c.line, c.col,
                fix=f"move this line after '{started[later]} &'",
                related=[(p.file, p.line, "resource manager started here")]))
        else:
            d.append(Diagnostic(
                "IFS025", f"nothing started before '{c.cmd} {path}' registers '{path}' "
                f"(expected {label}); if a custom driver provides it, disable IFS025 "
                "on this line", c.file, c.line, c.col))


def _check_security_policy(seq: list, targets: set, d: list) -> None:
    pushed = None
    for c in seq:
        name, typ = _unwrap_on(c)
        if name == "secpolpush" and pushed is None:
            pushed = c
            arg = next((a for a in c.args if not a.startswith("-")), None)
            if arg and arg != SECPOL_PATH:
                d.append(Diagnostic(
                    "IFS027", f"secpolpush loads '{arg}'; other components read the policy "
                    f"from {SECPOL_PATH}, so it must be placed there", c.file, c.line, c.col,
                    fix=f"put the compiled policy at {SECPOL_PATH} and run plain 'secpolpush'"))
            elif SECPOL_PATH.strip("/") not in targets:
                d.append(Diagnostic(
                    "IFS026", f"secpolpush loads {SECPOL_PATH}, which is not in the image",
                    c.file, c.line, c.col,
                    fix="add 'secpol.bin=<policy compiled with secpolcompile>' to the "
                    "buildfile"))
            continue
        if typ is not None and pushed is None:
            d.append(Diagnostic(
                "IFS028", f"'on -T {typ}' runs before any 'secpolpush'; security types "
                "are looked up in the pushed policy", c.file, c.line, c.col,
                fix="run 'secpolpush' earlier in the startup script"))
        elif pushed is not None and c.background and typ is None and \
                c.cmd not in INTERNAL_COMMANDS:
            d.append(Diagnostic(
                "IFS029", f"'{name}' keeps running after the policy is pushed but has no "
                "security type, so the policy does not fully control it",
                c.file, c.line, c.col, fix=f"start it with 'on -T <type> {name} ...'",
                related=[(pushed.file, pushed.line, "policy pushed here")]))


def _runtime_symlinks(bf: Buildfile) -> set:
    """Link paths created by procmgr_symlink in startup scripts whose source is in the image."""
    have = {e.target for e in bf.entries}
    links = set()
    for e in bf.entries:
        if e.kind != "inline" or e.attrs.get("script") is not True:
            continue
        for _ln, raw in e.body:
            cpos, _ = find_comment(raw)
            _g, rest, _c = leading_groups(raw if cpos < 0 else raw[:cpos])
            words = rest.split()
            if len(words) == 3 and words[0] == "procmgr_symlink":
                if words[1].strip("/") in have:
                    links.add(words[2].strip("/"))
    return links


def _check_internal(cmd: str, args: list, file: str, ln: int, col: int, d: list) -> None:
    bad = None
    if cmd == "waitfor" and not 1 <= len(args) <= 2:
        bad = "waitfor takes a path and an optional wait time"
    elif cmd == "waitfor" and len(args) == 2 and not re.fullmatch(r"\d+(\.\d+)?", args[1]):
        bad = f"waitfor wait time '{args[1]}' is not a number"
    elif cmd == "procmgr_symlink" and len(args) != 2:
        bad = "procmgr_symlink takes a source path and a link path"
    elif cmd == "reopen" and len(args) > 2:
        bad = "reopen takes at most a device path and a wait time"
    if bad:
        d.append(Diagnostic("IFS021", bad, file, ln, col))


def _check_host(bf: Buildfile, opts: Options, d: list) -> list:
    cpu = bf.cpu or (opts.env or os.environ).get("PROCESSOR") or "x86_64"
    cpu = {"aarch64": "aarch64le", "x86": "x86_64"}.get(cpu, cpu)
    res = HostResolver(opts, cpu)
    resolved = []
    for e in bf.entries:
        if e.kind not in ("file",):
            continue
        hp = res.resolve(e)
        if hp is None:
            optional = e.attrs.get("optional") is True
            d.append(Diagnostic("IFS011", f"host file '{e.host}' not found for "
                                f"'/{e.target}'", e.file, e.line, e.col,
                                severity="warning" if optional else None))
            resolved.append(Resolved(e, None, None))
            continue
        info = None
        if os.path.isfile(hp) and e.attrs.get("raw") is not True:
            info = elfmod.parse(hp)
        resolved.append(Resolved(e, hp, info))
        if info is None:
            continue
        want = elfmod.CPU_MACHINE.get(cpu)
        if want and info.machine != want:
            d.append(Diagnostic("IFS020", f"'{e.host}' is {info.machine_name}, image CPU "
                                f"is {cpu}", e.file, e.line, e.col))
        perms = e.attrs.get("perms")
        if info.is_executable and isinstance(perms, str) and re.fullmatch(r"[0-7]{3,4}",
                                                                           perms):
            if not int(perms, 8) & 0o111:
                d.append(Diagnostic("IFS022", f"'{e.target}' is an executable but "
                                    f"perms={perms} has no execute bit", e.file, e.line,
                                    e.col))

    provided = {e.basename for e in bf.entries}
    provided |= {r.elf.soname for r in resolved if r.elf and r.elf.soname}
    targets = {e.target for e in bf.entries} | _runtime_symlinks(bf)
    reported_interp = set()
    for r in resolved:
        if r.elf is None:
            continue
        e = r.entry
        if e.attrs.get("autoso") in ("add", "list"):
            continue
        for lib in r.elf.needed:
            if lib not in provided:
                d.append(Diagnostic("IFS012", f"'{e.basename}' needs '{lib}', which is not "
                                    "in the image", e.file, e.line, e.col,
                                    fix=f"add '{lib}' to the buildfile"))
        interp = r.elf.interp
        if interp and interp.strip("/") not in targets and interp not in reported_interp:
            reported_interp.add(interp)
            base = interp.rsplit("/", 1)[-1]
            d.append(Diagnostic("IFS013", f"'{e.basename}' needs runtime linker '{interp}', "
                                "which is not in the image", e.file, e.line, e.col,
                                fix=f"add '{interp}={base}' to the buildfile"))
    return resolved
