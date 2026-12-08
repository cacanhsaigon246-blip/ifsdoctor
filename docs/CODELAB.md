# Codelab: build a QNX 8.0 boot image that boots the first time

**Time:** about 30 minutes · **Level:** beginner to QNX images · **Target:** QNX SDP 8.0, x86_64 (QEMU)

A QNX system starts from an image filesystem (IFS) that `mkifs` builds from a
*buildfile*. The buildfile decides which programs and libraries are in the
image and what the startup script runs, in which order, under which security
policy. When the buildfile is wrong you usually find out late: the image
builds, QEMU boots, and then a driver prints `No such file or directory`, the
console never appears, or a server runs outside your security policy.

In this codelab you write a buildfile for a small sensor gateway, step by step,
and check every step on the host before you build anything. You will learn:

1. how the startup script, the runtime linker and shared libraries fit together;
2. why the order of resource managers and `waitfor` matters on QNX;
3. how a security policy is pushed at boot and how processes get a security type;
4. how to keep a buildfile correct in CI.

Every output below was produced by running the commands in this codelab.

---

## 0. What you need

- Python 3.10 or newer, on Linux, macOS or Windows.
- `ifsdoctor`:

  ```bash
  pip install git+https://github.com/cacanhsaigon246-blip/ifsdoctor
  ```

- **Optional:** the QNX SDP 8.0 (free for non-commercial use through QNX
  Everywhere) if you want to build and boot the image at the end (step 7).
  Every other step works without it.

Make a working directory and a target tree. With the SDP you would use
`$QNX_TARGET`; without it, generate a small synthetic tree whose stub ELF files
have the same names, sonames and dependencies as the real QNX 8.0 files:

```bash
git clone https://github.com/cacanhsaigon246-blip/ifsdoctor
cd ifsdoctor
python3 examples/make_demo_sysroot.py demo-target
```

With the SDP instead:

```bash
source ~/qnx800/qnxsdp-env.sh     # sets QNX_TARGET
```

and replace `--qnx-target demo-target` with `--qnx-target $QNX_TARGET` below.

---

## 1. A first buildfile

Create `gateway.build`:

```text
# gateway.build: a small QNX 8.0 image for QEMU x86_64
[virtual=x86_64,multiboot] .bootstrap = {
    startup-x86 -D8250
    PATH=/proc/boot:/bin LD_LIBRARY_PATH=/proc/boot:/usr/lib procnto-smp-instr -v
}

[+script] .script = {
    slogger2 &
    waitfor /dev/slog 5
    [+session] ksh &
}

libc.so.6
slogger2
ksh
```

What the three parts do:

- **`.bootstrap`** is the bootfile. `virtual=x86_64,multiboot` sets the CPU and
  the boot loader format. It must be the first file in the buildfile. It runs
  the startup program (`startup-x86`, here with the 8250 serial port as debug
  output) and then the microkernel `procnto-smp-instr`.
- **`.script`** marked `[+script]` is the startup script. `procnto` runs it
  after the kernel is up. `&` starts a program in the background.
- **The file list** names what goes into `/proc/boot` in the image. `mkifs`
  looks the files up on the host under `${QNX_TARGET}/x86_64/...`.

Check it:

```bash
ifsdoctor check gateway.build --qnx-target demo-target
```

```text
gateway.build:14:1: error[IFS012] 'slogger2' needs 'libslog2.so.1', which is not in the image
    slogger2
    ^
    fix: add 'libslog2.so.1' to the buildfile
gateway.build:14:1: error[IFS013] 'slogger2' needs runtime linker '/usr/lib/ldqnx-64.so.2', which is not in the image
    slogger2
    ^
    fix: add '/usr/lib/ldqnx-64.so.2=ldqnx-64.so.2' to the buildfile
2 error(s), 0 warning(s), 0 note(s)
```

`mkifs` would have built this image without complaint. On the target,
`slogger2` would fail to start, and so would every other dynamic program:

- **IFS012**: each ELF program lists the shared libraries it needs in its
  `DT_NEEDED` entries. `slogger2` needs `libslog2.so.1`, which is not in the
  list.
- **IFS013**: each dynamic program also names its runtime linker in
  `PT_INTERP`. On QNX 8.0 x86_64 that is `/usr/lib/ldqnx-64.so.2`. The image
  must contain a file or link at exactly that path.

ifsdoctor reads these ELF headers itself, so it needs no target binutils.

### Let ifsdoctor fix it

```bash
ifsdoctor fix gateway.build --qnx-target demo-target          # show the diff
ifsdoctor fix gateway.build --qnx-target demo-target --write  # apply it
```

```text
--- a/gateway.build
+++ b/gateway.build
@@ -13,3 +13,7 @@
 libc.so.6
 slogger2
 ksh
+
+# Added by ifsdoctor fix: files required by binaries in this image
+libslog2.so.1
+/usr/lib/ldqnx-64.so.2=ldqnx-64.so.2
```

The last line is a `target=host` mapping: the file `ldqnx-64.so.2` from the
target tree is stored in the image as `/usr/lib/ldqnx-64.so.2`. Check again:

```text
0 error(s), 0 warning(s), 0 note(s)
```

---

## 2. A serial console, and why order matters

You want a shell on the first serial port. Add the 8250 serial driver and
reopen the console on it. Change the script to this (on purpose in the wrong
order) and add `devc-ser8250` to the file list:

```text
[+script] .script = {
    slogger2 &
    waitfor /dev/slog 5
    waitfor /dev/ser1 5
    reopen /dev/ser1
    devc-ser8250 -e -b115200 &
    [+session] ksh &
}
```

```bash
ifsdoctor check gateway.build --qnx-target demo-target
```

```text
gateway.build:10:5: warning[IFS024] 'waitfor /dev/ser1' runs before 'devc-ser8250' (line 12), the resource manager that registers it; the script waits the full timeout and goes on without the device
        waitfor /dev/ser1 5
        ^
    fix: move this line after 'devc-ser8250 &'
    note: gateway.build:12: resource manager started here
gateway.build:11:5: warning[IFS024] 'reopen /dev/ser1' runs before 'devc-ser8250' (line 12), the resource manager that registers it; the script waits the full timeout and goes on without the device
        reopen /dev/ser1
        ^
    fix: move this line after 'devc-ser8250 &'
    note: gateway.build:12: resource manager started here
0 error(s), 2 warning(s), 0 note(s)
```

This is QNX-specific. On QNX, drivers and services are ordinary processes
called **resource managers**. A device path such as `/dev/ser1` does not
exist until the resource manager that owns it (`devc-ser8250`) has started and
attached the path to the process manager's path space. Clients then reach it
with message passing (`open()`, `read()` and `write()` become messages to the
driver).

`waitfor /dev/ser1 5` polls for that path for up to 5 seconds. Placed before
the driver it can only time out, and `reopen` then has no device: no console,
and 10 seconds lost on every boot.

Fix the order:

```text
    devc-ser8250 -e -b115200 &
    waitfor /dev/ser1 5
    reopen /dev/ser1
```

The rule knows the paths registered by the standard QNX resource managers
(`devc-ser*`, `devc-con*`, `devc-pty`, `slogger2`, `pipe`, `random`, `io-sock`,
`devb-*`). For a path that none of them registers, it says nothing; for a
well-known path with no driver started anywhere it prints an IFS025 note,
which you can silence on the line if your own driver provides the path.

---

## 3. Networking and the application

Now add the network stack and the gateway program that sends readings
upstream over TLS. Add these lines to the script, after the serial console:

```text
    io-sock &
    waitfor /dev/socket 10
    sensor-gw --upstream https://example.invalid/ingest &
```

and `io-sock` and `sensor-gw` to the file list. `io-sock` is the QNX 8.0
network stack; it registers `/dev/socket`, so the `waitfor` comes after it.

```text
gateway.build:23:1: error[IFS012] 'io-sock' needs 'libsocket.so.4', which is not in the image
    io-sock
    ^
    fix: add 'libsocket.so.4' to the buildfile
gateway.build:24:1: error[IFS012] 'sensor-gw' needs 'libssl.so.3', which is not in the image
    sensor-gw
    ^
    fix: add 'libssl.so.3' to the buildfile
gateway.build:24:1: error[IFS012] 'sensor-gw' needs 'libsocket.so.4', which is not in the image
    sensor-gw
    ^
    fix: add 'libsocket.so.4' to the buildfile
3 error(s), 0 warning(s), 0 note(s)
```

Libraries have dependencies too: `libssl.so.3` needs `libcrypto.so.3`. `fix`
follows the chain until nothing is missing:

```text
@@ -26,3 +26,6 @@
 # Added by ifsdoctor fix: files required by binaries in this image
 libslog2.so.1
 /usr/lib/ldqnx-64.so.2=ldqnx-64.so.2
+libsocket.so.4
+libssl.so.3
+libcrypto.so.3
```

### See what is in the image

```bash
ifsdoctor ls gateway.build --qnx-target demo-target
```

```text
PATH                        SIZE  SOURCE
/proc/boot/.bootstrap      105 B  (inline)
/proc/boot/.script         235 B  (inline, script)
/proc/boot/devc-ser8250    336 B  demo-target/x86_64/sbin/devc-ser8250  [x86_64 needs libc.so.6]
/proc/boot/io-sock         368 B  demo-target/x86_64/sbin/io-sock  [x86_64 needs libsocket.so.4,libc.so.6]
/proc/boot/ksh             336 B  demo-target/x86_64/bin/ksh  [x86_64 needs libc.so.6]
...
/usr/lib/ldqnx-64.so.2     256 B  demo-target/x86_64/lib/ldqnx-64.so.2  [x86_64]
```

(The sizes are those of the stub files; with `$QNX_TARGET` you see the real
ones.) `ifsdoctor graph gateway.build --qnx-target demo-target` prints a
Mermaid graph of programs and libraries; paste it into any Mermaid viewer, or
use `-f dot | dot -Tsvg > deps.svg`.

---

## 4. Lock it down with a security policy

QNX 8.0 can run the whole system under a **security policy**: every process
gets a *security type*, and the policy says which abilities each type has and
which channels (resource managers) it may connect to. The workflow from the
QNX security documentation is:

1. Boot a development image and run `secpolgenerate` on the target. It watches
   the running system and writes a policy to `/dev/secpolgenerate/policy`.
2. Copy that text policy to the host, review and edit it.
3. Compile it on the host: `secpolcompile -o secpol.bin policy`.
4. Put `secpol.bin` in the image as `/proc/boot/secpol.bin` and run
   `secpolpush` early in the startup script.
5. Start long-running processes with `on -T <type>` so that the policy
   controls them.

Steps 1 to 3 need a running target and the SDP. Here you do step 4 and 5 and
let ifsdoctor check them. Add `secpolpush` as the first line of the script and
add `secpolpush` and `on` to the file list:

```text
[+script] .script = {
    secpolpush
    slogger2 &
    ...
```

```text
gateway.build:8:5: error[IFS026] secpolpush loads /proc/boot/secpol.bin, which is not in the image
        secpolpush
        ^
    fix: add 'secpol.bin=<policy compiled with secpolcompile>' to the buildfile
gateway.build:9:5: info[IFS029] 'slogger2' keeps running after the policy is pushed but has no security type, so the policy does not fully control it
        slogger2 &
        ^
    fix: start it with 'on -T <type> slogger2 ...'
    note: gateway.build:8: policy pushed here
...
1 error(s), 0 warning(s), 5 note(s)
```

- **IFS026**: `secpolpush` reads the compiled policy from
  `/proc/boot/secpol.bin`, and other components keep reading it from there, so
  the file must be in the image at that path.
- **IFS029**: processes started from the startup script without an explicit
  type run with type 0 and only the default abilities; the policy does not
  fully control them. Anything that keeps running should get a type.

Add the policy (with the SDP: the `secpol.bin` you compiled; here: the
placeholder from the demo tree):

```bash
mkdir -p policy && cp demo-target/policy/secpol.bin policy/
```

```text
# compiled security policy; secpolpush reads it from /proc/boot/secpol.bin
secpol.bin=policy/secpol.bin
```

and give every server a type. The type names must match the ones in your
policy:

```text
[+script] .script = {
    secpolpush
    on -T slogger_t slogger2 &
    waitfor /dev/slog 5
    on -T serial_t devc-ser8250 -e -b115200 &
    waitfor /dev/ser1 5
    reopen /dev/ser1
    on -T net_t io-sock &
    waitfor /dev/socket 10
    on -T gateway_t sensor-gw --upstream https://example.invalid/ingest &
    [+session] ksh &   # ifsdoctor: disable=IFS029  (development console)
}
```

The development shell stays untyped on purpose; the comment silences the note
for that line only. If you swap the order and run an `on -T` line before
`secpolpush`, ifsdoctor reports IFS028, because the type is looked up in the
policy that is not pushed yet.

```text
0 error(s), 0 warning(s), 0 note(s)
```

The complete buildfile is in [codelab/gateway.build](codelab/gateway.build).

---

## 5. Read the rules when you need them

```bash
ifsdoctor rules                 # all rules
ifsdoctor explain IFS024        # one rule, with the reason
```

Rules come in four groups: buildfile syntax, image structure, host files and
ELF dependencies, and QNX runtime behaviour (resource manager order and
security policy). The list is in [RULES.md](RULES.md).

---

## 6. Keep it correct in CI

Run the same checks on every pull request. With SARIF output, findings appear
as code-scanning annotations on the line that introduced them:

```yaml
# .github/workflows/buildfiles.yml
name: buildfiles
on: [pull_request]
jobs:
  ifsdoctor:
    runs-on: ubuntu-latest
    permissions:
      security-events: write
    steps:
      - uses: actions/checkout@v4
      - uses: cacanhsaigon246-blip/ifsdoctor@main
        with:
          buildfiles: images/*.build
      - uses: github/codeql-action/upload-sarif@v3
        if: always()
        with:
          sarif_file: ifsdoctor.sarif
```

Without the SDP on the CI runner the syntax, structure and runtime checks
still run; the ELF checks need a target tree (`qnx-target:` input). Locally,
the same checks run as a pre-commit hook (see the README).

---

## 7. Build and boot it (with the SDP)

With QNX SDP 8.0 installed and `qnxsdp-env.sh` sourced:

```bash
mkifs -v gateway.build gateway.ifs
```

`mkifs -v` prints each file it puts in the image; compare it with
`ifsdoctor ls`. To get a ready-made QEMU virtual machine, the SDP's
`mkqnximage` builds and runs one:

```bash
mkdir -p ~/qnx-vm && cd ~/qnx-vm
mkqnximage --type=qemu --arch=x86_64
mkqnximage --run
```

It writes its own buildfiles into its output directory. Running ifsdoctor on
them before `mkqnximage --build` is a good way to check your changes to that
image.

---

## What you learned

- A QNX image fails at run time, not at build time, when a library or the
  runtime linker (`PT_INTERP`, `/usr/lib/ldqnx-64.so.2`) is missing.
- Device paths are registered by resource managers; `waitfor` and `reopen`
  must come after the server that registers the path.
- A security policy is compiled on the host, stored at `/proc/boot/secpol.bin`,
  pushed with `secpolpush`, and applied to processes started with `on -T`.
- All of this can be checked on the host in well under a second, in the editor
  or in CI, before you build or boot.

References (QNX 8.0 documentation): `mkifs`, "Building an OS image",
`secpolpush`, `secpolcompile`, "Using security policy types", `on`, and
`mkqnximage`, all at <https://www.qnx.com/developers/docs/8.0/>.
