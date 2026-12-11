"""Verify source-rendered remediation with a controlled authselect 1.5-style CLI.

The backend deliberately accepts metadata-valid but content-modified profiles,
matching authselect 1.5.3. Native package acceptance is a separate test layer.
"""
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml
from ssg.jinja import process_file

ROOT = Path(__file__).resolve().parents[3]
ANSIBLE = shutil.which("ansible-playbook")
pytestmark = pytest.mark.skipif(ANSIBLE is None, reason="ansible-playbook required")


@pytest.fixture(params=["rhel8", "rhel9", "rhel10"])
def remediation(tmp_path, request):
    state = tmp_path / "state.json"
    config_root = tmp_path / "authselect"
    config_root.mkdir()
    executable = tmp_path / "bin/authselect"
    executable.parent.mkdir()
    executable.write_text("#!" + os.path.realpath(sys.executable) + "\n" + r'''
import json
import os
import sys
from pathlib import Path

path = Path(os.environ['AUTHSELECT_STATE'])
root = Path(os.environ['AUTHSELECT_CONFIG_ROOT'])
s = json.loads(path.read_text())
args = sys.argv[1:]
s['calls'].append(args)
rc = 0
if args == ['check']:
    # Since 1.5, content edits need not make the metadata check fail.
    rc = 0 if s['managed'] else 1
elif args == ['current']:
    print('Profile ID: ' + s['profile'] + '\nEnabled features:')
    for feature in s['features']:
        print('- ' + feature)
elif args == ['current', '--raw']:
    rc = 0 if s['managed'] else 1
    print(s['profile'] + ' ' + ' '.join(s['features']))
elif args and args[0] == 'test':
    assert args[1] == s['profile'], args
    assert args[3:] == s['features'], args
    name = s['options'][args[2]]
    content = s['rendered'][name]
    if content:
        sys.stdout.write('File /etc/authselect/' + name + ':\n' + content + '\n\n')
    else:
        sys.stdout.write('File /etc/authselect/' + name + ': Empty\n\n')
elif args and args[0] in ('select', 'enable-feature', 'apply-changes'):
    if args[0] == 'enable-feature':
        s['features'].append(args[1])
    # Model the destructive regeneration this prerequisite must prevent.
    for name, content in s['rendered'].items():
        (root / name).write_text(s['preamble'] + content)
    (root / 'authselect.conf').write_text(s['profile'] + '\n' +
                                         ''.join(f + '\n' for f in s['features']))
    s['modified'] = False
else:
    raise SystemExit('Unexpected authselect call: ' + repr(args))
path.write_text(json.dumps(s))
sys.exit(rc)
''')
    executable.chmod(0o755)
    rule = ROOT / (
        "linux_os/guide/system/accounts/accounts-pam/locking_out_password_attempts/"
        "account_password_pam_faillock_password_auth/ansible/shared.yml")
    tasks = yaml.safe_load(process_file(str(rule), {
        "product": request.param, "rule_title": "Regression", "rule_id": "regression"}))
    guards = []

    def visit(items):
        for task in items:
            for key in ("block", "rescue", "always"):
                visit(task.get(key, []))
            if task.get("ansible.builtin.stat", {}).get("path") == "/usr/bin/authselect":
                task["ansible.builtin.stat"]["path"] = str(executable)
            command = task.get("ansible.builtin.command", {})
            if isinstance(command, dict) and "argv" in command:
                program = command["argv"][2]
                if "def verify_configuration(" in program:
                    guards.append(program)
                    # Redirect only fixture paths; execute the actual rendered program.
                    assert program.count('Path("/etc/authselect")') == 1
                    assert program.count('"/usr/bin/authselect"') == 1
                    command["argv"][2] = program.replace(
                        'Path("/etc/authselect")', 'Path(' + repr(str(config_root)) + ')'
                    ).replace('"/usr/bin/authselect"', repr(str(executable)))

    visit(tasks)
    assert len(guards) == 1
    namespace = {"__name__": "fixture_constants"}
    exec(compile(guards[0], "rendered-guard", "exec"), namespace)
    options = {"--" + option: name for option, name in namespace["FILES"]}
    options["--switchable-auth"] = "switchable-auth"
    preamble = namespace["CURRENT_PREAMBLE"].decode()
    play = tmp_path / "play.yml"
    interpreter = os.path.realpath(sys.executable)
    play.write_text(yaml.safe_dump([{
        "hosts": "localhost", "connection": "local", "gather_facts": False,
        "vars": {"ansible_python_interpreter": interpreter,
                 "ansible_facts": {"python": {"executable": interpreter}}},
        "environment": {"PATH": str(executable.parent) + os.pathsep + os.environ["PATH"],
                        "AUTHSELECT_STATE": str(state),
                        "AUTHSELECT_CONFIG_ROOT": str(config_root)},
        "tasks": tasks,
    }], sort_keys=False))
    config = tmp_path / "ansible.cfg"
    config.write_text("[defaults]\n")

    def run(initial=None, check=False):
        if initial is not None:
            data = dict(initial, calls=[], profile=initial.get("profile", "sssd"),
                        options=options, preamble=preamble)
            data["rendered"] = {name: "#%PAM-1.0\nauth required pam_env.so\n"
                                for name in options.values()}
            # Empty output has a distinct CLI frame and appears in native profiles.
            data["rendered"]["dconf-locks"] = ""
            if data.get("custom_applied"):
                data["rendered"]["password-auth"] += "auth optional pam_warn.so # custom\n"
            for name, content in data["rendered"].items():
                (config_root / name).write_text(preamble + content)
            (config_root / "authselect.conf").write_text(
                data["profile"] + "\n" + "".join(f + "\n" for f in data["features"]))
            if data["modified"]:
                with (config_root / "password-auth").open("a") as stream:
                    stream.write("auth optional pam_warn.so # site sentinel\n")
            state.write_text(json.dumps(data))
        before = {p.name: p.read_bytes() for p in config_root.iterdir()}
        result = subprocess.run(
            [ANSIBLE, "-i", "localhost,", str(play)] + (["--check"] if check else []),
            text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=90,
            env=dict(os.environ, ANSIBLE_CONFIG=str(config), ANSIBLE_NOCOLOR="1",
                     ANSIBLE_LOCAL_TEMP=str(tmp_path / "local"),
                     ANSIBLE_REMOTE_TEMP=str(tmp_path / "remote")))
        changes = re.findall(r"changed=(\d+)", result.stdout)
        after = {p.name: p.read_bytes() for p in config_root.iterdir()}
        return (result.returncode, int(changes[-1]) if changes else -1,
                json.loads(state.read_text()), result.stdout, before, after)

    return run


@pytest.mark.parametrize("managed,modified", [(True, True), (False, False)])
def test_invalid_profile_is_preserved_before_any_mutation(remediation, managed, modified):
    rc, _, state, output, before, after = remediation({
        "managed": managed, "modified": modified, "features": []})
    assert rc != 0, output
    assert state["managed"] == managed and state["modified"] == modified
    assert before == after
    assert state["calls"][0] == ["check"]
    assert not any(call[0] in ("select", "enable-feature", "apply-changes")
                   for call in state["calls"])
    if managed:
        assert "Authselect files differ" in output, output
        assert any(call[0] == "test" for call in state["calls"])
    else:
        assert "integrity check failed" in output, output
        assert state["calls"] == [["check"]]


@pytest.mark.parametrize("features", [[], ["with-faillock"]])
def test_valid_profile_enables_only_missing_feature(remediation, features):
    rc, changed, state, output, _, _ = remediation({
        "managed": True, "modified": False, "features": features})
    assert rc == 0, output
    assert state["features"] == ["with-faillock"]
    assert not any(call[0] == "select" for call in state["calls"])
    assert (changed > 0) == (not features)
    rc, changed, _, output, before, after = remediation()
    assert rc == 0 and changed == 0, output
    assert before == after


def test_applied_custom_profile_preserves_other_features(remediation):
    rc, _, state, output, before, after = remediation({
        "managed": True, "modified": False, "profile": "custom/site profile",
        "features": ["with-silent-lastlog"], "custom_applied": True})
    assert rc == 0, output
    assert state["features"] == ["with-silent-lastlog", "with-faillock"]
    assert before["password-auth"] == after["password-auth"]


@pytest.mark.parametrize("modified", [False, True])
def test_check_mode_never_regenerates_content(remediation, modified):
    rc, _, state, output, before, after = remediation({
        "managed": True, "modified": modified, "features": []}, check=True)
    assert (rc != 0) == modified, output
    assert before == after
    assert not any(call[0] in ("select", "enable-feature", "apply-changes")
                   for call in state["calls"])
