"""Rule catalogue for ifsdoctor.

Each rule has a stable ID, a default severity, a short title and a help text
that explains why the problem matters on a QNX 8.0 target and how to fix it.
"""
from __future__ import annotations

from dataclasses import dataclass

ERROR = "error"
WARNING = "warning"
INFO = "info"

SEVERITY_ORDER = {INFO: 0, WARNING: 1, ERROR: 2}


@dataclass(frozen=True)
class Rule:
    id: str
    name: str
    severity: str
    title: str
    help: str


_RULES = [
    Rule("IFS000", "host-checks-skipped", INFO,
         "Host file checks were skipped",
         "No host search root was given, so host files, ELF dependencies and "
         "architectures were not verified. Set QNX_TARGET (source qnxsdp-env.sh) "
         "or pass --qnx-target / --root to enable them."),
    Rule("IFS001", "unknown-attribute", ERROR,
         "Unknown attribute or script modifier",
         "mkifs rejects attributes it does not know. Check the spelling against the "
         "mkifs attribute list (buildfile) or the script-file modifiers "
         "(argv0, cpu, critical, external, pri, session)."),
    Rule("IFS002", "split-attribute-groups", ERROR,
         "Several bracket groups in front of one file",
         "Combine attributes for one file inside a single pair of brackets: "
         "write [uid=5 gid=5] file, not [uid=5] [gid=5] file."),
    Rule("IFS003", "spaced-equals", ERROR,
         "Spaces around '=' inside an attribute",
         "Value attributes must not have spaces around the equals sign: "
         "[uid=0], not [uid = 0]."),
    Rule("IFS004", "bootfile-not-first", ERROR,
         "The bootfile is not the first file specification",
         "When building a bootable image, the file that carries the virtual= "
         "attribute (the bootstrap file) must be the first file in the buildfile."),
    Rule("IFS005", "multiple-boot-attributes", ERROR,
         "virtual= / physical= given more than once",
         "A buildfile describes one bootable image, so the boot attribute may "
         "appear only once."),
    Rule("IFS006", "physical-unsupported", ERROR,
         "physical= is not implemented",
         "QNX 8.0 mkifs does not implement the physical attribute. Use "
         "[virtual=cpu,bootfile] instead."),
    Rule("IFS007", "unsupported-cpu", ERROR,
         "CPU name not supported by QNX 8.0",
         "QNX 8.0 targets 64-bit processors only. Use x86_64 or aarch64le in the "
         "virtual= attribute."),
    Rule("IFS008", "duplicate-target", ERROR,
         "Two entries write the same path in the image",
         "The later entry silently replaces the earlier one (or mkifs stops). "
         "Remove one, or add [+dupignore] if the duplicate is intended."),
    Rule("IFS009", "script-command-missing", WARNING,
         "Startup script runs a command that is not in the image",
         "Commands in a [+script] file are looked up in the image at build time. "
         "Add the binary to the buildfile, or mark the line [+external] if it lives "
         "on a filesystem mounted later."),
    Rule("IFS010", "hash-without-space", WARNING,
         "'#' not preceded by a space is part of the name",
         "mkifs only treats '#' as a comment when a space separates it from the "
         "command. 'devc-con# console' tries to include a file named 'devc-con#'."),
    Rule("IFS011", "host-file-missing", ERROR,
         "Host file not found",
         "mkifs could not find this file in the search path (search=, -r roots, "
         "${QNX_TARGET}/${PROCESSOR}/...). Fix the path, extend [search=], or mark "
         "it [+optional] if it may be absent."),
    Rule("IFS012", "missing-shared-library", ERROR,
         "Shared library needed by a binary is not in the image",
         "The binary lists this library in DT_NEEDED but nothing in the image "
         "provides it, so it fails at load time on the target. Add the library, "
         "or use [autoso=add] on the binary."),
    Rule("IFS013", "missing-runtime-linker", ERROR,
         "Runtime linker (PT_INTERP) is not in the image",
         "Dynamic executables ask the kernel for their interpreter, e.g. "
         "/usr/lib/ldqnx-64.so.2. Without it every dynamic binary fails with "
         "'No such file or directory'. Add /usr/lib/ldqnx-64.so.2=ldqnx-64.so.2."),
    Rule("IFS014", "unterminated-inline", ERROR,
         "Inline file is not closed",
         "An inline file opened with '= {' needs a matching unescaped '}'. "
         "Escape literal braces inside it as '\\}'."),
    Rule("IFS015", "trailing-text", WARNING,
         "Unexpected text after the file specification",
         "Each line takes one file specification. Extra words are ignored or "
         "misread; put each file on its own line."),
    Rule("IFS016", "bad-attribute-value", ERROR,
         "Attribute value is not valid",
         "The value does not match what mkifs accepts for this attribute "
         "(e.g. type= must be file, dir, link or fifo; pri= is 1-255 with an "
         "optional f, r or o policy)."),
    Rule("IFS017", "include-not-found", ERROR,
         "Included buildfile not found",
         "A [+include] buildfile could not be found relative to the buildfile, the "
         "search paths, or the boot/build directories."),
    Rule("IFS018", "undefined-variable", WARNING,
         "Variable is not defined",
         "${NAME} is expanded from the environment. Define it (or pass -D NAME=value) "
         "or the literal text ends up in a path."),
    Rule("IFS019", "bootstrap-incomplete", ERROR,
         "Bootstrap file lacks startup or procnto",
         "The bootfile must name a startup program (startup-*) and a kernel "
         "(procnto-smp-instr or another procnto variant)."),
    Rule("IFS020", "arch-mismatch", ERROR,
         "Binary built for a different CPU",
         "The ELF machine type of the host file does not match the image CPU set by "
         "virtual=. It will not run on the target; pick the binary for the right "
         "${PROCESSOR}."),
    Rule("IFS021", "script-internal-usage", ERROR,
         "Internal script command used incorrectly",
         "waitfor needs a path, procmgr_symlink needs a source and a link path, "
         "reopen takes at most a device and a wait time."),
    Rule("IFS022", "not-executable", WARNING,
         "Executable without execute permission",
         "perms= removes the execute bits from an ELF executable, so it cannot be "
         "started on the target."),
    Rule("IFS023", "no-startup-script", WARNING,
         "Bootable image has no startup script",
         "Without a [+script] file nothing is started after procnto, so the "
         "target boots to an idle kernel."),
    Rule("IFS024", "waitfor-before-provider", WARNING,
         "waitfor/reopen runs before the resource manager that registers the path",
         "On QNX a device path such as /dev/ser1 or /dev/socket exists only after the "
         "resource manager that owns it (devc-ser8250, io-sock, ...) has attached it to "
         "the path manager. A 'waitfor' or 'reopen' placed before that server is started "
         "blocks for its whole timeout and then the script goes on without the device. "
         "Start the resource manager first, then wait for its path."),
    Rule("IFS025", "waitfor-no-provider", INFO,
         "Nothing in the startup script registers the awaited path",
         "The script waits for a well-known path (for example /dev/ser1), but no "
         "resource manager that registers it is started before. If a custom driver "
         "provides the path, silence the line with '# ifsdoctor: disable=IFS025'."),
    Rule("IFS026", "secpol-file-missing", ERROR,
         "secpolpush runs but /proc/boot/secpol.bin is not in the image",
         "secpolpush pushes the compiled security policy to procnto from "
         "/proc/boot/secpol.bin. Compile the policy on the host with secpolcompile "
         "and add it to the image (secpol.bin=path/to/secpol.bin)."),
    Rule("IFS027", "secpol-nondefault-path", WARNING,
         "secpolpush is given a policy outside /proc/boot/secpol.bin",
         "The QNX 8.0 secpolpush reference says the policy file must be at "
         "/proc/boot/secpol.bin, because other components keep reading it after it "
         "has been pushed."),
    Rule("IFS028", "type-before-policy", WARNING,
         "'on -T type' is used before the security policy is pushed",
         "'on -T' looks the type up in the security policy. Run 'secpolpush' earlier "
         "in the startup script than any command started with a security type."),
    Rule("IFS029", "untyped-under-policy", INFO,
         "Long-running process started without a security type after secpolpush",
         "Processes started from the startup script without an explicit type run "
         "with type 0 and only the default abilities; the policy does not fully "
         "control them. Start servers that keep running with 'on -T <type>'."),
]

RULES = {r.id: r for r in _RULES}


def get(rule_id: str) -> Rule:
    return RULES[rule_id]


def markdown_table() -> str:
    lines = ["| ID | Name | Severity | What it catches |", "|---|---|---|---|"]
    for r in _RULES:
        lines.append(f"| {r.id} | `{r.name}` | {r.severity} | {r.title} |")
    out = "\n".join(lines) + "\n\n"
    for r in _RULES:
        out += f"### {r.id} `{r.name}`\n\n{r.help}\n\n"
    return out
