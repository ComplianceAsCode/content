"""Exercise the rendered audit failure-mode remediation against isolated files."""

import importlib.util
import os
from pathlib import Path
import re
import shlex
import stat
import subprocess
import sys

import pytest
import yaml

import ssg.jinja


ROOT = Path(__file__).resolve().parents[3]
AUDIT_RULES = ROOT / "linux_os/guide/auditing/auditd_configure_rules"
pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("ansible") is None, reason="ansible-core is required")


def render_rule(name, product="rhel9"):
    variables = ssg.jinja.load_macros({"product": product, "rule_title": "Audit failure mode"})
    rendered = ssg.jinja.process_file(str(AUDIT_RULES / name / "ansible/shared.yml"), variables)
    rendered = re.sub(r'<sub idref="([^"]+)"\s*/>', r'{{ \1 }}', rendered)
    # XCCDF value declarations are resolved by the play variables below.
    return [task for task in yaml.safe_load(rendered) if isinstance(task, dict)]


def target_files(tmp_path):
    return (tmp_path / "audit/audit.rules", tmp_path / "audit/rules.d/immutable.rules")


def prepare_files(tmp_path, initial):
    (tmp_path / "audit/rules.d").mkdir(parents=True, mode=0o750)
    (tmp_path / "audit").chmod(0o750)
    for path in target_files(tmp_path):
        if initial is not None:
            path.write_text(initial)
            path.chmod(0o600)
    return target_files(tmp_path)


def assert_file_only_tasks(tasks):
    allowed = {"find", "set_fact", "lineinfile", "stat", "slurp", "file"}
    for task in tasks:
        if "block" in task:
            assert_file_only_tasks(task["block"])
        else:
            modules = {key[len("ansible.builtin."):] for key in task
                       if key.startswith("ansible.builtin.")}
            assert modules and modules <= allowed, task


def run_remediation(tmp_path, tasks, value="2", check=False):
    assert_file_only_tasks(tasks)
    # Rewrite only the filesystem root in actual rendered tasks. No audit service
    # is started and no rules are loaded into the running kernel.
    task_text = yaml.safe_dump(tasks).replace("/etc/audit", str(tmp_path / "audit"))
    playbook = [{
        "hosts": "localhost",
        "connection": "local",
        "gather_facts": False,
        "become": False,
        "vars": {"var_audit_failure_mode": value,
                 "ansible_python_interpreter": shlex.quote(sys.executable)},
        "tasks": yaml.safe_load(task_text),
    }]
    path = tmp_path / "playbook.yml"
    path.write_text(yaml.safe_dump(playbook))
    config = tmp_path / "ansible.cfg"
    config.write_text("[defaults]\n")
    env = os.environ.copy()
    env.update({
        "ANSIBLE_NOCOLOR": "1", "ANSIBLE_FORCE_COLOR": "0",
        "ANSIBLE_STDOUT_CALLBACK": "default", "ANSIBLE_CONFIG": str(config),
        "ANSIBLE_LOCAL_TEMP": str(tmp_path / "ansible-local"),
        "ANSIBLE_REMOTE_TEMP": str(tmp_path / "ansible-remote"),
    })
    command = [sys.executable, "-m", "ansible.cli.playbook", "-i", "localhost,", str(path)]
    if check:
        command.append("--check")
    completed = subprocess.run(command, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               universal_newlines=True, timeout=120)
    output = completed.stdout + completed.stderr
    assert completed.returncode == 0, output
    recap = re.search(r"localhost\s+:.*changed=(\d+).*failed=0", output)
    assert recap, output
    return int(recap.group(1))


def assert_failure_mode(tmp_path, value, immutable):
    for path in target_files(tmp_path):
        lines = [line.strip() for line in path.read_text().splitlines()
                 if line.strip() and not line.lstrip().startswith("#")]
        failure_modes = [line for line in lines if re.match(r"-f\s", line)]
        assert failure_modes == ["-f " + value]
        assert ("-e 2" in lines) == immutable
        if immutable:
            assert lines.index("-f " + value) < lines.index("-e 2")
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
        oval = (AUDIT_RULES / "audit_rules_system_shutdown/oval/shared.xml").read_text()
        patterns = re.findall(r'<ind:pattern[^>]*>([^<]+)</ind:pattern>', oval)
        assert len(patterns) == 2  # Both supported audit-loader checks must match.
        for pattern in patterns:
            assert re.findall(pattern, path.read_text(), re.MULTILINE) == [value]


@pytest.mark.parametrize("initial", [
    None,
    "",
    "-f 1\n-e 2\n",
    "-f 2\n-f 2\n-e 2\n",
    "-f 0\n-f 2\n-e 2\n",
    "-e 2\n-f 2\n",
    "-f2\n-e 2\n",
    "-f2\n-f 2\n-e 2\n",
    "  -f 2\n-e 2\n",
], ids=["missing", "empty", "wrong-value", "duplicate", "conflicting", "misordered",
        "compact", "compact-conflicting", "leading-whitespace"])
def test_repairs_only_incorrect_failure_modes(tmp_path, initial):
    paths = prepare_files(tmp_path, initial)
    # Retain unrelated directives and comments when consolidating failure modes.
    if initial is not None:
        for path in paths:
            path.write_text("# Preserve this comment\n-w /preserved -p wa -k preserved\n" + initial)
    other = tmp_path / "audit/rules.d/99-other.rules"
    other.write_text("-f1\n-f 1\n# -f 0 is a comment\n-w /other -p wa -k other\n")
    tasks = render_rule("audit_rules_system_shutdown")

    assert run_remediation(tmp_path, tasks) > 0
    assert_failure_mode(tmp_path, "2", immutable=initial is not None and "-e 2" in initial)
    assert other.read_text() == "# -f 0 is a comment\n-w /other -p wa -k other\n"
    if initial is not None:
        for path in paths:
            assert "# Preserve this comment\n-w /preserved -p wa -k preserved\n" in path.read_text()
    assert run_remediation(tmp_path, tasks) == 0


@pytest.mark.parametrize("product,value", [("rhel8", "0"), ("rhel9", "1"), ("rhel10", "2")])
def test_combined_immutability_and_selected_failure_mode(tmp_path, product, value):
    previous_value = str((int(value) + 1) % 3)
    prepare_files(tmp_path, "-e 2\n-f " + previous_value + "\n")
    tasks = render_rule("audit_rules_immutable", product) + render_rule("audit_rules_system_shutdown", product)
    assert run_remediation(tmp_path, tasks, value=value) > 0
    assert_failure_mode(tmp_path, value, immutable=True)
    for path in target_files(tmp_path):
        assert path.read_text().endswith("-e 2\n")
    assert run_remediation(tmp_path, tasks, value=value) == 0


def test_correct_files_keep_content_and_enforce_permissions(tmp_path):
    initial = "# -f 0 is only a comment\n-f 2 \t\n-e 2\n# trailing comment\n"
    paths = prepare_files(tmp_path, initial)
    tasks = render_rule("audit_rules_system_shutdown")
    assert run_remediation(tmp_path, tasks) == 0
    for path in paths:
        assert path.read_text() == initial
        path.chmod(0o644)
    assert run_remediation(tmp_path, tasks) == 1
    for path in paths:
        assert path.read_text() == initial
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert run_remediation(tmp_path, tasks) == 0


def test_repair_does_not_rewrite_the_other_correct_target(tmp_path):
    correct, incorrect = prepare_files(tmp_path, "-f 2\n-e 2\n")
    original_stat = correct.stat()
    incorrect.write_text("-f 1\n-e 2\n")
    tasks = render_rule("audit_rules_system_shutdown")
    assert run_remediation(tmp_path, tasks) > 0
    assert correct.stat().st_ino == original_stat.st_ino
    assert correct.stat().st_mtime_ns == original_stat.st_mtime_ns
    assert_failure_mode(tmp_path, "2", immutable=True)
    assert run_remediation(tmp_path, tasks) == 0


@pytest.mark.parametrize("initial", [None, "-e 2\n-f 1\n-f 2\n"])
def test_check_mode_does_not_modify_files(tmp_path, initial):
    prepare_files(tmp_path, initial)
    tasks = render_rule("audit_rules_system_shutdown")
    before = {path: path.read_bytes() for path in (tmp_path / "audit").rglob("*.rules")}
    assert run_remediation(tmp_path, tasks, check=True) > 0
    assert {path: path.read_bytes() for path in (tmp_path / "audit").rglob("*.rules")} == before
    assert run_remediation(tmp_path, tasks) > 0
    assert run_remediation(tmp_path, tasks, check=True) == 0


def test_disabled_controls_leave_their_configuration_alone(tmp_path):
    paths = prepare_files(tmp_path, "-f 1\n")
    failure = render_rule("audit_rules_system_shutdown")
    immutable = render_rule("audit_rules_immutable")
    tasks = [{"name": "Disabled failure-mode control", "block": failure, "when": False}]
    assert run_remediation(tmp_path, tasks) == 0
    assert all(path.read_text() == "-f 1\n" for path in paths)
    tasks = [{"name": "Disabled immutability control", "block": immutable, "when": False}] + failure
    assert run_remediation(tmp_path, tasks) > 0
    assert_failure_mode(tmp_path, "2", immutable=False)
    assert run_remediation(tmp_path, tasks) == 0


def test_compact_immutable_marker_remains_after_failure_mode(tmp_path):
    paths = prepare_files(tmp_path, "-e2\n-f 2\n")
    tasks = render_rule("audit_rules_system_shutdown")
    assert run_remediation(tmp_path, tasks) > 0
    assert all(path.read_text() == "-f 2\n-e2\n" for path in paths)
    assert run_remediation(tmp_path, tasks) == 0


def test_reinclusion_refreshes_correctness_after_value_and_file_changes(tmp_path):
    prepare_files(tmp_path, "-f 2\n-e 2\n")
    failure = render_rule("audit_rules_system_shutdown")
    tasks = failure + [
        {"name": "Select a different failure mode", "ansible.builtin.set_fact": {"var_audit_failure_mode": "1"}},
        {"name": "Remove one previously correct target", "ansible.builtin.file": {
            "path": "/etc/audit/rules.d/immutable.rules", "state": "absent"}},
    ] + failure
    assert run_remediation(tmp_path, tasks) > 0
    first, second = target_files(tmp_path)
    assert first.read_text() == "-f 1\n-e 2\n"
    assert second.read_text() == "-f 1\n"
    assert run_remediation(tmp_path, failure, value="1") == 0


@pytest.mark.parametrize("marker", [
    "-e2 # Preserve immutable note", "-e 2 # Preserve immutable note", "-e2\r", "-e 2\r",
])
def test_failure_mode_precedes_inline_commented_immutable_marker(tmp_path, marker):
    paths = prepare_files(tmp_path, marker + "\n-f 2\n")
    tasks = render_rule("audit_rules_system_shutdown")
    before = {path: path.read_bytes() for path in paths}
    predicted = run_remediation(tmp_path, tasks, check=True)
    assert {path: path.read_bytes() for path in paths} == before
    changed = run_remediation(tmp_path, tasks)
    for path in paths:
        assert path.read_text().splitlines() == ["-f 2", marker.rstrip("\r")]
        assert marker.encode() in path.read_bytes()
    assert predicted > 0 and changed > 0
    assert run_remediation(tmp_path, tasks) == 0
    assert run_remediation(tmp_path, tasks, check=True) == 0
