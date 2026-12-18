import os
import sys

import pytest

sys.path.insert(
    0, os.path.join(os.path.dirname(__file__), "..", "..", "..", "build-scripts")
)
import build_tests as bt  # noqa: E402


def _write(path, contents):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(contents)


def test_local_scenarios_filtered_by_platform_are_counted(tmp_path):
    tests_root = tmp_path / "rule" / "tests"
    _write(str(tests_root / "wrong_value.fail.sh"),
           "# platform = Red Hat Enterprise Linux 9\necho fail\n")
    _write(str(tests_root / "right_value.pass.sh"),
           "# platform = Red Hat Enterprise Linux 9\necho pass\n")
    os.makedirs(str(tests_root / "ocp4"), exist_ok=True)

    counts = bt._process_local_tests(
        "rhel10", {}, tmp_path / "out" / "rule", tests_root)

    assert counts.written == set()
    assert counts.filtered == 2
    assert counts.filtered_fail == 1
    assert counts.skipped_directories == 1


def test_scenario_stats_merge_sums_across_processes():
    first = bt._ScenarioStats()
    first.rendered, first.filtered_templated, first.filtered_local = 3, 2, 1
    first.rules_without_fail_scenario.append("rule_a")
    second = bt._ScenarioStats()
    second.rendered, second.filtered_templated, second.filtered_local = 4, 1, 5
    second.rules_without_fail_scenario.append("rule_b")

    first.merge(second)

    assert first.rendered == 7
    assert first.filtered == 9
    assert first.rules_without_fail_scenario == ["rule_a", "rule_b"]


def test_a_local_scenario_shadowing_a_templated_one_counts_once(tmp_path):
    templated = bt._RuleTestCounts()
    templated.count("correct_value.pass.sh", rendered=True, require_test_file=False)
    local = bt._RuleTestCounts()
    local.count("correct_value.pass.sh", rendered=True)

    written = templated.written | local.written

    assert len(written) == 1
    assert len(templated.written & local.written) == 1


def test_stats_reach_the_queue_when_a_worker_raises(tmp_path):
    import multiprocessing
    queue = multiprocessing.Queue()
    resolved_root = tmp_path / "rhel10" / "rules"
    resolved_root.mkdir(parents=True)

    with pytest.raises(FileNotFoundError):
        bt._process_rules({}, tmp_path / "out", tmp_path / "templates",
                          ["rule_with_no_json"], resolved_root, queue)

    assert queue.get(timeout=10) is not None
