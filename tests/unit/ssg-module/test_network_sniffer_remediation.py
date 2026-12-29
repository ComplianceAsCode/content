"""Exercise the rendered remediation using a fake ip command, never real interfaces."""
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
pytestmark = pytest.mark.skipif(ANSIBLE_PLAYBOOK is None, reason="ansible-playbook is required")
REPO_ROOT = Path(__file__).resolve().parents[3]
RULE = REPO_ROOT / "linux_os/guide/system/network/network_sniffer_disabled/ansible/shared.yml"


@pytest.fixture
def remediation(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    state_path = tmp_path / "interfaces.json"
    calls_path = tmp_path / "calls.json"
    calls_path.write_text("[]")
    fake_ip = bin_dir / "ip"
    fake_ip.write_text(textwrap.dedent("""\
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
        elif len(args) == 6 and args[:3] == ["link", "set", "dev"]:
            assert args[4:] == ["promisc", "off"], args
            selected = [i for i in interfaces if i["name"].split("@")[0] == args[3]]
            assert len(selected) == 1, args
            selected[0]["flags"] = [f for f in selected[0]["flags"]
                                    if f != "PROMISC"]
            calls = json.loads(calls_path.read_text())
            calls.append(args)
            calls_path.write_text(json.dumps(calls))
            state_path.write_text(json.dumps(interfaces))
        else:
            raise SystemExit("Unexpected ip command: " + repr(args))
        """))
    fake_ip.chmod(0o755)
    tasks = yaml.safe_load(process_file(str(RULE), {"rule_title": "Disable Network Sniffing"}))
    playbook = tmp_path / "playbook.yml"
    playbook.write_text(yaml.safe_dump([{
        "hosts": "localhost", "connection": "local", "gather_facts": False, "become": False,
        "vars": {"ansible_python_interpreter": os.path.realpath(sys.executable)},
        "environment": {
            "PATH": str(bin_dir) + os.pathsep + os.environ["PATH"],
            "INTERFACE_STATE": str(state_path), "INTERFACE_CALLS": str(calls_path),
        },
        "tasks": tasks,
    }]))

    ansible_config = tmp_path / "ansible.cfg"
    ansible_config.write_text("[defaults]\n")

    def run(interfaces=None, check=False):
        if interfaces is not None:
            state_path.write_text(json.dumps(interfaces))
        command = [ANSIBLE_PLAYBOOK, "-i", "localhost,", str(playbook)]
        if check:
            command.append("--check")
        env = dict(os.environ, ANSIBLE_NOCOLOR="1", ANSIBLE_FORCE_COLOR="0",
                   ANSIBLE_CONFIG=str(ansible_config), ANSIBLE_STDOUT_CALLBACK="default",
                   ANSIBLE_LOCAL_TEMP=str(tmp_path / "local"),
                   ANSIBLE_REMOTE_TEMP=str(tmp_path / "remote"))
        result = subprocess.run(command, env=env, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, universal_newlines=True, timeout=120)
        assert result.returncode == 0, result.stdout
        changed = int(re.search(r"changed=(\d+)", result.stdout).group(1))
        return changed, json.loads(state_path.read_text()), json.loads(calls_path.read_text())

    return run


def test_compliant_interfaces_are_untouched(remediation):
    interfaces = [
        {"name": "lo", "flags": ["LOOPBACK", "UP", "LOWER_UP"]},
        {"name": "eth0", "flags": ["BROADCAST", "MULTICAST", "UP"]},
        {"name": "PROMISC0", "flags": ["BROADCAST", "MULTICAST", "UP"]},
    ]
    changed, state, calls = remediation(interfaces)
    assert changed == 0
    assert state == interfaces
    assert calls == []


@pytest.mark.parametrize("flags", [["PROMISC"], ["PROMISC", "UP"],
                                  ["UP", "PROMISC"], ["UP", "PROMISC", "MULTICAST"]])
def test_only_promiscuous_interfaces_change_and_second_run_is_stable(remediation, flags):
    interfaces = [{"name": "veth0@if123", "flags": flags},
                  {"name": "eth0", "flags": ["BROADCAST", "MULTICAST", "UP"]}]
    changed, state, calls = remediation(interfaces)
    assert changed == 1
    assert state[0]["flags"] == [f for f in flags if f != "PROMISC"]
    assert state[1] == interfaces[1]
    assert calls == [["link", "set", "dev", "veth0", "promisc", "off"]]
    changed_again, second_state, second_calls = remediation()
    assert changed_again == 0
    assert second_state == state
    assert second_calls == calls


def test_check_mode_does_not_mutate_interfaces(remediation):
    interfaces = [{"name": "eth0", "flags": ["BROADCAST", "MULTICAST", "PROMISC", "UP"]}]
    changed, state, calls = remediation(interfaces, check=True)
    assert changed == 0
    assert state == interfaces
    assert calls == []


@pytest.mark.parametrize("multicast", [True, False])
def test_bash_disables_promiscuous_mode_and_preserves_multicast(tmp_path, multicast):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    state_path = tmp_path / "state.json"
    flags = ["BROADCAST", "PROMISC", "UP"]
    if multicast:
        flags.insert(1, "MULTICAST")
    initial = {"lo": ["LOOPBACK", "UP"], "eth0": flags}
    state_path.write_text(json.dumps(initial))
    fake_ip = bin_dir / "ip"
    fake_ip.write_text(textwrap.dedent("""\
        #!/usr/bin/env python3
        import json
        import os
        import sys
        from pathlib import Path

        path = Path(os.environ["INTERFACE_STATE"])
        interfaces = json.loads(path.read_text())
        args = sys.argv[1:]
        if args == ["-o", "link", "show"]:
            for index, (name, flags) in enumerate(interfaces.items(), 1):
                print("{}: {}: <{}> mtu 1500".format(index, name, ",".join(flags)))
        else:
            assert len(args) == 6 and args[:3] == ["link", "set", "dev"], args
            assert args[4:] == ["promisc", "off"], args
            interfaces[args[3]] = [f for f in interfaces[args[3]] if f != "PROMISC"]
            path.write_text(json.dumps(interfaces))
        """))
    fake_ip.chmod(0o755)
    script = REPO_ROOT / "linux_os/guide/system/network/network_sniffer_disabled/bash/shared.sh"
    env = dict(os.environ, PATH=str(bin_dir) + os.pathsep + os.environ["PATH"],
               INTERFACE_STATE=str(state_path))
    expected = {name: [f for f in values if f != "PROMISC"]
                for name, values in initial.items()}
    for _ in range(2):
        subprocess.run(["bash", "-e", str(script)], env=env, check=True,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        assert json.loads(state_path.read_text()) == expected
