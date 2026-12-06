"""Generate tiny synthetic ELF64 files for tests and demos.

The files contain only an ELF header, program headers and a dynamic section.
They are not runnable; they exist so the checker can be exercised without the
QNX SDP installed. Never ship them in a real image.
"""
from __future__ import annotations

import os
import struct

from .elf import CPU_MACHINE, ET_DYN, ET_EXEC


def build(machine: int = 62, etype: int = ET_DYN, needed: list[str] | None = None,
          soname: str | None = None, interp: str | None = None) -> bytes:
    needed = needed or []
    strtab = b"\0"
    offsets = {}
    for s in needed + ([soname] if soname else []):
        if s not in offsets:
            offsets[s] = len(strtab)
            strtab += s.encode() + b"\0"

    ehsize, phentsize = 64, 56
    phnum = 2 + (1 if interp else 0)
    ph_off = ehsize
    cursor = ph_off + phnum * phentsize
    interp_bytes = (interp.encode() + b"\0") if interp else b""
    interp_off = cursor
    cursor += len(interp_bytes)
    str_off = cursor
    cursor += len(strtab)
    cursor = (cursor + 7) & ~7
    dyn_entries = [(1, offsets[n]) for n in needed]
    if soname:
        dyn_entries.append((14, offsets[soname]))
    dyn_entries += [(5, str_off), (10, len(strtab)), (0, 0)]
    dyn_off = cursor
    dyn = b"".join(struct.pack("<qQ", t, v) for t, v in dyn_entries)
    total = dyn_off + len(dyn)

    ident = b"\x7fELF" + bytes([2, 1, 1, 0]) + b"\0" * 8
    header = ident + struct.pack("<HHIQQQIHHHHHH", etype, machine, 1, 0, ph_off, 0, 0,
                                 ehsize, phentsize, phnum, 64, 0, 0)
    phdrs = b""
    if interp:
        phdrs += struct.pack("<IIQQQQQQ", 3, 4, interp_off, interp_off, interp_off,
                             len(interp_bytes), len(interp_bytes), 1)
    phdrs += struct.pack("<IIQQQQQQ", 1, 5, 0, 0, 0, total, total, 0x1000)
    phdrs += struct.pack("<IIQQQQQQ", 2, 6, dyn_off, dyn_off, dyn_off, len(dyn), len(dyn), 8)

    blob = bytearray(total)
    blob[0:len(header)] = header
    blob[ph_off:ph_off + len(phdrs)] = phdrs
    blob[interp_off:interp_off + len(interp_bytes)] = interp_bytes
    blob[str_off:str_off + len(strtab)] = strtab
    blob[dyn_off:dyn_off + len(dyn)] = dyn
    return bytes(blob)


def write(path: str, cpu: str = "x86_64", exe: bool = False, needed=None, soname=None,
          interp=None) -> str:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    data = build(CPU_MACHINE[cpu], ET_EXEC if exe else ET_DYN, needed, soname, interp)
    with open(path, "wb") as fh:
        fh.write(data)
    if exe:
        os.chmod(path, 0o755)
    return path
