"""Exercise SSH metadata remediation with stub and isolated real RPM databases."""

import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import textwrap

import pytest
import yaml

import ssg.jinja


RULE_DIR = (Path(__file__).resolve().parents[3] / "linux_os/guide/services/ssh"
            / "file_permissions_sshd_config_not_modified")
PACKAGES = ("openssh-server",)


def run_remediation(tmp_path, rpm, check=False, succeeds=True, failure_task=None):
    executable = shutil.which("ansible-playbook")
    if executable is None:
        pytest.skip("ansible-playbook is required for rendered remediation tests")
    tasks = yaml.safe_load(ssg.jinja.process_file(str(RULE_DIR / "ansible/shared.yml"), {
        "product": "rhel10", "rule_title": "Verify SSH metadata",
    }))
    for task in tasks:
        # Never allow the test to operate on the controller's RPM database.
        command = task["ansible.builtin.command"]
        argv = shlex.split(command) if isinstance(command, str) else command["argv"]
        assert argv[0] == "rpm"
        argv[0] = str(rpm)
        task["ansible.builtin.command"] = {"argv": argv}
    playbook = tmp_path / "playbook.yml"
    playbook.write_text(yaml.safe_dump([{
        "hosts": "localhost", "connection": "local", "gather_facts": False,
        "become": False,
        "vars": {"ansible_python_interpreter": shlex.quote(sys.executable)},
        "tasks": tasks,
    }], sort_keys=False))
    config = tmp_path / "ansible.cfg"
    config.write_text("[defaults]\n")
    environment = dict(os.environ, ANSIBLE_CONFIG=str(config), ANSIBLE_NOCOLOR="1",
                       ANSIBLE_FORCE_COLOR="0", ANSIBLE_STDOUT_CALLBACK="default",
                       ANSIBLE_LOCAL_TEMP=str(tmp_path / "controller-tmp"),
                       ANSIBLE_REMOTE_TEMP=str(tmp_path / "module-tmp"))
    command = [executable, "-i", "localhost,", str(playbook)]
    if check:
        command.append("--check")
    result = subprocess.run(command, env=environment, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, universal_newlines=True, timeout=120)
    assert (result.returncode == 0) == succeeds, result.stdout
    if failure_task is not None:
        assert failure_task in result.stdout, result.stdout
    recap = re.search(r"localhost\s+: ok=\d+\s+changed=(\d+)", result.stdout)
    assert recap is not None, result.stdout
    return int(recap.group(1))


def executable_script(path, source):
    # Resolve virtualenv symlinks to avoid spaces in the shebang interpreter path.
    path.write_text("#!{}\n".format(Path(sys.executable).resolve()) + textwrap.dedent(source))
    path.chmod(0o755)
    return path


@pytest.fixture
def stub_rpm(tmp_path):
    state = tmp_path / "rpm-state.json"
    state.write_text(json.dumps({"calls": [], **{
        name: {"flags": "........."} for name in PACKAGES
    }}))
    script = executable_script(tmp_path / "rpm", '''
        import json
        from pathlib import Path
        import sys

        path = Path(__file__).with_name("rpm-state.json")
        state = json.loads(path.read_text())
        args = sys.argv[1:]
        package = state[args[-1]]
        state["calls"].append(args)
        status, output, error = 0, "", ""
        if args[0] == "--verify":
            if "verification" in package:
                status, output, error = package["verification"]
            else:
                flags = list(package["flags"])
                disabled = {"--nosize": 0, "--nofiledigest": 2, "--nordev": 3,
                            "--nolinkto": 4, "--nouser": 5, "--nogroup": 6,
                            "--nomtime": 7, "--nocaps": 8, "--nomode": 1}
                for option, position in disabled.items():
                    if option in args:
                        flags[position] = "."
                if any(flag != "." for flag in flags):
                    status = 1
                    output = "".join(flags) + "  c /etc/sshd-test\\n"
        elif args[0] in ("--setugids", "--setperms"):
            if package.get("repair_fails"):
                status, error = 2, "RPM restoration failed\\n"
            else:
                flags = list(package["flags"])
                if args[0] == "--setugids":
                    flags[5:7] = [".", "."]
                    if package.get("special_bits"):
                        flags[1] = "M"
                else:
                    flags[1] = "M" if package.get("persistent_mode") else "."
                package["flags"] = "".join(flags)
        else:
            status, error = 2, "Unexpected command\\n"
        path.write_text(json.dumps(state))
        sys.stdout.write(output)
        sys.stderr.write(error)
        sys.exit(status)
    ''')
    return script, state


def update_package(state, name, **values):
    data = json.loads(state.read_text())
    data[name].update(values)
    state.write_text(json.dumps(data))


def repair_calls(state):
    return [call for call in json.loads(state.read_text())["calls"] if call[0] != "--verify"]


def test_compliant_packages_are_unchanged(tmp_path, stub_rpm):
    rpm, state = stub_rpm
    assert run_remediation(tmp_path, rpm) == 0
    assert run_remediation(tmp_path, rpm) == 0
    assert repair_calls(state) == []


@pytest.mark.parametrize("package", PACKAGES)
@pytest.mark.parametrize("flags,commands", [
    (".M.......", ["--setperms"]),
    (".....U...", ["--setugids", "--setperms"]),
    ("......G..", ["--setugids", "--setperms"]),
    (".M...UG..", ["--setugids", "--setperms"]),
])
def test_drifting_metadata_is_repaired(tmp_path, stub_rpm, package, flags, commands):
    rpm, state = stub_rpm
    update_package(state, package, flags=flags, special_bits=True)
    assert run_remediation(tmp_path, rpm) == len(commands)
    assert repair_calls(state) == [[command, package] for command in commands]
    assert json.loads(state.read_text())[package]["flags"] == "........."
    assert run_remediation(tmp_path, rpm) == 0
    assert len(repair_calls(state)) == len(commands)


def test_content_only_drift_does_not_trigger_repairs(tmp_path, stub_rpm):
    rpm, state = stub_rpm
    for package in PACKAGES:
        update_package(state, package, flags="S.5....T.")
    assert run_remediation(tmp_path, rpm) == 0
    assert run_remediation(tmp_path, rpm) == 0
    assert repair_calls(state) == []
    assert json.loads(state.read_text())["openssh-server"]["flags"] == "S.5....T."


@pytest.mark.parametrize("verification", [
    (2, "", "RPM database error\n"),
    (1, "", "Permission denied\n"),
    (1, "", ""),
    (1, "missing   c /etc/ssh/sshd_config\n", ""),
    (1, "package openssh-server is not installed\n", ""),
    (1, ".?.......  c /etc/ssh/sshd_config\n", ""),
])
def test_verification_errors_are_not_treated_as_repairable_drift(tmp_path, stub_rpm, verification):
    rpm, state = stub_rpm
    update_package(state, "openssh-server", verification=verification)
    run_remediation(tmp_path, rpm, succeeds=False)
    assert repair_calls(state) == []


def test_repair_failure_is_reported(tmp_path, stub_rpm):
    rpm, state = stub_rpm
    update_package(state, "openssh-server", flags=".M.......", repair_fails=True)
    run_remediation(tmp_path, rpm, succeeds=False)
    assert json.loads(state.read_text())["openssh-server"]["flags"] == ".M......."


def test_persistent_metadata_drift_is_reported(tmp_path, stub_rpm):
    rpm, state = stub_rpm
    update_package(state, "openssh-server", flags=".M.......", persistent_mode=True)
    run_remediation(tmp_path, rpm, succeeds=False,
                    failure_task="Confirm ownership and permissions of OpenSSH server package")
    assert json.loads(state.read_text())["openssh-server"]["flags"] == ".M......."


def test_check_mode_only_verifies_metadata(tmp_path, stub_rpm):
    rpm, state = stub_rpm
    update_package(state, "openssh-server", flags=".M...UG..")
    run_remediation(tmp_path, rpm, check=True)
    data = json.loads(state.read_text())
    assert [call[-1] for call in data["calls"]] == list(PACKAGES)
    assert repair_calls(state) == []
    assert data["openssh-server"]["flags"] == ".M...UG.."


def checked(command):
    result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            universal_newlines=True, timeout=120)
    assert result.returncode == 0, result.stdout
    return result.stdout


@pytest.fixture(scope="module")
def rpm_packages(tmp_path_factory):
    if (sys.platform != "linux" or os.geteuid() != 0 or
            not shutil.which("rpmbuild") or not shutil.which("rpm")):
        pytest.skip("isolated real-RPM tests require Linux root, rpm and rpmbuild")
    top = tmp_path_factory.mktemp("sshd-test-rpms")
    spec = top / "openssh-server.spec"
    spec.write_text("""Name: openssh-server
Version: 1
Release: 1
Summary: Isolated SSH metadata regression fixture
License: MIT
BuildArch: noarch

%description
Only installed in a temporary RPM root for metadata tests.

%install
mkdir -p %{buildroot}/etc/ssh/sshd_config.d %{buildroot}/usr/sbin
printf 'PermitRootLogin no\\n' > %{buildroot}/etc/ssh/sshd_config
printf 'fixture\\n' > %{buildroot}/usr/sbin/sshd
printf 'ghost fixture\\n' > %{buildroot}/etc/ssh/ssh_host_fixture_key

%files
%config(noreplace) %attr(0600,root,root) /etc/ssh/sshd_config
%dir %attr(0755,root,root) /etc/ssh/sshd_config.d
%attr(2755,root,root) /usr/sbin/sshd
%ghost %attr(0600,root,root) /etc/ssh/ssh_host_fixture_key

%verifyscript
exit 23
""")
    checked(["rpmbuild", "-bb", "--define", "_topdir " + str(top), str(spec)])
    return sorted((top / "RPMS/noarch").glob("*.rpm"))


def install_rpm_runtime(root):
    # RPM 4.x restoration aliases pipe commands to a shell that does not honor
    # --root. Put the whole RPM process and its children inside a real chroot.
    # This also makes the tests safe to run outside a disposable container.
    programs = [shutil.which(name) for name in
                ("rpm", "sh", "chmod", "chown", "chgrp", "grep", "sed")]
    if not all(programs):
        pytest.skip("real-RPM tests require the RPM restoration shell utilities")
    files = set()
    pending = programs + ["/bin/sh"]
    while pending:
        program = pending.pop()
        if program in files:
            continue
        files.add(program)
        with open(program, "rb") as executable:
            header = executable.read(256)
        if header.startswith(b"#!"):
            # Minimal EL images use coreutils scripts with a binary interpreter.
            pending.append(header.splitlines()[0][2:].decode().split()[0])
        else:
            result = subprocess.run(["ldd", program], stdout=subprocess.PIPE,
                                    stderr=subprocess.STDOUT, universal_newlines=True)
            assert result.returncode == 0 or "not a dynamic executable" in result.stdout
            files.update(re.findall(r"/[^\s()]+", result.stdout))
    for filename in files:
        target = root / filename.lstrip("/")
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(filename, str(target))
    shutil.copytree("/usr/lib/rpm", str(root / "usr/lib/rpm"))
    (root / "etc/nsswitch.conf").write_text("passwd: files\ngroup: files\n")
    (root / "dev").mkdir()
    (root / "dev/null").touch(mode=0o666)


@pytest.fixture
def real_rpm(tmp_path, rpm_packages):
    root = tmp_path / "rpm-root"
    (root / "etc").mkdir(parents=True)
    (root / "etc/passwd").write_text(
        "root:x:0:0:root:/root:/bin/sh\nrpmtest:x:1234:1234::/:/bin/sh\n")
    (root / "etc/group").write_text("root:x:0:\nrpmtest:x:1234:\n")
    checked(["rpm", "--root", str(root), "--initdb"])
    checked(["rpm", "--root", str(root), "-i", "--nodeps", "--noscripts"] +
            [str(package) for package in rpm_packages])
    install_rpm_runtime(root)
    rpm = executable_script(tmp_path / "rpm", """
        import os
        import sys
        os.chroot({root!r})
        os.chdir("/")
        os.execv({rpm!r}, [{rpm!r}] + sys.argv[1:])
    """.format(rpm=shutil.which("rpm"), root=str(root)))
    return rpm, root


def metadata(root):
    return {name: (path.read_bytes() if path.is_file() else None,
                   path.stat().st_uid, path.stat().st_gid,
                   path.stat().st_mode, path.stat().st_mtime_ns)
            for name in ("etc/ssh/sshd_config.d", "usr/sbin/sshd", "etc/ssh/sshd_config")
            for path in [root / name] if path.exists()}


def test_real_rpm_compliant_metadata_is_unchanged(tmp_path, real_rpm):
    rpm, root = real_rpm
    before = metadata(root)
    verify_script = checked([str(rpm), "-q", "--qf", "%{VERIFYSCRIPT}", "openssh-server"])
    assert verify_script.strip() == "exit 23"
    assert run_remediation(tmp_path, rpm) == 0
    assert run_remediation(tmp_path, rpm) == 0
    assert metadata(root) == before


def test_real_rpm_modes_are_repaired_once(tmp_path, real_rpm):
    rpm, root = real_rpm
    for path in (root / "etc/ssh/sshd_config.d", root / "etc/ssh/sshd_config"):
        path.chmod(0o777)
    assert run_remediation(tmp_path, rpm) == 1
    assert (root / "etc/ssh/sshd_config.d").stat().st_mode & 0o7777 == 0o755
    assert (root / "etc/ssh/sshd_config").stat().st_mode & 0o7777 == 0o600
    assert run_remediation(tmp_path, rpm) == 0


@pytest.mark.parametrize("uid,gid", [(1234, 0), (0, 1234), (1234, 1234)])
def test_real_rpm_ownership_repair_preserves_special_mode_bits(tmp_path, real_rpm, uid, gid):
    rpm, root = real_rpm
    binary = root / "usr/sbin/sshd"
    os.chown(str(binary), uid, gid)
    # Start with correct special bits; a subsequent ownership repair can clear them.
    binary.chmod(0o2755)
    assert run_remediation(tmp_path, rpm) == 2
    assert binary.stat().st_uid == binary.stat().st_gid == 0
    assert binary.stat().st_mode & 0o7777 == 0o2755
    assert run_remediation(tmp_path, rpm) == 0


def test_real_rpm_content_only_drift_is_preserved(tmp_path, real_rpm):
    rpm, root = real_rpm
    config = root / "etc/ssh/sshd_config"
    config.write_text("Local SSH configuration with a different size\n")
    os.utime(str(config), (1, 1))
    before = metadata(root)
    assert run_remediation(tmp_path, rpm) == 0
    assert run_remediation(tmp_path, rpm) == 0
    assert metadata(root) == before


def test_real_rpm_missing_file_fails(tmp_path, real_rpm):
    rpm, root = real_rpm
    (root / "etc/ssh/sshd_config").unlink()
    before = metadata(root)
    run_remediation(tmp_path, rpm, succeeds=False)
    assert metadata(root) == before


def test_real_rpm_missing_package_fails(tmp_path, real_rpm):
    rpm, root = real_rpm
    checked([str(rpm), "--erase", "--nodeps", "--noscripts", "openssh-server"])
    before = metadata(root)
    run_remediation(tmp_path, rpm, succeeds=False)
    assert metadata(root) == before


@pytest.mark.parametrize("relative_path", ["etc/ssh/sshd_config", "etc/ssh/sshd_config.d"])
def test_real_rpm_file_type_mismatch_is_reported(tmp_path, real_rpm, relative_path):
    rpm, root = real_rpm
    config = root / relative_path
    was_directory = config.is_dir()
    if was_directory:
        config.rmdir()
        config.write_text("Wrong file type\n")
        config.chmod(0o755)
    else:
        config.unlink()
        config.mkdir(mode=0o600)
    # RPM versions differ in whether restoration itself rejects a wrong type
    # or leaves it for the final verification. Either must remain a failure.
    run_remediation(tmp_path, rpm, succeeds=False,
                    failure_task="Restore permissions of openssh-server files")
    assert config.is_dir() != was_directory


def test_real_rpm_check_mode_does_not_repair_metadata(tmp_path, real_rpm):
    rpm, root = real_rpm
    binary = root / "usr/sbin/sshd"
    os.chown(str(binary), 1234, 1234)
    (root / "etc/ssh/sshd_config").chmod(0o777)
    before = metadata(root)
    run_remediation(tmp_path, rpm, check=True)
    assert metadata(root) == before


@pytest.mark.parametrize("repair", [False, True])
def test_real_rpm_missing_ghost_file_is_ignored(tmp_path, real_rpm, repair):
    rpm, root = real_rpm
    ghost = root / "etc/ssh/ssh_host_fixture_key"
    assert not ghost.exists()
    if repair:
        os.chown(str(root / "etc/ssh/sshd_config"), 1234, 1234)
        (root / "etc/ssh/sshd_config.d").chmod(0o777)
    assert run_remediation(tmp_path, rpm) == (2 if repair else 0)
    assert not ghost.exists()
    assert run_remediation(tmp_path, rpm) == 0
