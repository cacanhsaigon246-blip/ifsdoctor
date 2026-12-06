import json
import shutil

from ifsdoctor import elf, elfgen, fix, rules
from ifsdoctor.cli import main


def test_elf_roundtrip(tmp_path):
    p = elfgen.write(str(tmp_path / "x"), "aarch64le", exe=True, needed=["libc.so.6"],
                     interp="/usr/lib/ldqnx-64.so.2")
    info = elf.parse(p)
    assert info.machine_name == "aarch64" and info.bits == 64
    assert info.needed == ["libc.so.6"]
    assert info.interp == "/usr/lib/ldqnx-64.so.2"
    assert info.is_executable


def test_elf_soname_and_non_elf(tmp_path):
    p = elfgen.write(str(tmp_path / "libz.so.2"), soname="libz.so.2")
    assert elf.parse(p).soname == "libz.so.2"
    t = tmp_path / "notes.txt"
    t.write_text("hello")
    assert elf.parse(str(t)) is None
    assert elf.parse_bytes(b"\x7fELF" + b"\0" * 10) is None


def test_every_rule_has_help():
    for r in rules.RULES.values():
        assert r.help and r.title and r.severity in ("error", "warning", "info")
    assert "IFS012" in rules.markdown_table()


def test_cli_check_exit_codes(examples_dir, target, capsys):
    assert main(["check", f"{examples_dir}/qemu-x86_64.build", "--qnx-target", target]) == 0
    assert main(["check", f"{examples_dir}/broken.build", "--qnx-target", target]) == 1
    out = capsys.readouterr().out
    assert "error[IFS002]" in out and "^" in out


def test_cli_json_and_sarif(examples_dir, target, capsys, tmp_path):
    main(["check", f"{examples_dir}/sensor-gateway.build", "--qnx-target", target,
          "-f", "json"])
    data = json.loads(capsys.readouterr().out)
    got = {d["rule"] for d in data["results"][0]["diagnostics"]}
    assert {"IFS012", "IFS013", "IFS020"} <= got
    out = tmp_path / "r.sarif"
    main(["check", f"{examples_dir}/sensor-gateway.build", "--qnx-target", target,
          "-f", "sarif", "-o", str(out)])
    sarif = json.loads(out.read_text())
    run = sarif["runs"][0]
    assert sarif["version"] == "2.1.0" and run["tool"]["driver"]["name"] == "ifsdoctor"
    ids = [r["id"] for r in run["tool"]["driver"]["rules"]]
    for res in run["results"]:
        assert ids[res["ruleIndex"]] == res["ruleId"]


def test_cli_disable_and_min_severity(examples_dir, target, capsys):
    rc = main(["check", f"{examples_dir}/sensor-gateway.build", "--qnx-target", target,
               "--disable", "IFS012,IFS013,IFS020"])
    assert rc == 0
    rc = main(["check", f"{examples_dir}/qemu-x86_64.build", "--no-host",
               "--min-severity", "warning"])
    assert rc == 0
    assert "IFS000" not in capsys.readouterr().out


def test_fix_makes_broken_file_cleaner(examples_dir, target, tmp_path, capsys):
    src = tmp_path / "broken.build"
    shutil.copy(f"{examples_dir}/broken.build", src)
    main(["check", str(src), "--qnx-target", target, "-f", "json"])
    before = json.loads(capsys.readouterr().out)["results"][0]["diagnostics"]
    assert main(["fix", str(src), "--qnx-target", target, "--write"]) == 0
    capsys.readouterr()
    main(["check", str(src), "--qnx-target", target, "-f", "json"])
    after = json.loads(capsys.readouterr().out)["results"][0]["diagnostics"]
    fixed = {"IFS002", "IFS003", "IFS007", "IFS010", "IFS013"}
    assert fixed & {d["rule"] for d in before} == fixed
    assert not fixed & {d["rule"] for d in after}
    assert len(after) < len(before)


def test_fix_idempotent_on_clean_file(examples_dir, target, capsys):
    assert main(["fix", f"{examples_dir}/qemu-x86_64.build", "--qnx-target", target]) == 0
    assert "nothing to fix" in capsys.readouterr().out


def test_fix_bracket_merge_keeps_comment():
    out = fix._fix_brackets("[uid=0] [gid = 0] libc.so.6 # runtime\n")
    assert out == "[uid=0 gid=0] libc.so.6 # runtime\n"


def test_ls_and_graph(examples_dir, target, capsys):
    main(["ls", f"{examples_dir}/qemu-x86_64.build", "--qnx-target", target])
    out = capsys.readouterr().out
    assert "/proc/boot/ksh" in out and "x86_64" in out and "entries" in out
    main(["graph", f"{examples_dir}/sensor-gateway.build", "--qnx-target", target])
    g = capsys.readouterr().out
    assert g.startswith("graph LR") and "libssl.so.3" in g and "missing" in g
    main(["graph", f"{examples_dir}/sensor-gateway.build", "--qnx-target", target,
          "-f", "dot"])
    assert "digraph" in capsys.readouterr().out


def test_rules_and_explain(capsys):
    assert main(["rules"]) == 0
    assert main(["explain", "IFS013"]) == 0
    assert "ldqnx-64.so.2" in capsys.readouterr().out
    assert main(["explain", "missing-shared-library"]) == 0
    assert main(["explain", "NOPE"]) == 2
