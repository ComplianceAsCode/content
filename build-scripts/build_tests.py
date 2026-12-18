#!/usr/bin/env python3

import argparse
import json
import logging
import os
import pathlib
import sys
from typing import TypeVar, Generator, Set, Dict
import multiprocessing

import ssg.constants
import ssg.environment
import ssg.jinja
import ssg.utils
import ssg.yaml
import ssg.templates

SSG_ROOT = str(pathlib.Path(__file__).resolve().parent.parent.absolute())
JOB_COUNT = multiprocessing.cpu_count()
T = TypeVar("T")
TESTS_CONFIG_NAME = "test_config.yml"


class _RuleTestCounts:
    """Test scenarios rendered and filtered for a single rule.

    Rendered scenarios are kept as the set of file names written, not as a
    count. A local scenario may share its name with a templated one and
    overwrite it, which is allowed; the set makes that pair one output file
    rather than two.
    """

    def __init__(self) -> None:
        self.written = set()
        self.filtered = 0
        self.filtered_fail = 0
        self.skipped_directories = 0

    def count(self, filename: str, rendered: bool, require_test_file: bool = True) -> None:
        if require_test_file and not _is_test_file(filename):
            return
        if rendered:
            self.written.add(filename)
        else:
            self.filtered += 1
            self.filtered_fail += int(filename.endswith(".fail.sh"))


class _ScenarioStats:
    """Scenario counts aggregated across all rules of one product."""

    def __init__(self) -> None:
        self.rendered = 0
        self.filtered_templated = 0
        self.filtered_local = 0
        self.shadowed = 0
        self.skipped_directories = 0
        self.rules_without_fail_scenario = []

    @property
    def filtered(self) -> int:
        return self.filtered_templated + self.filtered_local

    def merge(self, other: "_ScenarioStats") -> None:
        self.rendered += other.rendered
        self.filtered_templated += other.filtered_templated
        self.filtered_local += other.filtered_local
        self.shadowed += other.shadowed
        self.skipped_directories += other.skipped_directories
        self.rules_without_fail_scenario.extend(other.rules_without_fail_scenario)


def _create_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Converts built content tests to be rendered.")
    parser.add_argument("--build-config-yaml", required=True, type=str,
                        help="YAML file with information about the build configuration. "
                             "e.g.: ~/scap-security-guide/build/build_config.yml")
    parser.add_argument("--product-yaml", required=True, type=str,
                        help="YAML file with information about the product we are building. "
                             "e.g.: ~/scap-security-guide/build/rhel10/product.yml")
    parser.add_argument("--output", required=True, type=str,
                        help="Output path"
                             "e.g.:  ~/scap-security-guide/build/rhel10/tests")
    parser.add_argument("--resolved-rules-dir", required=True, type=str,
                        help="Directory with <rule-id>.yml resolved rule YAMLs "
                             "e.g.: ~/scap-security-guide/build/rhel10/rules")
    parser.add_argument("--log-level", action="store", type=str, default="ERROR",
                        choices=["ERROR", "WARNING", "INFO", "DEBUG", "TRACE"],
                        help="What level to log at. Defaults to ERROR.")
    parser.add_argument("--root", default=SSG_ROOT,
                        help=f"Path to the project. Defaults to {SSG_ROOT}")
    parser.add_argument("--jobs", "-j", type=int, default=JOB_COUNT,
                        help=f"Number of cores to use. Defaults to {JOB_COUNT} on this system.")
    return parser


def _write_path(file_contents: str, output_path: os.PathLike) -> None:
    with open(output_path, "w") as file:
        file.write(file_contents.replace('&amp;', '&'))
        file.write("\n")


def _is_test_file(filename: str) -> bool:
    return filename.endswith(('.pass.sh', '.fail.sh', '.notapplicable.sh'))


def _get_deny_templated_scenarios(test_config_path: pathlib.Path) -> Set[str]:
    if test_config_path.exists():
        test_config = ssg.yaml.open_raw(str(test_config_path.absolute()))
        deny_templated_scenarios = test_config.get('deny_templated_scenarios', set())
        return deny_templated_scenarios
    return set()


def _process_shared_file(env_yaml: dict, file: pathlib.Path, shared_output_path: pathlib.Path) \
        -> None:
    file_contents = ssg.jinja.process_file(str(file.absolute()), env_yaml)
    shared_script_path = shared_output_path / file.name
    _write_path(file_contents, shared_script_path)


def _copy_and_process_shared(env_yaml: dict, output_path: pathlib.Path, root_path: pathlib.Path) \
        -> None:
    tests_shared_root = root_path / "tests" / "shared"
    shared_output_path = output_path / "shared"
    shared_output_path.mkdir(parents=True, exist_ok=True)
    for file in tests_shared_root.iterdir():  # type: pathlib.Path
        # We only support one level deep, this avoids recursive functions
        if file.is_dir():
            for sub_file in file.iterdir():
                shared_output_path_sub = shared_output_path / file.name
                shared_output_path_sub.mkdir(parents=True, exist_ok=True)
                _process_shared_file(env_yaml, sub_file, shared_output_path_sub)
        else:
            _process_shared_file(env_yaml, file, shared_output_path)


def _get_platform_from_file_contents(file_contents: str) -> str:
    # Some tests don't have an explict platform assume always applicable
    platform = "multi_platform_all"
    for line in file_contents.split("\n"):
        if line.startswith('# platform'):
            platform_parts = line.split('=')
            if len(platform_parts) == 2:
                platform = platform_parts[1]
                break
    return platform.strip()


def _process_local_tests(product: str, env_yaml: dict, rule_output_path: pathlib.Path,
                         rule_tests_root: pathlib.Path) -> "_RuleTestCounts":
    logger = logging.getLogger()
    counts = _RuleTestCounts()
    for test in rule_tests_root.iterdir():  # type: pathlib.Path
        if test.is_dir():
            counts.skipped_directories += 1
            logger.debug("Skipping directory %s in rule %s", test.name,
                         rule_output_path.name)
            continue
        if not _is_test_file(test.name):
            file_contents = ssg.jinja.process_file(str(test.absolute()),
                                                   env_yaml)
            output_file = rule_output_path / test.name
            rule_output_path.mkdir(parents=True, exist_ok=True)
            _write_path(file_contents, output_file)
        file_contents = test.read_text()
        platform = _get_platform_from_file_contents(file_contents)
        if ssg.utils.is_applicable_for_product(platform, product):
            content = ssg.jinja.process_file(str(test.absolute()), env_yaml)
            rule_output_path.mkdir(parents=True, exist_ok=True)
            _write_path(content, rule_output_path / test.name)
            counts.count(test.name, rendered=True)
        else:
            counts.count(test.name, rendered=False)
            logger.debug("Skipping scenario %s for rule %s as it is not applicable to %s",
                         test.name, rule_output_path.name, product)
    return counts


def _get_test_dir_config(rule_path: pathlib.Path) -> Dict:
    test_config = dict()
    rule_root = rule_path.parent
    tests_dir = rule_root / "tests"
    test_config_path = tests_dir / TESTS_CONFIG_NAME
    if test_config_path.exists():
        test_config = ssg.yaml.open_raw(test_config_path)
    return test_config


def _process_templated_tests(env_yaml: Dict, rendered_rule_obj: Dict, templates_root: pathlib.Path,
                             rule_output_path: pathlib.Path) -> "_RuleTestCounts":
    logger = logging.getLogger()
    counts = _RuleTestCounts()
    rule_path = pathlib.Path(rendered_rule_obj['definition_location'])
    product = rule_output_path.parent.parent.name
    rule_id = rule_path.parent.name
    if "name" not in rendered_rule_obj["template"]:
        raise ValueError(f"Invalid template config on rule {rule_id}")
    template_name = rendered_rule_obj["template"]["name"]
    template_root = templates_root / template_name
    template_tests_root = template_root / "tests"

    if not template_tests_root.exists():
        logger.debug("Template %s doesn't have tests. Skipping for rule %s.",
                     template_name, rule_id)
        return counts
    test_config = _get_test_dir_config(rule_path)
    all_templated_tests = set(x.name for x in template_tests_root.iterdir())
    templated_tests = ssg.utils.select_templated_tests(test_config, all_templated_tests)
    for test_name in templated_tests:  # type: str
        test = template_tests_root / test_name
        if not test.name.endswith(".sh"):
            logger.warning("Skipping %s for %s as it isn't a test scenario",
                           test.name, rule_id)
            continue
        template = ssg.templates.Template.load_template(str(templates_root.absolute()),
                                                        template_name)
        rendered_rule_obj["template"]["vars"]["_rule_id"] = rule_id
        template_parameters = template.preprocess(rendered_rule_obj["template"]["vars"], "test")
        env_yaml = env_yaml.copy()
        jinja_dict = ssg.utils.merge_dicts(env_yaml, template_parameters)
        file_contents = ssg.jinja.process_file(str(test.absolute()), jinja_dict)
        platform = _get_platform_from_file_contents(file_contents)
        if ssg.utils.is_applicable_for_product(platform, product):
            rule_output_path.mkdir(parents=True, exist_ok=True)
            test_output_path = rule_output_path / test.name
            _write_path(file_contents, test_output_path)
            counts.count(test.name, rendered=True, require_test_file=False)
            logger.debug("Wrote scenario %s for rule %s", test.name, rule_id)
        else:
            counts.count(test.name, rendered=False, require_test_file=False)
            logger.debug("Skipping scenario %s for rule %s as it is not applicable to %s",
                         test.name, rule_id, product)
    return counts


def _log_scenario_summary(stats: "_ScenarioStats", product: str) -> None:
    logger = logging.getLogger()
    logger.info("%s: rendered %d test scenarios, filtered %d as not applicable to the product "
                "(%d templated, %d local), skipped %d directories",
                product, stats.rendered, stats.filtered, stats.filtered_templated,
                stats.filtered_local, stats.skipped_directories)
    if stats.shadowed:
        logger.info("%s: %d templated scenarios were overridden by a local scenario of the "
                    "same name", product, stats.shadowed)
    if stats.rules_without_fail_scenario:
        logger.info("%s: %d selected rules render no failing-case scenario; "
                    "re-run with --log-level DEBUG to list them",
                    product, len(stats.rules_without_fail_scenario))
        logger.debug("%s: rules with no failing-case scenario: %s", product,
                     ", ".join(sorted(stats.rules_without_fail_scenario)))


def _process_rules(env_yaml: Dict, output_path: pathlib.Path,
                   templates_root: pathlib.Path, product_rules: list,
                   resolved_root: pathlib.Path, queue=None) -> None:
    product = resolved_root.parent.name
    stats = _ScenarioStats()
    # The stats are queued from a finally block: if this worker raises, the
    # parent is waiting on one result per worker and would block forever.
    try:
        for rule_id in product_rules:
            rule_file = resolved_root / f'{rule_id}.json'

            with open(rule_file, "r") as file:
                rendered_rule_obj = json.load(file)
            rule_path = pathlib.Path(rendered_rule_obj["definition_location"])
            rule_root = rule_path.parent

            rule_tests_root = rule_root / "tests"
            rule_output_path = output_path / rule_id
            templated = _RuleTestCounts()
            local = _RuleTestCounts()
            if rendered_rule_obj["template"] is not None:
                templated = _process_templated_tests(env_yaml, rendered_rule_obj, templates_root,
                                                     rule_output_path)
            if rule_tests_root.exists():
                local = _process_local_tests(product, env_yaml, rule_output_path,
                                             rule_tests_root)
            # A local scenario may shadow a templated one of the same name. Count
            # the union of the names written, so the pair is one output file.
            written = templated.written | local.written
            stats.rendered += len(written)
            stats.shadowed += len(templated.written & local.written)
            stats.filtered_templated += templated.filtered
            stats.filtered_local += local.filtered
            stats.skipped_directories += local.skipped_directories
            if (templated.filtered_fail + local.filtered_fail) and not any(
                    name.endswith(".fail.sh") for name in written):
                stats.rules_without_fail_scenario.append(rule_id)
    finally:
        if queue is not None:
            queue.put(stats)


def _get_rules_in_profile(built_profiles_root) -> Generator[str, None, None]:
    for profile_file in built_profiles_root.iterdir():  # type: pathlib.Path
        if not profile_file.name.endswith(".profile"):
            continue
        with open(str(profile_file.absolute()), "r") as file:
            profile_data = json.load(file)
        for selection in profile_data["selections"]:
            if "=" not in selection:
                yield selection


def main() -> int:
    args = _create_arg_parser().parse_args()
    logging.basicConfig(level=logging.getLevelName(args.log_level))
    env_yaml = ssg.environment.open_environment(args.build_config_yaml, args.product_yaml)
    ssg.jinja.initialize(env_yaml)

    root_path = pathlib.Path(args.root).resolve()
    output_path = pathlib.Path(args.output).resolve()
    resolved_rules_dir = pathlib.Path(args.resolved_rules_dir)
    if not resolved_rules_dir.exists() or not resolved_rules_dir.is_dir():
        logging.error("Unable to find product at %s", str(resolved_rules_dir))
        logging.error("Is the product built?")
        return 1

    output_path.mkdir(parents=True, exist_ok=True)
    _copy_and_process_shared(env_yaml, output_path, root_path)

    built_profiles_root = resolved_rules_dir.parent / "profiles"
    rules_in_profiles = list(set(_get_rules_in_profile(built_profiles_root)))

    templates_root = root_path / "shared" / "templates"
    queue = multiprocessing.Queue()
    processes = list()
    for chunk in range(args.jobs):
        process_args = (env_yaml, output_path, templates_root,
                        rules_in_profiles[chunk::args.jobs], resolved_rules_dir, queue)
        process = multiprocessing.Process(target=_process_rules, args=process_args)
        processes.append(process)
        process.start()
    # Drain the queue before joining. A child still blocked writing to a full
    # pipe would never exit, and join() would wait for it forever.
    stats = _ScenarioStats()
    for _ in range(len(processes)):
        stats.merge(queue.get())
    worker_failed = False
    for process in processes:
        process.join()
        if process.exitcode != 0:
            worker_failed = True
    if worker_failed:
        logging.error("At least one test rendering worker failed. The summary is omitted "
                      "because its counts would be incomplete.")
    else:
        _log_scenario_summary(stats, resolved_rules_dir.parent.name)
    # Write a file for CMake
    # So we don't have a dependency on a folder
    done_file = output_path / ".test_done"
    done_file.touch()
    return 0


if __name__ == "__main__":
    sys.exit(main())
