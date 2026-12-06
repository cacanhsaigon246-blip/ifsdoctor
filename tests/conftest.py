import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "examples"))

from ifsdoctor.checks import Options, check_file


@pytest.fixture(scope="session")
def target(tmp_path_factory):
    import make_demo_sysroot
    return make_demo_sysroot.make(str(tmp_path_factory.mktemp("qnx_target")))


@pytest.fixture
def run(tmp_path, target):
    """Write a buildfile and check it. Returns (result, rule ids)."""
    def _run(text, host=True, env=None, name="image.build"):
        p = tmp_path / name
        p.write_text(text)
        opts = Options(qnx_target=target if host else None, env=env or {},
                       host_checks=host)
        res = check_file(str(p), opts)
        return res, [d.rule for d in res.diagnostics]
    return _run


@pytest.fixture
def examples_dir():
    return os.path.join(ROOT, "examples")


GOOD_HEAD = """[virtual=x86_64,multiboot] .bootstrap = {
    startup-x86
    PATH=/proc/boot procnto-smp-instr
}
[+script] .script = {
    slogger2 &
}
[type=link] /usr/lib/ldqnx-64.so.2=/proc/boot/ldqnx-64.so.2
ldqnx-64.so.2
libc.so.6
libslog2.so.1
slogger2
"""
