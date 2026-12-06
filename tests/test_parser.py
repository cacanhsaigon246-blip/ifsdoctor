from ifsdoctor.parser import find_comment, parse


def p(text, env=None):
    return parse("t.build", env=env or {}, text=text)


def test_comment_rules():
    assert find_comment("ksh # shell")[0] == 4
    assert find_comment("# whole line")[0] == 0
    pos, glued = find_comment("ksh# shell")
    assert pos == -1 and glued == [3]


def test_default_prefix_and_mapping():
    bf = p("ksh\n/usr/lib/ldqnx-64.so.2=ldqnx-64.so.2\n[prefix=etc] hosts\n")
    targets = [e.target for e in bf.entries]
    assert targets == ["proc/boot/ksh", "usr/lib/ldqnx-64.so.2", "etc/hosts"]
    assert bf.entries[1].host == "ldqnx-64.so.2"


def test_global_attributes_apply_to_following_files():
    bf = p("[uid=0 gid=0 perms=0755]\na\nb\n[uid=5] c\nd\n")
    uids = [e.attrs.get("uid") for e in bf.entries]
    assert uids == ["0", "0", "5", "0"]


def test_inline_file_multiline_and_escape():
    bf = p("[+script] .script = {\n  echo \\}\n  ksh &\n}\nlibc.so.6\n")
    inline = bf.entries[0]
    assert inline.kind == "inline" and inline.attrs["script"] is True
    assert [t.strip() for _, t in inline.body] == ["echo \\}", "ksh &"]
    assert bf.entries[1].target == "proc/boot/libc.so.6"


def test_inline_single_line():
    bf = p(".motd = { hello }\n")
    assert bf.entries[0].body == [(1, " hello ")]


def test_unterminated_inline():
    bf = p("[+script] .script = {\n ksh &\n")
    assert "IFS014" in [d.rule for d in bf.diagnostics]


def test_line_continuation():
    bf = p("[uid=0 \\\n gid=0] libc.so.6\n")
    assert bf.entries[0].attrs["gid"] == "0"


def test_variables():
    bf = p("/etc/hosts=${ETC}/hosts\n", env={"ETC": "/src/etc"})
    assert bf.entries[0].host == "/src/etc/hosts"
    bf = p("/etc/hosts=${NOPE}/hosts\n")
    assert [d.rule for d in bf.diagnostics] == ["IFS018"]


def test_syntax_diagnostics():
    bf = p("[uid=0] [gid=0] a\n[perms = 0755] b\n[perm=0644] c\nd# x\ne f\n")
    rules = [d.rule for d in bf.diagnostics]
    for r in ("IFS002", "IFS003", "IFS001", "IFS010", "IFS015"):
        assert r in rules, r
    unknown = next(d for d in bf.diagnostics if d.rule == "IFS001")
    assert "perms" in unknown.message


def test_boolean_attr_given_value():
    bf = p("[script=yes] x\n")
    assert "IFS016" in [d.rule for d in bf.diagnostics]


def test_boot_attr_only_on_bootfile():
    bf = p("[virtual=x86_64,bios] .boot = {\n startup-x86 procnto-smp-instr\n}\nksh\n")
    assert bf.cpu == "x86_64"
    assert bf.boot_entry is bf.entries[0]
    assert "virtual" not in bf.entries[1].attrs


def test_include(tmp_path):
    inc = tmp_path / "libs.build"
    inc.write_text("libc.so.6\n")
    main = tmp_path / "main.build"
    main.write_text("[+include] libs.build\nksh\n[+include] missing.build\n")
    bf = parse(str(main), env={})
    assert [e.target for e in bf.entries] == ["proc/boot/libc.so.6", "proc/boot/ksh"]
    assert [d.rule for d in bf.diagnostics] == ["IFS017"]


def test_inline_suppression(run):
    _res, rules = run("[virtual=x86_64,bios] .b = {\n startup-x86 procnto-smp-instr\n}\n"
                     "[+script] .s = {\n foo & # ifsdoctor: disable=IFS009\n}\n",
                     host=False)
    assert "IFS009" not in rules
