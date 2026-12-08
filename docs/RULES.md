# ifsdoctor rules

Every finding has a stable ID. Disable one with `--disable IFS0xx` or with a
`# ifsdoctor: disable=IFS0xx` comment on the line.

| ID | Name | Severity | What it catches |
|---|---|---|---|
| IFS000 | `host-checks-skipped` | info | Host file checks were skipped |
| IFS001 | `unknown-attribute` | error | Unknown attribute or script modifier |
| IFS002 | `split-attribute-groups` | error | Several bracket groups in front of one file |
| IFS003 | `spaced-equals` | error | Spaces around '=' inside an attribute |
| IFS004 | `bootfile-not-first` | error | The bootfile is not the first file specification |
| IFS005 | `multiple-boot-attributes` | error | virtual= / physical= given more than once |
| IFS006 | `physical-unsupported` | error | physical= is not implemented |
| IFS007 | `unsupported-cpu` | error | CPU name not supported by QNX 8.0 |
| IFS008 | `duplicate-target` | error | Two entries write the same path in the image |
| IFS009 | `script-command-missing` | warning | Startup script runs a command that is not in the image |
| IFS010 | `hash-without-space` | warning | '#' not preceded by a space is part of the name |
| IFS011 | `host-file-missing` | error | Host file not found |
| IFS012 | `missing-shared-library` | error | Shared library needed by a binary is not in the image |
| IFS013 | `missing-runtime-linker` | error | Runtime linker (PT_INTERP) is not in the image |
| IFS014 | `unterminated-inline` | error | Inline file is not closed |
| IFS015 | `trailing-text` | warning | Unexpected text after the file specification |
| IFS016 | `bad-attribute-value` | error | Attribute value is not valid |
| IFS017 | `include-not-found` | error | Included buildfile not found |
| IFS018 | `undefined-variable` | warning | Variable is not defined |
| IFS019 | `bootstrap-incomplete` | error | Bootstrap file lacks startup or procnto |
| IFS020 | `arch-mismatch` | error | Binary built for a different CPU |
| IFS021 | `script-internal-usage` | error | Internal script command used incorrectly |
| IFS022 | `not-executable` | warning | Executable without execute permission |
| IFS023 | `no-startup-script` | warning | Bootable image has no startup script |
| IFS024 | `waitfor-before-provider` | warning | waitfor/reopen runs before the resource manager that registers the path |
| IFS025 | `waitfor-no-provider` | info | Nothing in the startup script registers the awaited path |
| IFS026 | `secpol-file-missing` | error | secpolpush runs but /proc/boot/secpol.bin is not in the image |
| IFS027 | `secpol-nondefault-path` | warning | secpolpush is given a policy outside /proc/boot/secpol.bin |
| IFS028 | `type-before-policy` | warning | 'on -T type' is used before the security policy is pushed |
| IFS029 | `untyped-under-policy` | info | Long-running process started without a security type after secpolpush |

### IFS000 `host-checks-skipped`

No host search root was given, so host files, ELF dependencies and architectures were not verified. Set QNX_TARGET (source qnxsdp-env.sh) or pass --qnx-target / --root to enable them.

### IFS001 `unknown-attribute`

mkifs rejects attributes it does not know. Check the spelling against the mkifs attribute list (buildfile) or the script-file modifiers (argv0, cpu, critical, external, pri, session).

### IFS002 `split-attribute-groups`

Combine attributes for one file inside a single pair of brackets: write [uid=5 gid=5] file, not [uid=5] [gid=5] file.

### IFS003 `spaced-equals`

Value attributes must not have spaces around the equals sign: [uid=0], not [uid = 0].

### IFS004 `bootfile-not-first`

When building a bootable image, the file that carries the virtual= attribute (the bootstrap file) must be the first file in the buildfile.

### IFS005 `multiple-boot-attributes`

A buildfile describes one bootable image, so the boot attribute may appear only once.

### IFS006 `physical-unsupported`

QNX 8.0 mkifs does not implement the physical attribute. Use [virtual=cpu,bootfile] instead.

### IFS007 `unsupported-cpu`

QNX 8.0 targets 64-bit processors only. Use x86_64 or aarch64le in the virtual= attribute.

### IFS008 `duplicate-target`

The later entry silently replaces the earlier one (or mkifs stops). Remove one, or add [+dupignore] if the duplicate is intended.

### IFS009 `script-command-missing`

Commands in a [+script] file are looked up in the image at build time. Add the binary to the buildfile, or mark the line [+external] if it lives on a filesystem mounted later.

### IFS010 `hash-without-space`

mkifs only treats '#' as a comment when a space separates it from the command. 'devc-con# console' tries to include a file named 'devc-con#'.

### IFS011 `host-file-missing`

mkifs could not find this file in the search path (search=, -r roots, ${QNX_TARGET}/${PROCESSOR}/...). Fix the path, extend [search=], or mark it [+optional] if it may be absent.

### IFS012 `missing-shared-library`

The binary lists this library in DT_NEEDED but nothing in the image provides it, so it fails at load time on the target. Add the library, or use [autoso=add] on the binary.

### IFS013 `missing-runtime-linker`

Dynamic executables ask the kernel for their interpreter, e.g. /usr/lib/ldqnx-64.so.2. Without it every dynamic binary fails with 'No such file or directory'. Add /usr/lib/ldqnx-64.so.2=ldqnx-64.so.2.

### IFS014 `unterminated-inline`

An inline file opened with '= {' needs a matching unescaped '}'. Escape literal braces inside it as '\}'.

### IFS015 `trailing-text`

Each line takes one file specification. Extra words are ignored or misread; put each file on its own line.

### IFS016 `bad-attribute-value`

The value does not match what mkifs accepts for this attribute (e.g. type= must be file, dir, link or fifo; pri= is 1-255 with an optional f, r or o policy).

### IFS017 `include-not-found`

A [+include] buildfile could not be found relative to the buildfile, the search paths, or the boot/build directories.

### IFS018 `undefined-variable`

${NAME} is expanded from the environment. Define it (or pass -D NAME=value) or the literal text ends up in a path.

### IFS019 `bootstrap-incomplete`

The bootfile must name a startup program (startup-*) and a kernel (procnto-smp-instr or another procnto variant).

### IFS020 `arch-mismatch`

The ELF machine type of the host file does not match the image CPU set by virtual=. It will not run on the target; pick the binary for the right ${PROCESSOR}.

### IFS021 `script-internal-usage`

waitfor needs a path, procmgr_symlink needs a source and a link path, reopen takes at most a device and a wait time.

### IFS022 `not-executable`

perms= removes the execute bits from an ELF executable, so it cannot be started on the target.

### IFS023 `no-startup-script`

Without a [+script] file nothing is started after procnto, so the target boots to an idle kernel.

### IFS024 `waitfor-before-provider`

On QNX a device path such as /dev/ser1 or /dev/socket exists only after the resource manager that owns it (devc-ser8250, io-sock, ...) has attached it to the path manager. A 'waitfor' or 'reopen' placed before that server is started blocks for its whole timeout and then the script goes on without the device. Start the resource manager first, then wait for its path.

### IFS025 `waitfor-no-provider`

The script waits for a well-known path (for example /dev/ser1), but no resource manager that registers it is started before. If a custom driver provides the path, silence the line with '# ifsdoctor: disable=IFS025'.

### IFS026 `secpol-file-missing`

secpolpush pushes the compiled security policy to procnto from /proc/boot/secpol.bin. Compile the policy on the host with secpolcompile and add it to the image (secpol.bin=path/to/secpol.bin).

### IFS027 `secpol-nondefault-path`

The QNX 8.0 secpolpush reference says the policy file must be at /proc/boot/secpol.bin, because other components keep reading it after it has been pushed.

### IFS028 `type-before-policy`

'on -T' looks the type up in the security policy. Run 'secpolpush' earlier in the startup script than any command started with a security type.

### IFS029 `untyped-under-policy`

Processes started from the startup script without an explicit type run with type 0 and only the default abilities; the policy does not fully control them. Start servers that keep running with 'on -T <type>'.

