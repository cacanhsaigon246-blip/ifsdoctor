# ifsdoctor

**A static checker and auto-fixer for QNX 8.0 `mkifs` buildfiles.**

A QNX boot image (IFS) is described by a buildfile. Small mistakes in it are
cheap to make and expensive to find: you build the image, flash it or boot
it in QEMU, wait for the console, and then a driver fails with
`No such file or directory` because a shared library or the runtime linker
was never added. `ifsdoctor` reads the buildfile on the host and reports those
problems in under a second, with the file, line, column and a suggested fix,
before you build anything.

It runs on Linux, macOS and Windows, needs only Python 3.10+ and has no
dependencies. It targets QNX SDP 8.0 (QNX Everywhere) buildfiles for
`x86_64` and `aarch64le`.

**New to QNX images? Start with the codelab:**
[Build a QNX 8.0 boot image that boots the first time](docs/CODELAB.md),
a 30-minute step-by-step tutorial that writes a buildfile for a sensor gateway
with a serial console, networking and a security policy, and checks each step.

```text
$ ifsdoctor check examples/sensor-gateway.build --qnx-target $QNX_TARGET
examples/sensor-gateway.build:19:1: error[IFS013] 'slogger2' needs runtime linker '/usr/lib/ldqnx-64.so.2', which is not in the image
    slogger2
    ^
    fix: add '/usr/lib/ldqnx-64.so.2=ldqnx-64.so.2' to the buildfile
examples/sensor-gateway.build:21:1: error[IFS012] 'sensor-gw' needs 'libssl.so.3', which is not in the image
    sensor-gw
    ^
    fix: add 'libssl.so.3' to the buildfile
examples/sensor-gateway.build:22:1: error[IFS020] 'telemetryd' is aarch64, image CPU is x86_64
    telemetryd
    ^
5 error(s), 0 warning(s), 0 note(s)
```

## What it checks

30 rules in four layers. The full list with explanations is in
[docs/RULES.md](docs/RULES.md); `ifsdoctor explain IFS012` prints one.

**Buildfile syntax** (no SDP needed)
- unknown attributes, with a "did you mean" suggestion (`[perm=0644]` → `perms`)
- `[uid=0] [gid=0] file` (split bracket groups) and `[uid = 0]` (spaces around `=`)
- `#` glued to a file name (`devc-con# console` includes a file named `devc-con#`)
- unclosed inline files, more than one file per line, undefined `${VARIABLES}`
- bad values: `type=`, `perms=`, `uid=`, `autoso=`, script `pri=` (1–255 + f/r/o), `cpu=`
- `[+include]` files that cannot be found (and included files are checked too)

**Image structure** (no SDP needed)
- the bootfile is not the first file, `virtual=` given twice, `physical=` (not implemented in 8.0)
- CPU names QNX 8.0 does not support (`aarch64` → `aarch64le`, `armle-v7`, `x86`)
- bootstrap without a `startup-*` program or `procnto`
- duplicate paths in the image (unless `[+dupignore]`)
- no `[+script]` startup script at all
- startup-script commands that are not in the image (respects `[+external]`)
- misuse of internal script commands (`waitfor`, `procmgr_symlink`, `reopen`)

**Host files and ELF dependencies** (with `$QNX_TARGET` or `--qnx-target`)
- host files that cannot be found, using the mkifs search order
  (`search=`, `-r` roots, then `${QNX_TARGET}/${PROCESSOR}/{sbin,usr/sbin,boot/sys,bin,usr/bin,lib,lib/dll,usr/lib}`)
- **shared libraries listed in `DT_NEEDED` that nothing in the image provides**
  (matches file names and `DT_SONAME`; skipped for binaries with `[autoso=add|list]`)
- **the runtime linker from `PT_INTERP` missing** from the image (a symlink made by
  `procmgr_symlink` in the startup script counts)
- binaries built for the wrong CPU (ELF machine type vs `virtual=`)
- executables whose `perms=` removes every execute bit

ELF files are read by a small built-in parser, so no binutils for the
target are required.

**QNX runtime behaviour** (no SDP needed)
- `waitfor` / `reopen` placed before the resource manager that registers the
  path (`waitfor /dev/ser1` before `devc-ser8250 &`), which costs the whole
  timeout at every boot and leaves the script without the device
- well-known paths (`/dev/ser*`, `/dev/socket`, `/dev/hd*`, ...) awaited with no
  resource manager started for them
- `secpolpush` without the compiled policy at `/proc/boot/secpol.bin`, or with
  a policy somewhere else
- `on -T type` used before the security policy is pushed
- long-running servers started without a security type once a policy is in
  force (they run as type 0, outside the policy)

## Install

```bash
pip install git+https://github.com/cacanhsaigon246-blip/ifsdoctor
```

or run it from a checkout with `python3 -m ifsdoctor`.

## Usage

```bash
source ~/qnx800/qnxsdp-env.sh            # sets QNX_TARGET
ifsdoctor check my-board.build           # human-readable report, exit 1 on errors
ifsdoctor check my-board.build -f sarif -o ifs.sarif   # for GitHub code scanning
ifsdoctor check my-board.build -f json   # for scripts
ifsdoctor fix my-board.build             # show a diff of safe automatic fixes
ifsdoctor fix my-board.build --write     # apply them
ifsdoctor ls my-board.build              # what ends up in the image, with sizes
ifsdoctor graph my-board.build           # Mermaid graph of binaries -> libraries
ifsdoctor graph my-board.build -f dot | dot -Tsvg > deps.svg
ifsdoctor rules                          # list every rule
```

Useful options: `-r DIR` (extra root, like `mkifs -r`), `-s DIR` (extra search
directory), `-D NAME=VALUE` (define a variable), `--disable IFS009,IFS023`,
`--min-severity warning`, `--strict` (fail on warnings), `--no-host`.

Silence one line with a comment: `foo & # ifsdoctor: disable=IFS009`.

### What `fix` changes

Only edits that cannot change the meaning of a correct file: merging split
attribute groups, removing spaces around `=`, putting a space before a glued
`#`, renaming an unsupported CPU to its QNX 8.0 name, replacing `physical=` with
`virtual=`, and appending the shared libraries and runtime linker that the
binaries in the image need. It prints a unified diff unless you pass `--write`.

## In CI

GitHub Actions, with findings shown as code-scanning alerts on the pull request:

```yaml
- uses: cacanhsaigon246-blip/ifsdoctor@main
  with:
    buildfiles: images/*.build
    qnx-target: ${{ github.workspace }}/qnx800/target/qnx   # optional
- uses: github/codeql-action/upload-sarif@v3
  if: always()
  with:
    sarif_file: ifsdoctor.sarif
```

As a pre-commit hook:

```yaml
- repo: https://github.com/cacanhsaigon246-blip/ifsdoctor
  rev: main
  hooks:
    - id: ifsdoctor
```

## Try it without the SDP

The repository includes a generator for a small synthetic target tree: stub
ELF files (headers and dynamic section only, not runnable) with the same
names, sonames and dependencies as the real QNX 8.0 files. It lets you see
every check work on any machine:

```bash
python3 examples/make_demo_sysroot.py demo-target
ifsdoctor check examples/qemu-x86_64.build    --qnx-target demo-target   # clean
ifsdoctor check examples/sensor-gateway.build --qnx-target demo-target   # library problems
ifsdoctor check examples/broken.build         --qnx-target demo-target   # syntax problems
ifsdoctor fix   examples/broken.build         --qnx-target demo-target   # the fixes
ifsdoctor check examples/secure-gateway.build --qnx-target demo-target -s demo-target  # policy + typed servers, clean
```

With the SDP installed, point `--qnx-target` (or `QNX_TARGET`) at the real
`target/qnx` directory instead and the same checks run on the real binaries.

## Tests

```bash
pip install pytest
python3 -m pytest -q
```

The suite (58 tests) builds the synthetic target tree in a temporary directory and covers
the parser, every rule, the three report formats, `fix`, `ls` and `graph`.

## How it works

1. **Parser** (`ifsdoctor/parser.py`) implements the buildfile grammar from the
   QNX 8.0 `mkifs` reference: comments, line continuation, global and per-file
   attributes, `target=host` mappings, inline files with `\}` escapes, `prefix=`,
   `[+include]` and `${VAR}` expansion. Every entry keeps its source position.
2. **Checks** (`ifsdoctor/checks.py`) run over the entry list: structure, values,
   duplicates, startup-script commands, the order of resource managers and
   `waitfor`, the security-policy setup (`secpolpush`, `on -T`), then (when a
   target tree is known) host resolution with the mkifs search order and ELF
   analysis.
3. **ELF reader** (`ifsdoctor/elf.py`) reads `PT_INTERP`, `DT_NEEDED` and
   `DT_SONAME` from 32/64-bit, little/big-endian files with `struct` only.
4. **Reports** (`ifsdoctor/report.py`) as compiler-style text, JSON or SARIF 2.1.0.

## Limitations

- It checks what the buildfile says, not the contents of a built image.
  Pair it with `dumpifs` if you need to inspect an existing `.ifs`.
- Recursive directory imports (`[type=dir]`) are checked for existence only.
- `mkefs` and `mksquashfsimg` share the grammar but accept other attributes;
  those are not modelled yet.

## License

MIT, see [LICENSE](LICENSE).

QNX and Neutrino are trademarks of BlackBerry Limited. This project is not
affiliated with or endorsed by BlackBerry or QNX.
