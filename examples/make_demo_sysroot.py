#!/usr/bin/env python3
"""Create a small synthetic QNX-like target tree for demos and tests.

Real projects point ifsdoctor at $QNX_TARGET from the QNX SDP 8.0. This script
only writes stub ELF files (headers + dynamic section, not runnable) with the
same names, sonames and dependencies, so the checks can be shown on any Linux
host without the SDP installed.

Usage: python3 examples/make_demo_sysroot.py [OUTDIR]   (default: demo-target)
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from ifsdoctor import elfgen

LD = "/usr/lib/ldqnx-64.so.2"


def make(root: str) -> str:
    for cpu in ("x86_64", "aarch64le"):
        base = os.path.join(root, cpu)
        lib = os.path.join(base, "lib")
        elfgen.write(os.path.join(lib, "libc.so.6"), cpu, soname="libc.so.6")
        elfgen.write(os.path.join(lib, "ldqnx-64.so.2"), cpu, soname="ldqnx-64.so.2")
        elfgen.write(os.path.join(lib, "libgcc_s.so.1"), cpu, soname="libgcc_s.so.1",
                     needed=["libc.so.6"])
        elfgen.write(os.path.join(lib, "libslog2.so.1"), cpu, soname="libslog2.so.1",
                     needed=["libc.so.6"])
        elfgen.write(os.path.join(lib, "libsocket.so.4"), cpu, soname="libsocket.so.4",
                     needed=["libc.so.6"])
        elfgen.write(os.path.join(base, "usr", "lib", "libcrypto.so.3"), cpu,
                     soname="libcrypto.so.3", needed=["libc.so.6"])
        elfgen.write(os.path.join(base, "usr", "lib", "libssl.so.3"), cpu,
                     soname="libssl.so.3", needed=["libcrypto.so.3", "libc.so.6"])
        bs = os.path.join(base, "boot", "sys")
        startup = "startup-x86" if cpu == "x86_64" else "startup-qemu-virt"
        elfgen.write(os.path.join(bs, startup), cpu, exe=True)
        elfgen.write(os.path.join(bs, "procnto-smp-instr"), cpu, exe=True)
        for name, needed in [
            ("devc-con", ["libc.so.6"]),
            ("devc-ser8250", ["libc.so.6"]),
            ("devc-pty", ["libc.so.6"]),
            ("slogger2", ["libslog2.so.1", "libc.so.6"]),
            ("pipe", ["libc.so.6"]),
            ("io-sock", ["libsocket.so.4", "libc.so.6"]),
            ("devb-eide", ["libc.so.6"]),
            ("random", ["libc.so.6"]),
            ("secpolpush", ["libc.so.6"]),
        ]:
            elfgen.write(os.path.join(base, "sbin", name), cpu, exe=True, needed=needed,
                         interp=LD)
        for name, needed in [
            ("ksh", ["libc.so.6"]),
            ("ls", ["libc.so.6"]),
            ("slog2info", ["libslog2.so.1", "libc.so.6"]),
            ("pidin", ["libc.so.6"]),
            ("ping", ["libsocket.so.4", "libc.so.6"]),
            ("uname", ["libc.so.6"]),
            ("on", ["libc.so.6"]),
        ]:
            elfgen.write(os.path.join(base, "bin", name), cpu, exe=True, needed=needed,
                         interp=LD)
        elfgen.write(os.path.join(base, "usr", "bin", "sensor-gw"), cpu, exe=True,
                     needed=["libssl.so.3", "libsocket.so.4", "libc.so.6"], interp=LD)
    # an aarch64 binary dropped into the x86_64 tree, a classic copy mistake
    elfgen.write(os.path.join(root, "x86_64", "usr", "bin", "telemetryd"), "aarch64le",
                 exe=True, needed=["libc.so.6"], interp=LD)
    # placeholder for a policy compiled with 'secpolcompile' (not a real policy)
    pol = os.path.join(root, "policy")
    os.makedirs(pol, exist_ok=True)
    with open(os.path.join(pol, "secpol.bin"), "wb") as f:
        f.write(b"placeholder: compile your policy with secpolcompile -o secpol.bin\n")
    return root


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else "demo-target"
    print(f"demo target tree written to {make(out)}")
