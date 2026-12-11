"""Exercise home-preservation guards without modifying real user accounts."""

import copy
import importlib.util
import os
from pathlib import Path
import subprocess
import sys

import pytest
import yaml

from ssg.jinja import process_file


ROOT = Path(__file__).resolve().parents[3]
RULE = ROOT / "linux_os/guide/system/accounts/accounts-session/accounts_user_interactive_home_directory_defined"
pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("ansible") is None, reason="ansible-core is required")


@pytest.fixture(scope="module")
def rendered_tasks():
    context = {"product": "rhel10", "rule_title": "Home assignment",
               "uid_min": 1000, "nobody_uid": 65534,
               "dynamic_uid_min": 61184, "dynamic_uid_max": 65519}
    tasks = yaml.safe_load(process_file(str(RULE / "ansible/shared.yml"), context))
    # Supply fixture passwd facts instead of reading the host. Keep every guard,
    # loop and condition, substituting only the mutating user operation.
    tasks = copy.deepcopy(tasks[2:])
    operation = tasks[-1].pop("ansible.builtin.user")
    assert operation == {"name": "{{ item.key }}", "home": "/home/{{ item.key }}",
                         "create_home": False}
    tasks[-1]["ansible.builtin.debug"] = {"msg": "HOME_ASSIGNMENT {{ item.key }}"}
    tasks[-1]["changed_when"] = True
    return tasks


def run_case(tmp_path, rendered_tasks, homes, disabled=False, check=False, shell="/bin/bash",
             uid=2001, gid=2001):
    users = [{"key": "fixture_{}".format(i),
              "value": ["x", str(uid), str(gid), "Fixture", home, shell]}
             for i, home in enumerate(homes)]
    playbook = [{"hosts": "localhost", "connection": "local", "gather_facts": False,
                 "become": False, "vars": {"local_users": users},
                 "tasks": [{"block": rendered_tasks, "when": not disabled}]}]
    path = tmp_path / "playbook.yml"
    path.write_text(yaml.safe_dump(playbook))
    config = tmp_path / "ansible.cfg"
    config.write_text("[defaults]\n")
    env = dict(os.environ, ANSIBLE_CONFIG=str(config), ANSIBLE_NOCOLOR="1",
               ANSIBLE_FORCE_COLOR="0", ANSIBLE_STDOUT_CALLBACK="default",
               ANSIBLE_LOCAL_TEMP=str(tmp_path / "local"),
               ANSIBLE_REMOTE_TEMP=str(tmp_path / "remote"))
    command = [sys.executable, "-m", "ansible.cli.playbook", "-i", "localhost,", str(path)]
    if check:
        command.append("--check")
    return subprocess.run(command, env=env, capture_output=True, text=True, timeout=60)


@pytest.mark.parametrize("home", ["/home/example", "/srv-home/custom", "/remote/users/example"])
def test_valid_existing_assignments_are_preserved(tmp_path, rendered_tasks, home):
    result = run_case(tmp_path, rendered_tasks, [home])
    assert result.returncode == 0, result.stdout + result.stderr
    assert "HOME_ASSIGNMENT" not in result.stdout


@pytest.mark.parametrize("check", [False, True])
def test_only_empty_assignment_reaches_user_operation(tmp_path, rendered_tasks, check):
    result = run_case(tmp_path, rendered_tasks, ["", "/srv-home/custom"], check=check)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "HOME_ASSIGNMENT fixture_0" in result.stdout
    assert "HOME_ASSIGNMENT fixture_1" not in result.stdout


@pytest.mark.parametrize("home", ["/", "/tmp", "/users", "relative/path"])
@pytest.mark.parametrize("check", [False, True])
def test_invalid_existing_assignment_blocks_all_user_changes(
        tmp_path, rendered_tasks, home, check):
    result = run_case(tmp_path, rendered_tasks, ["", home], check=check)
    assert result.returncode != 0
    assert "Existing assignments have been preserved" in result.stdout
    assert "HOME_ASSIGNMENT" not in result.stdout


def test_disabled_control_leaves_invalid_assignment_alone(tmp_path, rendered_tasks):
    result = run_case(tmp_path, rendered_tasks, ["/"], disabled=True)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "HOME_ASSIGNMENT" not in result.stdout


@pytest.mark.parametrize("shell", ["/sbin/nologin", "/usr/sbin/nologin", "/bin/false", "/usr/bin/false"])
def test_guard_does_not_reject_noninteractive_accounts(tmp_path, rendered_tasks, shell):
    result = run_case(tmp_path, rendered_tasks, ["/"], shell=shell)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "HOME_ASSIGNMENT" not in result.stdout


def test_guard_checks_interactive_uid_with_system_gid(tmp_path, rendered_tasks):
    result = run_case(tmp_path, rendered_tasks, ["/"], uid=2001, gid=500)
    assert result.returncode != 0
    assert "Existing assignments have been preserved" in result.stdout
    assert "HOME_ASSIGNMENT" not in result.stdout


def test_guard_skips_system_uid_with_interactive_gid(tmp_path, rendered_tasks):
    result = run_case(tmp_path, rendered_tasks, ["/"], uid=500, gid=2001)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "HOME_ASSIGNMENT" not in result.stdout
