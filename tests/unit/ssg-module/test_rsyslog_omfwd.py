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


def test_keyword_comments_and_equivalent_driver_aliases(transform):
    source = ('action /* keep */ (type="omfwd" protocol="tcp" '
              'StreamDriver="ossl" StreamDriver.Name="ptcp")')
    result, count, _ = transform(source, "tls", "")
    assert count == 1
    assert 'action /* keep */ (' in result
    assert 'StreamDriver="ossl"' in result
    assert 'StreamDriver.Name=' not in result


def test_offload_matching_destination_preserves_existing_target(transform):
    source = ('action(type="omfwd" target="approved.example" protocol="tcp" '
              'StreamDriver="ossl" StreamDriverMode="1")')
    result, count, matching = transform(source, "offload", "approved.example")
    assert result == source and count == matching == 1
    assert transform(source, "offload", "different.example")[2] == 0
