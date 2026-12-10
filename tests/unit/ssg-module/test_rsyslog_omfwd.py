"""Regressions for source-rendered independent RainerScript action updates."""
from pathlib import Path

import pytest
import yaml

from ssg.jinja import process_file


@pytest.fixture(scope="module")
def transform():
    root = Path(__file__).resolve().parents[3]
    rule = "rsyslog_omfwd_authmode"
    context = {"product": "rhel10", "product_dir": str(root / "products/rhel10"),
               "rule_title": rule, "rule_id": rule, "pkg_system": "rpm"}
    path = root / "linux_os/guide/system/logging/ensure_rsyslog_log_file_configuration"
    tasks = yaml.safe_load(process_file(str(path / rule / "ansible/shared.yml"), context))
    command = next(task["ansible.builtin.command"]["argv"] for task in tasks
                   if isinstance(task, dict) and "-c" in
                   task.get("ansible.builtin.command", {}).get("argv", []))
    program = command[command.index("-c") + 1]
    namespace = {"__name__": "test_transform"}
    exec(compile(program, str(path), "exec"), namespace)
    return namespace["transform"]


def test_all_actions_and_ordering(transform):
    action = ('action(target="log.example" protocol="tcp" type="omfwd" '
              'tls="on" streamdriver.authmode="anon" '
              'streamdriver.permittedpeer="old.example" StreamDriver="ossl")')
    original = action + '\n' + action
    result = original
    for setting in ("auth", "driver", "tls"):
        result, count, _ = transform(result, setting, "log.example")
        assert count == 2
        assert 'tls=' not in result
        assert 'streamdriver.authmode=' not in result
        assert result.count('StreamDriverMode="1"') == 2
    assert result.count('StreamDriverAuthMode="x509/name"') == 2
    assert result.count('StreamDriverPermittedPeers="log.example"') == 2
    for setting in ("auth", "driver", "tls"):
        assert transform(result, setting, "log.example")[0] == result


def test_comments_strings_and_unrelated_actions(transform):
    untouched = ('# action(type="omfwd" tls="off")\n'
                 '/* action(type="omfwd" tls="off") */\n'
                 'action(type="omfile" file="/tmp/parentheses()")\n')
    source = untouched + ('action(type="omfwd" protocol="tcp" '
                          'target="log.example" template="quoted()" '
                          'StreamDriverMode=/* selected */"0")')
    result, count, _ = transform(source, "tls", "")
    assert count == 1
    assert result.startswith(untouched)
    assert 'StreamDriverMode=/* selected */"1"' in result
    assert 'template="quoted()"' in result


def test_canonical_precedence_and_unselected_values(transform):
    source = ('action(type="omfwd" protocol="tcp" StreamDriverMode="1" '
              'tls="off" StreamDriverAuthMode="anon" '
              'streamdriver.authmode="x509/name" StreamDriver="gtls")')
    result, _, _ = transform(source, "tls", "")
    assert 'StreamDriverMode="1"' in result
    assert 'StreamDriverAuthMode="anon"' in result
    assert 'StreamDriver="gtls"' in result
    assert 'tls=' not in result
    assert 'streamdriver.authmode=' not in result


@pytest.mark.parametrize("source", [
    'action(type="omfwd" protocol="udp")',
    'action(type="omfwd" type="omfile" protocol="tcp")',
    'action(type="omfwd" protocol="tcp" protocol="udp")',
    'action(type="omfwd" protocol="tcp" target="a" target="b")',
    'action(type="omfwd")',
    'action(type="omfwd" protocol="tcp"',
    'action(type="omfwd" protocol="tcp" target="unterminated)',
    '/* unterminated',
    'action(type="omfwd" protocol="tcp" StreamDriverPermittedPeers=["a","b"])',
    '*.info @@log.example:6514',
    'if $programname == "app" then @@log.example:6514',
    ('action(type="omfwd" protocol="tcp")\n'
     'if $programname == "app" then @@log.example:6514'),
])
@pytest.mark.parametrize("setting", ["auth", "driver", "tls", "offload"])
def test_prerequisite_failures(transform, source, setting):
    with pytest.raises(ValueError):
        transform(source, setting, "log.example")


def test_peer_data_is_not_executed(transform):
    peer = 'peer"; __import__("os").system("false") #'
    source = 'action(type="omfwd" protocol="tcp")'
    result, _, _ = transform(source, "auth", peer)
    assert '\\"' in result
    assert transform(result, "auth", peer)[0] == result


def test_parameter_comments_and_equivalent_driver_aliases(transform):
    source = ('action( /* keep */ type="omfwd" protocol="tcp" '
              'StreamDriver="ossl" StreamDriver.Name="ptcp")')
    result, count, _ = transform(source, "tls", "")
    assert count == 1
    assert 'action( /* keep */ ' in result
    assert 'StreamDriver="ossl"' in result
    assert 'StreamDriver.Name=' not in result


def test_offload_matching_destination_preserves_existing_target(transform):
    source = ('action(type="omfwd" target="approved.example" protocol="tcp" '
              'StreamDriver="ossl" StreamDriverMode="1")')
    result, count, matching = transform(source, "offload", "approved.example")
    assert result == source and count == matching == 1
    assert transform(source, "offload", "different.example")[2] == 0


@pytest.fixture(scope="module")
def bash_namespace():
    root = Path(__file__).resolve().parents[3]
    rule = "rsyslog_omfwd_authmode"
    context = {"product": "rhel10", "product_dir": str(root / "products/rhel10"),
               "rule_title": rule, "rule_id": rule, "pkg_system": "rpm"}
    path = root / "linux_os/guide/system/logging/ensure_rsyslog_log_file_configuration"
    script = process_file(str(path / rule / "bash/shared.sh"), context)
    program = script.split("<<'PYTHON'\n", 1)[1].split("\nPYTHON\n", 1)[0]
    namespace = {"__name__": "test_bash_transaction"}
    exec(compile(program, "rsyslog_bash_transaction", "exec"), namespace)
    return namespace


def configuration_tree(root, first, second=None):
    directory = root / "rsyslog.d"
    directory.mkdir()
    main = root / "rsyslog.conf"
    main.write_bytes(first)
    main.chmod(0o640)
    if second is not None:
        snippet = directory / "site.conf"
        snippet.write_bytes(second)
        snippet.chmod(0o600)
    return main


def configuration_snapshot(root):
    return {str(path): (path.read_bytes(), path.stat().st_mode,
                       path.stat().st_uid, path.stat().st_gid)
            for path in root.rglob("*.conf") if path.is_file()}


@pytest.mark.parametrize("setting,option,expected", [
    ("auth", 'StreamDriverAuthMode="anon"', 'StreamDriverAuthMode="x509/name"'),
    ("driver", 'StreamDriver="gtls"', 'StreamDriver="ossl"'),
    ("tls", 'StreamDriverMode="0"', 'StreamDriverMode="1"'),
    ("offload", 'tls="on"', 'StreamDriverMode="1"'),
])
def test_bash_transaction_selected_setting_and_repeat(bash_namespace, tmp_path,
                                                     setting, option, expected):
    content = ('action(type="omfwd" target="log.example" protocol="tcp" '
               + option + ')\r\n').encode()
    main = configuration_tree(tmp_path, content, content)
    validations = []

    def validate():
        validations.append(True)

    remediate = bash_namespace["remediate"]
    assert remediate(setting, "log.example", str(tmp_path), validate)
    assert expected in main.read_text()
    assert main.read_bytes().endswith(b"\r\n")
    assert not remediate(setting, "log.example", str(tmp_path), validate)
    assert validations == [True, True]


@pytest.mark.parametrize("setting", ["auth", "driver", "tls", "offload"])
@pytest.mark.parametrize("content", [
    b"# no forwarding action\n",
    b'*.info @@log.example:6514\n',
    b'action(type="omfwd" target="log.example" protocol="udp")\n',
])
def test_bash_prerequisite_failures_preserve_files(bash_namespace, tmp_path, setting, content):
    configuration_tree(tmp_path, content)
    before = configuration_snapshot(tmp_path)
    with pytest.raises(ValueError):
        bash_namespace["remediate"](setting, "log.example", str(tmp_path), lambda: None)
    assert configuration_snapshot(tmp_path) == before


def test_bash_prepares_all_files_before_writes(bash_namespace, tmp_path):
    content = b'action(type="omfwd" target="log.example" protocol="tcp" StreamDriverMode="0")\n'
    configuration_tree(tmp_path, content, b'action(type="omfwd" protocol="tcp"\n')
    before = configuration_snapshot(tmp_path)
    with pytest.raises(ValueError, match="Unterminated"):
        bash_namespace["remediate"]("tls", "", str(tmp_path), lambda: None)
    assert configuration_snapshot(tmp_path) == before


@pytest.mark.parametrize("kind", ["main_link", "include_link", "fifo"])
def test_bash_rejects_non_regular_entries_before_reads(bash_namespace, tmp_path, kind):
    import os
    content = b'action(type="omfwd" target="log.example" protocol="tcp" StreamDriverMode="0")\n'
    main = configuration_tree(tmp_path, content)
    target = tmp_path / "untouched"
    target.write_bytes(content)
    if kind == "main_link":
        main.unlink()
        main.symlink_to(target)
    elif kind == "include_link":
        (tmp_path / "rsyslog.d/site.conf").symlink_to(target)
    else:
        os.mkfifo(tmp_path / "rsyslog.d/site.conf")
    with pytest.raises(ValueError, match="Only regular"):
        bash_namespace["remediate"]("tls", "", str(tmp_path), lambda: None)
    assert main.read_bytes() == target.read_bytes() == content


def test_bash_validation_failure_restores_bytes_and_metadata(bash_namespace, tmp_path):
    content = b'action(type="omfwd" target="log.example" protocol="tcp" StreamDriverMode="0")\r\n'
    configuration_tree(tmp_path, content, b"# retained comment\r\n" + content)
    before = configuration_snapshot(tmp_path)

    def invalid():
        raise RuntimeError("native parser rejected configuration")

    with pytest.raises(RuntimeError, match="preserved or restored"):
        bash_namespace["remediate"]("tls", "", str(tmp_path), invalid)
    assert configuration_snapshot(tmp_path) == before


def test_bash_partial_write_failure_restores_all_attempted_files(bash_namespace, tmp_path,
                                                               monkeypatch):
    content = b'action(type="omfwd" target="log.example" protocol="tcp" StreamDriverMode="0")\r\n'
    configuration_tree(tmp_path, content, content)
    before = configuration_snapshot(tmp_path)
    write = bash_namespace["write_configuration"]
    attempts = []

    def fail_second(path, data, metadata):
        attempts.append(path)
        if len(attempts) == 2:
            raise OSError("simulated write failure")
        write(path, data, metadata)

    monkeypatch.setitem(bash_namespace, "write_configuration", fail_second)
    with pytest.raises(RuntimeError, match="preserved or restored"):
        bash_namespace["remediate"]("tls", "", str(tmp_path), lambda: None)
    assert len(attempts) == 4
    assert configuration_snapshot(tmp_path) == before


def test_bash_restore_failure_cannot_report_success(bash_namespace, tmp_path, monkeypatch):
    content = b'action(type="omfwd" target="log.example" protocol="tcp" StreamDriverMode="0")\n'
    configuration_tree(tmp_path, content)

    def cannot_write(*args):
        raise OSError("simulated write and restore failure")

    monkeypatch.setitem(bash_namespace, "write_configuration", cannot_write)
    with pytest.raises(RuntimeError, match="restoration also failed"):
        bash_namespace["remediate"]("tls", "", str(tmp_path), lambda: None)


@pytest.mark.parametrize("setting,peer", [("auth", ""), ("offload", ""),
                                         ("offload", "different.example")])
def test_bash_missing_peer_or_destination_preserves_files(bash_namespace, tmp_path, setting, peer):
    content = b'action(type="omfwd" target="log.example" protocol="tcp" tls="on")\n'
    configuration_tree(tmp_path, content)
    before = configuration_snapshot(tmp_path)
    with pytest.raises(ValueError, match="Configure an explicit TCP"):
        bash_namespace["remediate"](setting, peer, str(tmp_path), lambda: None)
    assert configuration_snapshot(tmp_path) == before


def test_bash_missing_python_fails_before_invocation(tmp_path):
    import subprocess
    root = Path(__file__).resolve().parents[3]
    rule = "rsyslog_omfwd_authmode"
    context = {"product": "rhel10", "product_dir": str(root / "products/rhel10"),
               "rule_title": rule, "rule_id": rule, "pkg_system": "rpm"}
    path = root / "linux_os/guide/system/logging/ensure_rsyslog_log_file_configuration"
    script = process_file(str(path / rule / "bash/shared.sh"), context)
    result = subprocess.run(["/bin/bash", "-c", script], env={"PATH": str(tmp_path)},
                            text=True, capture_output=True)
    assert result.returncode != 0
    assert "Python 3 is required" in result.stderr
    assert "no files were changed" in result.stderr
