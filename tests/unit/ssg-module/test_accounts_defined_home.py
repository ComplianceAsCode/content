"""Native home-account regressions require an explicitly opted-in disposable container."""
import os
import pwd
import re
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

import pytest
import yaml

from ssg.jinja import process_file


ROOT = Path(__file__).resolve().parents[3]
RULE = (ROOT / "linux_os/guide/system/accounts/accounts-session/"
        "accounts_user_interactive_home_directory_defined/ansible/shared.yml")
ANSIBLE = shutil.which("ansible-playbook")
pytestmark = pytest.mark.skipif(ANSIBLE is None, reason="ansible-playbook required")
NATIVE = (sys.platform.startswith("linux") and os.geteuid() == 0
          and os.environ.get("SSG_TEST_DISPOSABLE_CONTAINER") == "1"
          and (Path("/run/.containerenv").exists() or Path("/.dockerenv").exists()))


def render():
    return yaml.safe_load(process_file(str(RULE), {
        "uid_min": 1000, "nobody_uid": 65534,
        "dynamic_uid_min": 61184, "dynamic_uid_max": 65519,
    }))


def execute(tasks, tmp_path, variables=None, check=False, expect_refusal=False):
    play = [{"hosts": "localhost", "connection": "local", "gather_facts": False,
             "vars": dict(variables or {}, ansible_python_interpreter=sys.executable),
             "tasks": tasks}]
    path = tmp_path / "play.yml"
    path.write_text(yaml.safe_dump(play, sort_keys=False))
    config = tmp_path / "ansible.cfg"
    config.write_text("[defaults]\n")
    command = [ANSIBLE, "-i", "localhost,", str(path)]
    if check:
        command.append("--check")
    result = subprocess.run(command, text=True, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, timeout=90,
                            env=dict(os.environ, ANSIBLE_CONFIG=str(config),
                                     ANSIBLE_NOCOLOR="1",
                                     ANSIBLE_LOCAL_TEMP=str(tmp_path / "local"),
                                     ANSIBLE_REMOTE_TEMP=str(tmp_path / "remote")))
    if expect_refusal:
        assert result.returncode != 0, result.stdout
        assert "Existing assignments have been preserved; no users were changed." in result.stdout
    else:
        assert result.returncode == 0, result.stdout
    return int(re.findall(r"changed=(\d+)", result.stdout)[-1])


@pytest.fixture
def native_account():
    if not NATIVE:
        pytest.skip("explicit disposable Linux container opt-in required")
    name = "ssghome_" + uuid.uuid4().hex[:8]
    used_ids = {entry.pw_uid for entry in pwd.getpwall()}
    import grp
    used_ids.update(entry.gr_gid for entry in grp.getgrall())
    number = next(i for i in range(30000, 60000) if i not in used_ids)
    subprocess.run(["groupadd", "-g", str(number), name], check=True)
    try:
        subprocess.run(["useradd", "-u", str(number), "-g", name, "-M", "-s", "/bin/bash", name],
                       check=True)
        yield name
    finally:
        subprocess.run(["userdel", name], check=False, capture_output=True)
        subprocess.run(["groupdel", name], check=False, capture_output=True)


@pytest.mark.parametrize("shape", ["top-level", "hyphenated", "nested", "undefined"])
def test_native_accounts_preserve_contents_and_check_mode(tmp_path, native_account, shape):
    name = native_account
    paths = {"top-level": "/" + name,
             "hyphenated": "/srv-home/" + name,
             "nested": "/srv/team.users/" + name,
             "undefined": ""}
    home = paths[shape]
    sentinel = None
    if home:
        Path(home).mkdir(parents=True)
        sentinel = Path(home) / "keep.txt"
        sentinel.write_text("preserve these contents\n")
    passwd = Path("/etc/passwd")
    entries = [line.split(":") for line in passwd.read_text().splitlines()]
    for entry in entries:
        if entry[0] == name:
            entry[5] = home
    passwd.write_text("\n".join(":".join(entry) for entry in entries) + "\n")
    original_passwd = passwd.read_bytes()
    original_metadata = passwd.stat()
    tasks = render()
    # Use the real getent/user modules, restricting remediation to the owned fixture account.
    user_task = next(t for t in tasks if "ansible.builtin.user" in t)
    user_task["when"].append("item.key == regression_account")
    variables = {"regression_account": name}
    try:
        refuse = shape == "top-level"
        execute(tasks, tmp_path, variables, check=True, expect_refusal=refuse)
        assert pwd.getpwnam(name).pw_dir == home
        changed = execute(tasks, tmp_path, variables, expect_refusal=refuse)
        assert changed == (0 if home else 1)
        assert pwd.getpwnam(name).pw_dir == (home or "/home/" + name)
        if sentinel:
            assert sentinel.read_text() == "preserve these contents\n"
        assert execute(tasks, tmp_path, variables, expect_refusal=refuse) == 0
        if refuse:
            assert passwd.read_bytes() == original_passwd
            current_metadata = passwd.stat()
            assert (current_metadata.st_mode, current_metadata.st_uid, current_metadata.st_gid) == (
                original_metadata.st_mode, original_metadata.st_uid, original_metadata.st_gid)
    finally:
        if home:
            shutil.rmtree(home)
