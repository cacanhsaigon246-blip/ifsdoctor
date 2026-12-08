"""Boot-order (resource managers) and security-policy checks."""
from conftest import GOOD_HEAD

SECURE = """[virtual=x86_64,multiboot] .bootstrap = {
    startup-x86
    PATH=/proc/boot procnto-smp-instr
}
[+script] .script = {
    secpolpush
    on -T slogger_t slogger2 &
    waitfor /dev/slog 5
    on -T serial_t devc-ser8250 -e &
    waitfor /dev/ser1 5
    reopen /dev/ser1
}
secpol.bin=policy/secpol.bin
[type=link] /usr/lib/ldqnx-64.so.2=/proc/boot/ldqnx-64.so.2
ldqnx-64.so.2
libc.so.6
libslog2.so.1
secpolpush
on
slogger2
devc-ser8250
"""


def _run_secure(run, target, text):
    import pathlib
    import tempfile

    from ifsdoctor.checks import Options, check_file
    d = tempfile.mkdtemp()
    p = pathlib.Path(d, "s.build")
    p.write_text(text)
    res = check_file(str(p), Options(qnx_target=target, search=[target], env={}))
    return res, [x.rule for x in res.diagnostics]


def test_secure_image_is_clean(run, target):
    _res, rules = _run_secure(run, target, SECURE)
    assert rules == []


def test_example_secure_gateway_is_clean(examples_dir, target):
    from ifsdoctor.checks import Options, check_file
    res = check_file(f"{examples_dir}/secure-gateway.build",
                     Options(qnx_target=target, search=[target], env={}))
    assert [d.rule for d in res.diagnostics] == []


def test_waitfor_before_provider(run, target):
    text = SECURE.replace("    on -T serial_t devc-ser8250 -e &\n    waitfor /dev/ser1 5\n",
                          "    waitfor /dev/ser1 5\n    on -T serial_t devc-ser8250 -e &\n")
    res, rules = _run_secure(run, target, text)
    assert rules == ["IFS024"]
    assert "devc-ser8250" in res.diagnostics[0].message
    assert res.diagnostics[0].related


def test_waitfor_without_provider_is_info(run):
    res, rules = run(GOOD_HEAD.replace("    slogger2 &", "    slogger2 &\n    waitfor /dev/hd0 5"))
    assert rules == ["IFS025"]
    assert res.diagnostics[0].severity == "info"


def test_unknown_paths_are_not_guessed(run):
    _res, rules = run(GOOD_HEAD.replace("    slogger2 &", "    slogger2 &\n    waitfor /dev/my-sensor 5"))
    assert rules == []


def test_absolute_provider_path_counts(run):
    text = GOOD_HEAD.replace("    slogger2 &", "    /proc/boot/slogger2 &\n    waitfor /dev/slog 5")
    _res, rules = run(text)
    assert rules == []


def test_secpol_file_missing(run, target):
    _res, rules = _run_secure(run, target, SECURE.replace("secpol.bin=policy/secpol.bin\n", ""))
    assert rules == ["IFS026"]


def test_secpol_nondefault_path(run, target):
    _res, rules = _run_secure(run, target, SECURE.replace("    secpolpush\n",
                                                          "    secpolpush /tmp/p.bin\n"))
    assert rules == ["IFS027"]


def test_type_before_policy(run, target):
    text = SECURE.replace("    secpolpush\n", "").replace("    reopen /dev/ser1\n",
                                                          "    reopen /dev/ser1\n    secpolpush\n")
    _res, rules = _run_secure(run, target, text)
    assert rules == ["IFS028", "IFS028"]


def test_untyped_daemon_after_policy(run, target):
    _res, rules = _run_secure(run, target, SECURE.replace("on -T slogger_t slogger2", "slogger2"))
    assert rules == ["IFS029"]


def test_on_option_forms(run, target):
    text = SECURE.replace("on -T slogger_t slogger2", "on -u 0:0 -Tslogger_t slogger2")
    _res, rules = _run_secure(run, target, text)
    assert rules == []


def test_fix_adds_transitive_libraries(tmp_path, target):
    """libssl.so.3 needs libcrypto.so.3: one 'fix --write' must add both."""
    from ifsdoctor import cli
    text = GOOD_HEAD + "sensor-gw\n"   # needs libssl.so.3 + libsocket.so.4
    p = tmp_path / "t.build"
    p.write_text(text)
    assert cli.main(["fix", str(p), "--qnx-target", target, "--write"]) == 0
    out = p.read_text()
    assert out.count("# Added by ifsdoctor fix") == 1
    for lib in ("libssl.so.3", "libsocket.so.4", "libcrypto.so.3"):
        assert lib in out
    assert cli.main(["check", str(p), "--qnx-target", target]) == 0


def test_codelab_solution_is_clean(target):
    import os

    from conftest import ROOT
    from ifsdoctor.checks import Options, check_file
    res = check_file(os.path.join(ROOT, "docs", "codelab", "gateway.build"),
                     Options(qnx_target=target, search=[target], env={}))
    assert [d.rule for d in res.diagnostics] == []
