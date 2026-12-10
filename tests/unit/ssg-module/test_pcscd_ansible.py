"""Run the pcscd remediation with real Ansible modules and an isolated systemctl."""

import copy
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import textwrap

import pytest
import yaml

from ssg.jinja import process_file


ANSIBLE_PLAYBOOK = shutil.which("ansible-playbook")
pytestmark = pytest.mark.skipif(ANSIBLE_PLAYBOOK is None, reason="ansible-playbook is required")
REPO_ROOT = Path(__file__).resolve().parents[3]
RULE = (REPO_ROOT / "linux_os/guide/system/accounts/accounts-physical/screen_locking/"
        "smart_card_login/service_pcscd_enabled/ansible/shared.yml")


def unit(enabled="indirect", active=False, masked=False):
    return {"enabled": enabled, "active": active, "masked": masked}


@pytest.fixture
def remediation(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    unit_dir = tmp_path / "units"
    unit_dir.mkdir()
    state_path = tmp_path / "units.json"
    calls_path = tmp_path / "calls.json"
    calls_path.write_text("[]")
    fake_systemctl = bin_dir / "systemctl"
    fake_systemctl.write_text(textwrap.dedent("""\
        #!/usr/bin/env python3
        import json
        import os
        import sys
        from pathlib import Path

        state_path = Path(os.environ["PCSCD_TEST_STATE"])
        calls_path = Path(os.environ["PCSCD_TEST_CALLS"])
        units = json.loads(state_path.read_text())
        args = sys.argv[1:]
        action, name = args[:2]
        assert name in units, args
        current = units[name]
        if action == "show":
            print("LoadState=" + ("masked" if current["masked"] else "loaded"))
            print("ActiveState=" + ("active" if current["active"] else "inactive"))
            print("UnitFileState=" + current["enabled"])
        elif action == "is-enabled":
            enabled = "masked" if current["masked"] else current["enabled"]
            print(enabled)
            sys.exit(0 if enabled in ("enabled", "indirect") else 1)
        elif action in ("enable", "unmask", "start"):
            assert len(args) == 2, args
            if action == "enable":
                if current["enabled"] == "indirect":
                    units["pcscd.socket"]["enabled"] = "enabled"
                else:
                    current["enabled"] = "enabled"
            elif action == "unmask":
                current["masked"] = False
            elif action == "start":
                assert not current["masked"], args
                if name == "pcscd.socket":
                    assert not units["pcscd.service"]["masked"], args
                current["active"] = True
            calls = json.loads(calls_path.read_text())
            calls.append(args)
            calls_path.write_text(json.dumps(calls))
            state_path.write_text(json.dumps(units))
        else:
            raise SystemExit("Unexpected systemctl command: " + repr(args))
        """))
    fake_systemctl.chmod(0o755)
    rendered = yaml.safe_load(process_file(str(RULE), {
        "rule_title": "Enable the pcscd Service", "init_system": "systemd",
    }))
    config = tmp_path / "ansible.cfg"
    config.write_text("[defaults]\n")

    def run(units=None, installed=True, check=False, skip=False, legacy=False):
        if units is not None:
            state_path.write_text(json.dumps(units))
            calls_path.write_text("[]")
            socket = unit_dir / "pcscd.socket"
            if socket.exists() or socket.is_symlink():
                socket.unlink()
            if "pcscd.socket" in units:
                if units["pcscd.socket"]["masked"]:
                    socket.symlink_to("/dev/null")
                else:
                    socket.write_text("[Socket]\nListenStream=/run/pcscd/pcscd.comm\n")
        tasks = copy.deepcopy(rendered)
        # Supply package facts without inspecting the host package manager.
        tasks[0]["block"][0] = {
            "name": "Provide isolated package facts",
            "ansible.builtin.set_fact": {
                "ansible_facts": {"packages": {"pcsc-lite": []} if installed else {}},
            },
        }
        # Keep the production find module and branch predicates; only rebase its paths.
        tasks[0]["block"][1]["block"][0]["ansible.builtin.find"]["paths"] = [str(unit_dir)]
        if legacy:
            tasks = [{
                "name": "Reproduce the previous indirect service enablement",
                "ansible.builtin.systemd": {
                    "name": "pcscd.service", "enabled": True,
                    "state": "started", "masked": False,
                },
            }]
        playbook = tmp_path / "playbook.yml"
        playbook.write_text(yaml.safe_dump([{
            "hosts": "localhost", "connection": "local", "gather_facts": False,
            "become": False,
            "vars": {"ansible_python_interpreter": os.path.realpath(sys.executable)},
            "environment": {
                "PATH": str(bin_dir) + os.pathsep + os.environ["PATH"],
                "PCSCD_TEST_STATE": str(state_path), "PCSCD_TEST_CALLS": str(calls_path),
            },
            "tasks": tasks,
        }]))
        command = [ANSIBLE_PLAYBOOK, "-i", "localhost,", str(playbook)]
        if check:
            command.append("--check")
        if skip:
            command.extend(["--skip-tags", "special_service_block"])
        env = dict(os.environ, ANSIBLE_NOCOLOR="1", ANSIBLE_FORCE_COLOR="0",
                   ANSIBLE_CONFIG=str(config), ANSIBLE_STDOUT_CALLBACK="default",
                   ANSIBLE_LOCAL_TEMP=str(tmp_path / "local"),
                   ANSIBLE_REMOTE_TEMP=str(tmp_path / "remote"))
        result = subprocess.run(command, env=env, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, universal_newlines=True, timeout=120)
        assert result.returncode == 0, result.stdout
        recap = re.search(r"changed=(\d+)", result.stdout)
        changed = int(recap.group(1)) if recap else 0
        return changed, json.loads(state_path.read_text()), json.loads(calls_path.read_text())

    return run


@pytest.mark.parametrize("active", [False, True])
def test_compliant_socket_preserves_idle_or_running_service(remediation, active):
    units = {"pcscd.service": unit(active=active),
             "pcscd.socket": unit(enabled="enabled", active=True)}
    changed, state, calls = remediation(units)
    assert changed == 0
    assert state == units
    assert calls == []


def test_regression_indirect_service_enablement_reports_change(remediation):
    units = {"pcscd.service": unit(active=True),
             "pcscd.socket": unit(enabled="enabled", active=True)}
    changed, state, calls = remediation(units, legacy=True)
    assert changed == 1
    assert state == units
    assert calls == [["enable", "pcscd.service"]]


@pytest.mark.parametrize("masked", [False, True])
def test_repairs_socket_and_second_pass_is_stable(remediation, masked):
    units = {"pcscd.service": unit(),
             "pcscd.socket": unit(enabled="disabled", masked=masked)}
    changed, state, calls = remediation(units)
    assert changed == 1
    assert state["pcscd.socket"] == unit(enabled="enabled", active=True)
    assert state["pcscd.service"] == units["pcscd.service"]
    assert ["enable", "pcscd.service"] not in calls
    changed_again, second_state, second_calls = remediation()
    assert changed_again == 0
    assert second_state == state
    assert second_calls == calls


def test_unmasks_service_without_enabling_or_starting_it(remediation):
    units = {"pcscd.service": unit(masked=True),
             "pcscd.socket": unit(enabled="enabled", active=True)}
    changed, state, calls = remediation(units)
    assert changed == 1
    assert state["pcscd.service"] == unit()
    assert calls == [["unmask", "pcscd.service"]]
    assert remediation()[0] == 0


def test_unmasks_both_units_before_starting_socket(remediation):
    units = {"pcscd.service": unit(masked=True),
             "pcscd.socket": unit(enabled="disabled", masked=True)}
    changed, state, calls = remediation(units)
    assert changed == 2
    assert state == {"pcscd.service": unit(),
                     "pcscd.socket": unit(enabled="enabled", active=True)}
    assert calls.index(["unmask", "pcscd.service"]) < calls.index(["start", "pcscd.socket"])
    assert remediation()[0] == 0


def test_service_fallback_without_socket(remediation):
    changed, state, calls = remediation({"pcscd.service": unit(enabled="disabled", masked=True)})
    assert changed == 1
    assert state == {"pcscd.service": unit(enabled="enabled", active=True)}
    assert calls == [["unmask", "pcscd.service"], ["enable", "pcscd.service"],
                     ["start", "pcscd.service"]]
    assert remediation()[0] == 0


@pytest.mark.parametrize("installed,skip", [(False, False), (True, True)])
def test_package_and_service_block_selection_guards(remediation, installed, skip):
    units = {"pcscd.service": unit(masked=True),
             "pcscd.socket": unit(enabled="disabled", masked=True)}
    changed, state, calls = remediation(units, installed=installed, skip=skip)
    assert changed == 0
    assert state == units
    assert calls == []


@pytest.mark.parametrize("socket", [False, True])
def test_check_mode_predicts_repairs_without_changing_units(remediation, socket):
    units = {"pcscd.service": unit(enabled="indirect" if socket else "disabled", masked=True)}
    if socket:
        units["pcscd.socket"] = unit(enabled="disabled", masked=True)
    changed, state, calls = remediation(units, check=True)
    assert changed == (2 if socket else 1)
    assert state == units
    assert calls == []


def test_compliant_check_mode_reports_no_changes(remediation):
    units = {"pcscd.service": unit(), "pcscd.socket": unit(enabled="enabled", active=True)}
    changed, state, calls = remediation(units, check=True)
    assert changed == 0
    assert state == units
    assert calls == []
