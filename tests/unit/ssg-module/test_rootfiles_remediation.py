"""Exercise the rendered rootfiles Ansible remediation on temporary files."""

import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys

import pytest
import yaml

import ssg.jinja


RULE_ID = "rootfiles_configured"
RULE_DIR = (Path(__file__).resolve().parents[3] / "linux_os/guide/system/permissions"
            / "files/rootfiles" / RULE_ID)
ROOTFILES = ("bash_logout", "bash_profile", "bashrc", "cshrc", "tcshrc")
EXPECTED_LINES = [
    "C /root/.{0} 600 root root - /usr/share/rootfiles/.{0}".format(name)
    for name in ROOTFILES
]
EXPECTED_CONTENT = "\n".join(EXPECTED_LINES) + "\n"
UNRELATED = (
    "# Keep local configuration in place\n"
    "d /var/tmp/example 0700 root root -\n"
    "C /root/.bashrc-extra 644 root root - /usr/share/rootfiles/.bashrc\n"
    "C /root/profile-copy 600 root root - /usr/share/rootfiles/.bashrc\n"
)


def _redirect_paths(value, directory):
    if isinstance(value, str):
        return value.replace("/etc/tmpfiles.d", str(directory))
    if isinstance(value, list):
        return [_redirect_paths(item, directory) for item in value]
    if isinstance(value, dict):
        return {key: _redirect_paths(item, directory) for key, item in value.items()}
    return value


@pytest.fixture
def remediation(tmp_path):
    executable = shutil.which("ansible-playbook")
    if executable is None:
        pytest.skip("ansible-playbook is needed to exercise the rendered remediation")
    configuration = tmp_path / "tmpfiles.d"
    configuration.mkdir()
    rendered = ssg.jinja.process_file(str(RULE_DIR / "ansible/shared.yml"), {
        "product": "rhel8",
        "rule_id": RULE_ID,
        "rule_title": "Configure rootfiles",
    })
    tasks = _redirect_paths(yaml.safe_load(rendered), configuration)
    # The only file operations in this play target the temporary configuration.
    for task in tasks:
        if "ansible.builtin.find" in task:
            assert task["ansible.builtin.find"]["paths"] == str(configuration) + "/"
        else:
            path = task["ansible.builtin.lineinfile"]["path"]
            assert path in (str(configuration / "rootfiles.conf"), "{{ item.path }}")
    playbook = tmp_path / "playbook.yml"
    playbook.write_text(yaml.safe_dump([{
        "name": "Test rootfiles remediation",
        "hosts": "localhost",
        "gather_facts": False,
        "become": False,
        "vars": {"ansible_python_interpreter": shlex.quote(sys.executable)},
        "tasks": tasks,
    }]))
    ansible_config = tmp_path / "ansible.cfg"
    ansible_config.write_text("[defaults]\nretry_files_enabled = False\n")
    environment = os.environ.copy()
    environment.update({
        "ANSIBLE_CONFIG": str(ansible_config),
        "ANSIBLE_LOCAL_TEMP": str(tmp_path / "controller-tmp"),
        "ANSIBLE_REMOTE_TEMP": str(tmp_path / "module-tmp"),
        "ANSIBLE_NOCOLOR": "1",
        "ANSIBLE_FORCE_COLOR": "0",
        "ANSIBLE_STDOUT_CALLBACK": "default",
    })

    def run():
        result = subprocess.run(
            [executable, "-i", "localhost,", "-c", "local", str(playbook)],
            env=environment, text=True, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, timeout=120, check=False)
        assert result.returncode == 0, result.stdout
        recap = re.search(r"localhost\s+:\s+ok=\d+\s+changed=(\d+)", result.stdout)
        assert recap is not None, result.stdout
        return int(recap.group(1))

    return configuration, run


def _write_configuration(path, content):
    path.write_text(content)
    path.chmod(0o644)


def _assert_converged(configuration, run):
    canonical = configuration / "rootfiles.conf"
    lines = canonical.read_text().splitlines()
    for expected in EXPECTED_LINES:
        assert lines.count(expected) == 1
    assert canonical.stat().st_mode & 0o777 == 0o644
    before = {path.name: path.read_bytes() for path in configuration.iterdir()}
    assert run() == 0
    assert {path.name: path.read_bytes() for path in configuration.iterdir()} == before


def test_compliant_canonical_configuration_is_unchanged(remediation):
    configuration, run = remediation
    content = UNRELATED + EXPECTED_CONTENT
    canonical = configuration / "rootfiles.conf"
    _write_configuration(canonical, content)
    before_mtime = canonical.stat().st_mtime_ns

    assert run() == 0
    assert canonical.read_text() == content
    assert canonical.stat().st_mtime_ns == before_mtime
    _assert_converged(configuration, run)


def test_missing_canonical_configuration_is_created(remediation):
    configuration, run = remediation

    assert run() > 0
    assert (configuration / "rootfiles.conf").read_text() == EXPECTED_CONTENT
    _assert_converged(configuration, run)


def test_incorrect_configuration_is_updated_in_place(remediation):
    configuration, run = remediation
    content = UNRELATED + EXPECTED_CONTENT.replace(" 600 ", " 644 ")
    content = content.replace("- /usr/share/rootfiles/.cshrc", "- /wrong/source")
    _write_configuration(configuration / "rootfiles.conf", content)

    assert run() > 0
    assert (configuration / "rootfiles.conf").read_text() == UNRELATED + EXPECTED_CONTENT
    _assert_converged(configuration, run)


def test_duplicates_and_conflicts_are_removed_without_touching_other_entries(remediation):
    configuration, run = remediation
    duplicates = "\n".join(EXPECTED_LINES + [
        line.replace(" 600 ", " 644 ") for line in EXPECTED_LINES
    ]) + "\n"
    _write_configuration(configuration / "rootfiles.conf", UNRELATED + duplicates)
    _write_configuration(configuration / "other.conf", UNRELATED + duplicates)
    # Only .conf files are active tmpfiles configuration.
    _write_configuration(configuration / "ignored.conf.bak", duplicates)

    assert run() > 0
    assert (configuration / "rootfiles.conf").read_text() == UNRELATED + EXPECTED_CONTENT
    assert (configuration / "other.conf").read_text() == UNRELATED
    assert (configuration / "ignored.conf.bak").read_text() == duplicates
    _assert_converged(configuration, run)


def test_configuration_is_consolidated_when_canonical_file_is_missing(remediation):
    configuration, run = remediation
    _write_configuration(configuration / "other.conf", UNRELATED + EXPECTED_CONTENT)

    assert run() > 0
    assert (configuration / "other.conf").read_text() == UNRELATED
    _assert_converged(configuration, run)
