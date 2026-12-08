from conftest import GOOD_HEAD


def test_clean_image_has_no_findings(run):
    res, rules = run(GOOD_HEAD)
    assert rules == []
    assert res.host_checked


def test_example_qemu_buildfile_is_clean(examples_dir, target):
    from ifsdoctor.checks import Options, check_file
    res = check_file(f"{examples_dir}/qemu-x86_64.build", Options(qnx_target=target, env={}))
    assert [d.rule for d in res.diagnostics] == []


def test_host_checks_skipped_without_root(run):
    _res, rules = run(GOOD_HEAD, host=False)
    assert rules == ["IFS000"]


def test_missing_shared_library(run):
    _res, rules = run(GOOD_HEAD.replace("libslog2.so.1\n", ""))
    assert rules == ["IFS012"]


def test_autoso_suppresses_missing_library(run):
    _res, rules = run(GOOD_HEAD.replace("libslog2.so.1\n", "").replace(
        "\nslogger2\n", "\n[autoso=add] slogger2\n"))
    assert rules == []


def test_missing_runtime_linker(run):
    res, rules = run(GOOD_HEAD.replace(
        "[type=link] /usr/lib/ldqnx-64.so.2=/proc/boot/ldqnx-64.so.2\n", ""))
    assert rules == ["IFS013"]
    assert "/usr/lib/ldqnx-64.so.2=ldqnx-64.so.2" in res.diagnostics[0].fix


def test_runtime_linker_via_procmgr_symlink(run):
    text = GOOD_HEAD.replace(
        "[type=link] /usr/lib/ldqnx-64.so.2=/proc/boot/ldqnx-64.so.2\n", "").replace(
        "    slogger2 &", "    procmgr_symlink /proc/boot/ldqnx-64.so.2 "
        "/usr/lib/ldqnx-64.so.2\n    slogger2 &")
    _res, rules = run(text)
    assert rules == []


def test_host_file_missing_and_optional(run):
    _res, rules = run(GOOD_HEAD + "no-such-tool\n[+optional] maybe-tool\n")
    assert rules == ["IFS011", "IFS011"]
    res, _ = run(GOOD_HEAD + "[+optional] maybe-tool\n")
    assert res.diagnostics[0].severity == "warning"


def test_arch_mismatch(run):
    _res, rules = run(GOOD_HEAD + "telemetryd\n")
    assert rules == ["IFS020"]


def test_not_executable(run):
    _res, rules = run(GOOD_HEAD + "[perms=0644] uname\n")
    assert rules == ["IFS022"]


def test_script_command_missing_and_external(run):
    text = GOOD_HEAD.replace("    slogger2 &", "    slogger2 &\n    pidin\n"
                             "    [+external] /usr/bin/on-disk-tool &\n"
                             "    [+external]\n    later-tool &")
    res, rules = run(text)
    assert rules == ["IFS009"]
    assert "pidin" in res.diagnostics[0].message


def test_script_internal_commands(run):
    text = GOOD_HEAD.replace("    slogger2 &", "    slogger2 &\n    waitfor\n"
                             "    waitfor /dev/slog soon\n    procmgr_symlink /a\n"
                             "    reopen /dev/ser1 5 x\n    display_msg hello world")
    _res, rules = run(text)
    # IFS025: nothing starts a serial driver before 'reopen /dev/ser1'
    assert sorted(rules) == ["IFS021"] * 4 + ["IFS025"]


def test_script_modifiers_validated(run):
    text = GOOD_HEAD.replace("    slogger2 &", "    [pri=300r] slogger2 &\n"
                             "    [cpu=x] slogger2 &\n    [sesion] slogger2 &")
    _res, rules = run(text)
    assert sorted(rules) == ["IFS001", "IFS016", "IFS016"]


def test_duplicates_and_dupignore(run):
    _res, rules = run(GOOD_HEAD + "slogger2\n")
    assert rules == ["IFS008"]
    _res, rules = run(GOOD_HEAD + "[+dupignore] slogger2\n")
    assert rules == []


def test_bootfile_must_be_first(run):
    text = "libc.so.6\n" + GOOD_HEAD.replace("libc.so.6\n", "")
    _res, rules = run(text)
    assert "IFS004" in rules


def test_multiple_and_physical_boot_attrs(run):
    text = GOOD_HEAD.replace("[virtual=", "[physical=") + "[virtual=x86_64,bios] .b2 = { x }\n"
    _res, rules = run(text, host=False)
    assert "IFS006" in rules and "IFS005" in rules


def test_unsupported_cpu(run):
    res, rules = run(GOOD_HEAD.replace("x86_64,multiboot", "armle-v7,raw"), host=False)
    assert "IFS007" in rules
    assert "aarch64le" in next(d for d in res.diagnostics if d.rule == "IFS007").message


def test_bootstrap_incomplete(run):
    _res, rules = run(GOOD_HEAD.replace("    startup-x86\n", ""), host=False)
    assert "IFS019" in rules


def test_no_startup_script(run):
    text = GOOD_HEAD.split("[+script]")[0] + "libc.so.6\n"
    _res, rules = run(text, host=False)
    assert "IFS023" in rules


def test_attribute_values(run):
    text = GOOD_HEAD + "[uid=root] a\n[type=pipe] b\n[perms=999] c\n[autoso=yes] d\n"
    _res, rules = run(text, host=False)
    assert rules.count("IFS016") == 4


def test_aarch64_image(run):
    text = GOOD_HEAD.replace("x86_64,multiboot", "aarch64le,elf").replace(
        "startup-x86", "startup-qemu-virt")
    _res, rules = run(text)
    assert rules == []
