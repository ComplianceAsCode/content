"""Exercise the rendered remediations using a fake ip command, never real interfaces."""
import json
import os
import re
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest
import yaml

from ssg.jinja import process_file


ANSIBLE_PLAYBOOK = shutil.which("ansible-playbook")
REPO_ROOT = Path(__file__).resolve().parents[3]
RULE_DIR = REPO_ROOT / "linux_os/guide/system/network/network_sniffer_disabled"
ANSIBLE_RULE = RULE_DIR / "ansible/shared.yml"
BASH_RULE = RULE_DIR / "bash/shared.sh"
VARIABLE = "var_network_sniffer_disable_multicast"
VALUES = ["preserve", "disable"]

FAKE_IP = """\
    #!/usr/bin/env python3
    import json
    import os
    import sys
    from pathlib import Path

    state_path = Path(os.environ["INTERFACE_STATE"])
    calls_path = Path(os.environ["INTERFACE_CALLS"])
    interfaces = json.loads(state_path.read_text())
    args = sys.argv[1:]
    if args == ["-o", "link", "show"]:
        for index, interface in enumerate(interfaces, 1):
            print("{}: {}: <{}> mtu 1500 state UP link/ether 00:11:22:33:44:55".format(
                index, interface["name"], ",".join(interface["flags"])))
    elif args[:3] == ["link", "set", "dev"] and args[4:] in (
            ["promisc", "off"], ["multicast", "off", "promisc", "off"]):
        selected = [i for i in interfaces if i["name"].split("@")[0] == args[3]]
        assert len(selected) == 1, args
        removed = {"PROMISC", "MULTICAST"} if "multicast" in args else {"PROMISC"}
        selected[0]["flags"] = [f for f in selected[0]["flags"] if f not in removed]
        calls = json.loads(calls_path.read_text())
        calls.append(args)
        calls_path.write_text(json.dumps(calls))
        state_path.write_text(json.dumps(interfaces))
    else:
        raise SystemExit("Unexpected ip command: " + repr(args))
    """


def expected_call(interface, value):
    call = ["link", "set", "dev", interface]
    if value == "disable":
        call += ["multicast", "off"]
    return call + ["promisc", "off"]


def expected_flags(flags, value):
    removed = {"PROMISC", "MULTICAST"} if value == "disable" else {"PROMISC"}
    if "PROMISC" not in flags:
        return list(flags)
    return [f for f in flags if f not in removed]


def prepare(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(parents=True)
    fake_ip = bin_dir / "ip"
    fake_ip.write_text(textwrap.dedent(FAKE_IP))
    fake_ip.chmod(0o755)
    state_path = tmp_path / "interfaces.json"
    calls_path = tmp_path / "calls.json"
    calls_path.write_text("[]")
    env = {
        "PATH": str(bin_dir) + os.pathsep + os.environ["PATH"],
        "INTERFACE_STATE": str(state_path),
        "INTERFACE_CALLS": str(calls_path),
    }
    return state_path, calls_path, env


def read_results(state_path, calls_path):
    return json.loads(state_path.read_text()), json.loads(calls_path.read_text())


class Remediation:
    def __init__(self, kind, value, tmp_path):
        self.kind = kind
        self.value = value
        self.tmp_path = tmp_path
        self.state_path, self.calls_path, self.env = prepare(tmp_path)
        if kind == "ansible":
            self.prepare_ansible()
        else:
            self.prepare_bash()

    def prepare_bash(self):
        source = process_file(str(BASH_RULE), {"rule_title": "Disable Network Sniffing"})
        placeholder = "{}='(bash-populate {})'".format(VARIABLE, VARIABLE)
        assert placeholder in source, source
        self.script = self.tmp_path / "remediation.sh"
        self.script.write_text(source.replace(
            placeholder, "{}='{}'".format(VARIABLE, self.value)))

    def prepare_ansible(self):
        source = process_file(str(ANSIBLE_RULE), {"rule_title": "Disable Network Sniffing"})
        placeholder = "- (xccdf-var {})".format(VARIABLE)
        assert placeholder in source, source
        # Mirror what the build generates from the (xccdf-var ...) placeholder.
        source = source.replace(placeholder, textwrap.dedent("""\
            - name: XCCDF Value {0} # promote to variable
              set_fact:
                {0}: !!str {1}
              tags:
                - always""").format(VARIABLE, self.value))
        tasks = yaml.safe_load(source)
        self.playbook = self.tmp_path / "playbook.yml"
        self.playbook.write_text(yaml.safe_dump([{
            "hosts": "localhost", "connection": "local", "gather_facts": False,
            "become": False,
            "vars": {"ansible_python_interpreter": os.path.realpath(sys.executable)},
            "environment": self.env,
            "tasks": tasks,
        }]))
        self.ansible_config = self.tmp_path / "ansible.cfg"
        self.ansible_config.write_text("[defaults]\n")

    def run(self, interfaces=None, check=False):
        if interfaces is not None:
            self.state_path.write_text(json.dumps(interfaces))
        if self.kind == "bash":
            assert not check
            env = dict(os.environ, **self.env)
            result = subprocess.run(["bash", "-e", str(self.script)], env=env,
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    universal_newlines=True, timeout=120)
            assert result.returncode == 0, result.stdout
            state, calls = read_results(self.state_path, self.calls_path)
            return None, state, calls
        command = [ANSIBLE_PLAYBOOK, "-i", "localhost,", str(self.playbook)]
        if check:
            command.append("--check")
        env = dict(os.environ, ANSIBLE_NOCOLOR="1", ANSIBLE_FORCE_COLOR="0",
                   ANSIBLE_CONFIG=str(self.ansible_config), ANSIBLE_STDOUT_CALLBACK="default",
                   ANSIBLE_LOCAL_TEMP=str(self.tmp_path / "local"),
                   ANSIBLE_REMOTE_TEMP=str(self.tmp_path / "remote"))
        result = subprocess.run(command, env=env, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, universal_newlines=True, timeout=120)
        assert result.returncode == 0, result.stdout
        changed = int(re.search(r"changed=(\d+)", result.stdout).group(1))
        state, calls = read_results(self.state_path, self.calls_path)
        return changed, state, calls


pytestmark = pytest.mark.parametrize("kind", [
    "bash",
    pytest.param("ansible", marks=pytest.mark.skipif(
        ANSIBLE_PLAYBOOK is None, reason="ansible-playbook is required")),
])


def test_compliant_interfaces_are_untouched(kind, tmp_path):
    for value in VALUES:
        remediation = Remediation(kind, value, tmp_path / value)
        interfaces = [
            {"name": "lo", "flags": ["LOOPBACK", "UP", "LOWER_UP"]},
            {"name": "eth0", "flags": ["BROADCAST", "MULTICAST", "UP"]},
            {"name": "eth1", "flags": ["BROADCAST", "UP"]},
            {"name": "PROMISC0", "flags": ["BROADCAST", "MULTICAST", "UP"]},
        ]
        _, state, calls = remediation.run(interfaces)
        assert state == interfaces
        assert calls == []


@pytest.mark.parametrize("value", VALUES)
@pytest.mark.parametrize("flags", [["PROMISC"], ["PROMISC", "UP"],
                                  ["UP", "PROMISC"], ["UP", "PROMISC", "MULTICAST"]])
def test_only_promiscuous_interfaces_change_and_second_run_is_stable(
        kind, tmp_path, value, flags):
    remediation = Remediation(kind, value, tmp_path)
    interfaces = [{"name": "veth0@if123", "flags": flags},
                  {"name": "eth0", "flags": ["BROADCAST", "MULTICAST", "UP"]},
                  {"name": "eth1", "flags": ["BROADCAST", "UP"]}]
    _, state, calls = remediation.run(interfaces)
    assert state[0]["flags"] == expected_flags(flags, value)
    assert state[1:] == interfaces[1:]
    assert calls == [expected_call("veth0", value)]
    _, second_state, second_calls = remediation.run()
    assert second_state == state
    assert second_calls == calls


@pytest.mark.parametrize("value", VALUES)
def test_mixed_interfaces(kind, tmp_path, value):
    remediation = Remediation(kind, value, tmp_path)
    interfaces = [
        {"name": "lo", "flags": ["LOOPBACK", "PROMISC", "UP"]},
        {"name": "eth0", "flags": ["BROADCAST", "MULTICAST", "PROMISC", "UP"]},
        {"name": "eth1", "flags": ["BROADCAST", "MULTICAST", "UP"]},
        {"name": "eth2", "flags": ["BROADCAST", "PROMISC", "UP"]},
    ]
    _, state, calls = remediation.run(interfaces)
    assert [i["flags"] for i in state] == [
        expected_flags(i["flags"], value) for i in interfaces]
    assert sorted(calls) == sorted([expected_call("lo", value),
                                    expected_call("eth0", value),
                                    expected_call("eth2", value)])


def test_check_mode_does_not_mutate_interfaces(kind, tmp_path):
    if kind != "ansible":
        pytest.skip("check mode applies to Ansible only")
    for value in VALUES:
        remediation = Remediation(kind, value, tmp_path / value)
        interfaces = [{"name": "eth0", "flags": ["BROADCAST", "MULTICAST", "PROMISC", "UP"]}]
        changed, state, calls = remediation.run(interfaces, check=True)
        assert changed == 0
        assert state == interfaces
        assert calls == []
