"""Minimal, dependency-free ELF reader.

Reads just what a boot-image check needs: class, byte order, machine, type,
the PT_INTERP path, DT_NEEDED entries and DT_SONAME. Works for 32- and 64-bit,
little- and big-endian files.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass, field

EM_NAMES = {3: "x86", 40: "arm", 62: "x86_64", 183: "aarch64"}
# CPU names used by mkifs virtual= mapped to the ELF machine they require.
CPU_MACHINE = {"x86_64": 62, "aarch64le": 183, "aarch64": 183}

ET_EXEC, ET_DYN = 2, 3
PT_LOAD, PT_DYNAMIC, PT_INTERP = 1, 2, 3
DT_NULL, DT_NEEDED, DT_STRTAB, DT_STRSZ, DT_SONAME = 0, 1, 5, 10, 14


@dataclass
class ElfInfo:
    bits: int
    endian: str
    machine: int
    type: int
    interp: str | None = None
    needed: list[str] = field(default_factory=list)
    soname: str | None = None

    @property
    def machine_name(self) -> str:
        return EM_NAMES.get(self.machine, f"EM_{self.machine}")

    @property
    def is_executable(self) -> bool:
        return self.type == ET_EXEC or (self.type == ET_DYN and self.interp is not None)


def is_elf(path: str) -> bool:
    try:
        with open(path, "rb") as fh:
            return fh.read(4) == b"\x7fELF"
    except OSError:
        return False


def parse(path: str) -> ElfInfo | None:
    """Return ElfInfo for an ELF file, or None if it is not a readable ELF."""
    try:
        with open(path, "rb") as fh:
            data = fh.read()
    except OSError:
        return None
    return parse_bytes(data)


def parse_bytes(data: bytes) -> ElfInfo | None:
    if len(data) < 52 or data[:4] != b"\x7fELF":
        return None
    ei_class, ei_data = data[4], data[5]
    if ei_class not in (1, 2) or ei_data not in (1, 2):
        return None
    e = "<" if ei_data == 1 else ">"
    bits = 32 if ei_class == 1 else 64
    try:
        if bits == 64:
            e_type, e_machine = struct.unpack_from(e + "HH", data, 16)
            e_phoff = struct.unpack_from(e + "Q", data, 32)[0]
            e_phentsize, e_phnum = struct.unpack_from(e + "HH", data, 54)
        else:
            e_type, e_machine = struct.unpack_from(e + "HH", data, 16)
            e_phoff = struct.unpack_from(e + "I", data, 28)[0]
            e_phentsize, e_phnum = struct.unpack_from(e + "HH", data, 42)
    except struct.error:
        return None

    info = ElfInfo(bits=bits, endian="little" if e == "<" else "big",
                   machine=e_machine, type=e_type)

    loads: list[tuple[int, int, int]] = []  # (vaddr, offset, filesz)
    dynamic: tuple[int, int] | None = None
    for i in range(min(e_phnum, 256)):
        off = e_phoff + i * e_phentsize
        try:
            if bits == 64:
                p_type, _flags, p_offset, p_vaddr, _paddr, p_filesz = struct.unpack_from(
                    e + "IIQQQQ", data, off)
            else:
                p_type, p_offset, p_vaddr, _paddr, p_filesz = struct.unpack_from(
                    e + "IIIII", data, off)
        except struct.error:
            break
        if p_type == PT_LOAD:
            loads.append((p_vaddr, p_offset, p_filesz))
        elif p_type == PT_INTERP:
            raw = data[p_offset:p_offset + p_filesz]
            info.interp = raw.split(b"\0", 1)[0].decode("utf-8", "replace") or None
        elif p_type == PT_DYNAMIC:
            dynamic = (p_offset, p_filesz)

    if dynamic is None:
        return info

    def v2o(vaddr: int) -> int | None:
        for va, fo, sz in loads:
            if va <= vaddr < va + sz:
                return fo + (vaddr - va)
        return None

    entries: list[tuple[int, int]] = []
    ent_fmt = e + ("qQ" if bits == 64 else "iI")
    ent_size = struct.calcsize(ent_fmt)
    d_off, d_size = dynamic
    for pos in range(d_off, d_off + d_size, ent_size):
        try:
            tag, val = struct.unpack_from(ent_fmt, data, pos)
        except struct.error:
            break
        if tag == DT_NULL:
            break
        entries.append((tag, val))

    strtab = next((v for t, v in entries if t == DT_STRTAB), None)
    if strtab is None:
        return info
    str_off = v2o(strtab)
    if str_off is None:
        return info

    def cstr(index: int) -> str:
        start = str_off + index
        end = data.find(b"\0", start)
        if end < 0:
            end = len(data)
        return data[start:end].decode("utf-8", "replace")

    for tag, val in entries:
        if tag == DT_NEEDED:
            info.needed.append(cstr(val))
        elif tag == DT_SONAME:
            info.soname = cstr(val)
    return info
