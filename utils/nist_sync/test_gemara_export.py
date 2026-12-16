#!/usr/bin/env python3
"""
Tests for the Gemara export output.

Verifies that the generated Gemara YAML files:
  1. Can be parsed as valid YAML
  2. Have correct structural cross-references (group IDs, applicability IDs)
  3. Are accurate: rules in the output match rules in the source control files
  4. Have expected counts (no controls dropped, no rules silently omitted)

Usage:
    python3 utils/nist_sync/test_gemara_export.py
    python3 utils/nist_sync/test_gemara_export.py --products rhel9
    python3 utils/nist_sync/test_gemara_export.py --gemara-dir /tmp/gemara
"""

import argparse
import io
import json
import sys
from pathlib import Path
from typing import Any, Dict, List

try:
    from ruamel.yaml import YAML
except ImportError:
    sys.stderr.write("Error: ruamel.yaml is required.\n")
    sys.exit(1)

try:
    import ssg.controls
except (ModuleNotFoundError, ImportError):
    sys.stderr.write("Unable to load ssg python modules.\n")
    sys.stderr.write("Hint: run source ./.pyenv.sh\n")
    sys.exit(3)

_SCRIPT_DIR = Path(__file__).parent
_REPO_ROOT = _SCRIPT_DIR.parent.parent
_YAML = YAML()

sys.path.insert(0, str(_SCRIPT_DIR))
from gemara.builddata import is_rule_attribute_assignment  # noqa: E402
from gemara.catalog import is_placeholder_requirement  # noqa: E402
from gemara.policy import extract_rules_from_catalog, generate_policy  # noqa: E402
from gemara.schema import validate_policy  # noqa: E402
from gemara.yaml_output import configure_yaml  # noqa: E402


def load_yaml(path: Path) -> Any:
    with open(path) as f:
        return _YAML.load(f)


def load_policy(product: str, repo_root: Path) -> ssg.controls.Policy:
    policy_file = repo_root / "products" / product / "controls" / "nist_800_53.yml"
    policy = ssg.controls.Policy(str(policy_file), env_yaml=None)
    policy.load()
    return policy


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

class TestResult:
    def __init__(self) -> None:
        self.passed: List[str] = []
        self.failed: List[str] = []

    def ok(self, msg: str) -> None:
        self.passed.append(msg)
        print(f"  [PASS] {msg}")

    def fail(self, msg: str) -> None:
        self.failed.append(msg)
        print(f"  [FAIL] {msg}")

    def check(self, condition: bool, ok_msg: str, fail_msg: str) -> None:
        if condition:
            self.ok(ok_msg)
        else:
            self.fail(fail_msg)


def test_undeclared_levels_resolve(result: TestResult) -> None:
    """A control may name a level its control file never declares.

    The catalog and guidance builders used to emit that level in a control's
    ``applicability`` without declaring an applicability-group for it, leaving a
    dangling reference (only caught when --validate was passed). Both builders
    now declare every level a control references.
    """
    from types import SimpleNamespace

    from gemara.catalog import GemaraCatalogBuilder
    from gemara.frameworks import get_framework
    from gemara.guidance import GenericGuidanceCatalogBuilder
    from gemara.schema import validate_catalog, validate_guidance

    def control(cid, levels):
        return SimpleNamespace(
            id=cid, title=f"Control {cid}", rules=["accounts_tmout"], status="automated",
            levels=levels, description="", rationale="",
        )

    policy = SimpleNamespace(
        title="Demo",
        levels=[SimpleNamespace(id="low", inherits_from=[])],  # 'ghost' is not declared
        controls=[control("c-1", ["low"]), control("c-2", ["ghost"])],
    )
    fw = get_framework("stig")

    catalog = GemaraCatalogBuilder("rhel9", policy, framework=fw).build()
    groups = {g["id"] for g in catalog["metadata"]["applicability-groups"]}
    result.check(
        "rhel9-ghost" in groups and not validate_catalog(catalog),
        "catalog declares a level a control references but the file does not",
        f"groups={sorted(groups)} errors={validate_catalog(catalog)}",
    )

    guidance = GenericGuidanceCatalogBuilder(policy, fw, guidance_id="demo-guidance").build()
    gids = {g["id"] for g in guidance["metadata"]["applicability-groups"]}
    result.check(
        "ghost" in gids and not validate_guidance(guidance),
        "guidance declares a level a control references but the file does not",
        f"groups={sorted(gids)} errors={validate_guidance(guidance)}",
    )


def _fake_control(cid, rules, levels, description=""):
    from types import SimpleNamespace

    return SimpleNamespace(
        id=cid, title=f"Control {cid}", rules=rules, status="automated",
        levels=levels, description=description, rationale="",
    )


def _fake_policy(controls, levels=("low",)):
    from types import SimpleNamespace

    return SimpleNamespace(
        title="Demo",
        levels=[SimpleNamespace(id=lv, inherits_from=[]) for lv in levels],
        controls=controls,
    )


def test_variable_values_stay_with_their_control(result: TestResult) -> None:
    """A variable set to different values by different controls keeps each value.

    ISM sets the minimum password length to 14, 17 and 20 for its three levels.
    Keying every requirement by the variable name kept only the first value and
    told all levels 14. The same value shared by several controls still shares
    one requirement.
    """
    from gemara.catalog import VARIABLE_TEXT_RE, GemaraCatalogBuilder
    from gemara.frameworks import get_framework

    policy = _fake_policy([
        _fake_control("base", ["accounts_tmout", "var_minlen=14"], ["low"]),
        _fake_control("secret", ["accounts_tmout", "var_minlen=17"], ["low"]),
        _fake_control("top", ["accounts_tmout", "var_minlen=20"], ["low"]),
        _fake_control("a", ["var_same=5"], ["low"]),
        _fake_control("b", ["var_same=5"], ["low"]),
    ])
    catalog = GemaraCatalogBuilder("rhel9", policy, framework=get_framework("stig")).build()
    reqs = [r for c in catalog["controls"] for r in c["assessment-requirements"]]
    values = {}
    for req in reqs:
        match = VARIABLE_TEXT_RE.match(req["text"])
        if match:
            values.setdefault(match.group(1), []).append(match.group(2))
    ids = [r["id"] for r in reqs]
    result.check(
        sorted(values.get("var_minlen", [])) == ["14", "17", "20"],
        "each control's own value of a variable is kept (14, 17 and 20)",
        f"values={values.get('var_minlen')}",
    )
    result.check(
        len(ids) == len(set(ids)),
        "requirement ids stay unique when a variable has several values",
        f"duplicates in {ids}",
    )
    result.check(
        values.get("var_same") == ["5"],
        "the same value set by several controls shares one requirement",
        f"values={values.get('var_same')}",
    )


def test_shared_requirements_placeholder_is_faithful(result: TestResult) -> None:
    """A control whose rules are all declared elsewhere keeps its own link.

    The placeholder must carry THIS control's applicability (not its owners')
    and name the rules and who declares them, so the control -> rule link is not
    lost when requirement ids are made unique.
    """
    from gemara.catalog import GemaraCatalogBuilder
    from gemara.frameworks import get_framework

    policy = _fake_policy(
        [
            _fake_control("c-1", ["accounts_tmout", "service_auditd_enabled"], ["low"]),
            _fake_control("c-2", ["accounts_tmout", "service_auditd_enabled"], ["moderate"]),
        ],
        levels=("low", "moderate"),
    )
    catalog = GemaraCatalogBuilder("rhel9", policy, framework=get_framework("stig")).build()
    c1, c2 = catalog["controls"]
    placeholder = c2["assessment-requirements"][0]
    result.check(
        placeholder["id"] == "c-2-shared-requirements"
        and list(placeholder["applicability"]) == ["rhel9-moderate"],
        "placeholder carries its own control's applicability, not its owners'",
        f"id={placeholder['id']} applicability={list(placeholder['applicability'])}",
    )
    result.check(
        "accounts_tmout" in placeholder["text"] and "c-1" in placeholder["text"],
        "placeholder names the shared rules and the control that declares them",
        f"text={placeholder['text']!r}",
    )
    rule_req = c1["assessment-requirements"][0]
    result.check(
        list(rule_req["applicability"]) == ["rhel9-low", "rhel9-moderate"],
        "the shared rule itself is applicable at every baseline that lists it",
        f"applicability={list(rule_req['applicability'])}",
    )


def test_parameters_pair_across_controls(result: TestResult) -> None:
    """A variable assigned by one control still reaches a rule another declares.

    Requirement ids are unique per catalog, so a rule is declared by one control
    while the variable it uses may be assigned by another. Pairing inside a
    single control lost 21 of 75 parameters of the rhel9 NIST policy. The
    variable name is read from the requirement text because its id carries the
    control when controls assign different values.
    """
    catalog = {"controls": [
        {"id": "c-1", "state": "Active", "assessment-requirements": [
            {"id": "grub2_audit_backlog_limit_argument", "state": "Active",
             "text": "Rule 'grub2_audit_backlog_limit_argument' MUST be verified",
             "applicability": ["rhel9-low"]},
        ]},
        {"id": "c-2", "state": "Active", "assessment-requirements": [
            {"id": "c-2-shared-requirements", "state": "Active",
             "text": "declared elsewhere", "applicability": ["rhel9-low"]},
            {"id": "c-2-var_audit_backlog_limit", "state": "Active",
             "text": "Variable 'var_audit_backlog_limit' is set to '8192'",
             "applicability": ["rhel9-low"]},
        ]},
    ]}
    by_id = {r[0]: r for r in extract_rules_from_catalog(catalog, product="rhel9")}
    result.check(
        by_id.get("grub2_audit_backlog_limit_argument", (None, None, []))[2]
        == [("var_audit_backlog_limit", "8192")],
        "variable assigned by another control still reaches the rule",
        f"got {by_id.get('grub2_audit_backlog_limit_argument')}",
    )


def test_guidance_objective_uses_description(result: TestResult) -> None:
    """The guidance objective is the control's description, not just its title."""
    from gemara.frameworks import get_framework
    from gemara.guidance import GenericGuidanceCatalogBuilder

    policy = _fake_policy([
        _fake_control("R1", [], ["low"], description="Apply the hardware\n   recommendations."),
        _fake_control("R2", [], ["low"], description=""),
    ])
    guidance = GenericGuidanceCatalogBuilder(
        policy, get_framework("anssi"), guidance_id="demo-guidance"
    ).build()
    by_id = {g["id"]: g for g in guidance["guidelines"]}
    result.check(
        by_id["R1"]["objective"] == "Apply the hardware recommendations.",
        "guideline objective is the (whitespace-normalised) description",
        f"objective={by_id['R1']['objective']!r}",
    )
    result.check(
        by_id["R2"]["objective"] == "Control R2",
        "a control without a description falls back to its title",
        f"objective={by_id['R2']['objective']!r}",
    )


def test_control_file_of_another_framework_is_rejected(result: TestResult) -> None:
    """--framework cis --control stig_rhel9 must not label STIG controls as CIS."""
    import tempfile

    from export_to_gemara import export_product
    from gemara.frameworks import get_framework

    with tempfile.TemporaryDirectory() as tmp:
        try:
            export_product(
                "rhel9", _REPO_ROOT, None, Path(tmp), include_mapping=False,
                include_guidance=False, validate=False, gemara_schema=None,
                verbose=False, framework=get_framework("cis"), control="stig_rhel9",
            )
            rejected = False
        except ValueError as exc:
            rejected = "reference_type" in str(exc)
        wrote = any(Path(tmp).rglob("*.yaml"))
    result.check(rejected and not wrote,
                 "a control file of another framework is rejected, nothing written",
                 f"rejected={rejected} wrote_files={wrote}")


def test_stale_guidance_is_not_staged(result: TestResult) -> None:
    """--no-guidance removes old guidance; staging refuses a mismatched version."""
    import tempfile

    import generate_policies_pr as gpp
    from export_to_gemara import export_product, write_yaml
    from gemara.frameworks import get_framework

    stig = get_framework("stig")

    def export(gemara_dir, include_guidance):
        export_product(
            "rhel9", _REPO_ROOT, None, gemara_dir, include_mapping=False,
            include_guidance=include_guidance, validate=False, gemara_schema=None,
            verbose=False, framework=stig,
        )

    with tempfile.TemporaryDirectory() as tmp:
        gemara_dir = Path(tmp) / "gemara"
        guidance = gemara_dir / "rhel9" / "guidance_catalog.yaml"
        export(gemara_dir, True)
        existed = guidance.exists()
        export(gemara_dir, False)
        result.check(existed and not guidance.exists(),
                     "--no-guidance removes guidance left by an earlier export",
                     f"existed={existed} still_there={guidance.exists()}")

        export(gemara_dir, True)
        data = load_yaml(guidance)
        data["metadata"]["version"] = "OLD-VERSION"
        write_yaml(data, guidance)
        staged = gpp.stage_product("rhel9", gemara_dir, Path(tmp) / "out", stig, False)
        result.check(not staged,
                     "staging refuses guidance whose version differs from its catalog",
                     "stale guidance was staged")


def test_staging_checks_data_stream_and_values(result: TestResult) -> None:
    """Staging drops plans the data stream lacks and refuses unresolved values."""
    import tempfile

    import generate_policies_pr as gpp
    from export_to_gemara import export_product
    from gemara.builddata import BuildData
    from gemara.frameworks import get_framework

    stig = get_framework("stig")
    policy_file = "governance/policies/stig-rhel9-policy.yaml"

    def plan_ids(out):
        return {p["id"] for p in load_yaml(out / policy_file)["adherence"]["assessment-plans"]}

    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        gemara_dir = tmp / "gemara"
        export_product(
            "rhel9", _REPO_ROOT, None, gemara_dir, include_mapping=False,
            include_guidance=False, validate=False, gemara_schema=None,
            verbose=False, framework=stig,
        )

        # Reference: without build data every control-file rule is planned.
        gpp.stage_product("rhel9", gemara_dir, tmp / "ref", stig, False)
        everything = plan_ids(tmp / "ref")
        shipped = sorted(everything)[:5]   # pretend the data stream ships only these

        build = tmp / "build"
        (build / "rhel9" / "values").mkdir(parents=True)
        (build / "rhel9" / "values" / "var_x.json").write_text('{"options": {}}')
        (build / "ssg-rhel9-ds.xml").write_text(
            "".join(f'<Rule id="xccdf_org.ssgproject.content_rule_{r}"/>' for r in shipped)
        )
        ok = gpp.stage_product(
            "rhel9", gemara_dir, tmp / "filtered", stig, False,
            build_data=BuildData("rhel9", build),
        )
        result.check(
            ok and plan_ids(tmp / "filtered") == set(shipped) and len(everything) > len(shipped),
            "plans for rules the data stream does not ship are dropped",
            f"ok={ok} kept={len(plan_ids(tmp / 'filtered')) if ok else '-'} shipped={len(shipped)}",
        )

        empty = tmp / "empty"
        empty.mkdir()
        refused = not gpp.stage_product(
            "rhel9", gemara_dir, tmp / "o2", stig, False,
            build_data=BuildData("rhel9", empty),
        )
        allowed = gpp.stage_product(
            "rhel9", gemara_dir, tmp / "o3", stig, False,
            build_data=BuildData("rhel9", empty), allow_unresolved_values=True,
        )
        result.check(refused and allowed,
                     "unresolved variable values are refused unless explicitly allowed",
                     f"refused={refused} allowed={allowed}")


def test_catalog_id_collision_is_rejected(result: TestResult) -> None:
    """Two control files of one framework must not silently share a catalog."""
    from export_to_gemara import register_catalog_id

    registry: Dict[str, str] = {}
    register_catalog_id(registry, "cis-ocp4", "cis_ocp_190")
    register_catalog_id(registry, "cis-ocp4", "cis_ocp_190")   # same file: fine
    try:
        register_catalog_id(registry, "cis-ocp4", "cis_ocp_200")
        rejected = False
    except ValueError:
        rejected = True
    result.check(rejected, "two control files producing one catalog id are rejected",
                 "the second edition silently reused the first catalog")


def test_profile_skip_reasons(result: TestResult) -> None:
    """One definition of 'exportable', including the single-rule build profile."""
    from gemara.profiles import ResolvedProfile

    base = {"title": "t", "selections": ["a_rule"]}
    cases = [
        ({}, None),
        ({"hidden": True}, "hidden"),
        ({"single_rule_profile": True}, "single-rule"),
        ({"scanner_type": "CEL"}, "scanner_type"),
        ({"selections": []}, "no rules"),
    ]
    bad = []
    for extra, expected in cases:
        reason = ResolvedProfile("p", {**base, **extra}).skip_reason(set())
        if (expected is None) != (reason is None) or (expected and expected not in reason):
            bad.append((extra, reason))
    named = ResolvedProfile("default", base).skip_reason({"default"}) is not None
    result.check(not bad and named,
                 "hidden, single-rule, CEL, empty and by-name profiles are not exported",
                 f"mismatches={bad} named={named}")


def test_unloadable_control_file_fails_loudly(result: TestResult) -> None:
    """A control file a profile declares must load, or the export must fail."""
    import tempfile

    from export_to_gemara import build_framework_catalog
    from gemara.builddata import BuildData

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "controls").mkdir()
        (root / "controls" / "broken.yml").write_text("controls: [unclosed", encoding="utf-8")
        build_data = BuildData("rhel9", root / "build")
        outcomes = {}
        for stem in ("broken", "does_not_exist"):
            try:
                build_framework_catalog("rhel9", root, build_data, stem, False)
                outcomes[stem] = "returned"
            except RuntimeError:
                outcomes[stem] = "raised"
    result.check(set(outcomes.values()) == {"raised"},
                 "an unparseable or missing declared control file raises",
                 f"outcomes={outcomes}")


def test_bad_profiles_request_destroys_nothing(result: TestResult) -> None:
    """An invalid request must fail BEFORE the previous output is removed."""
    import os
    import subprocess
    import tempfile

    script = _SCRIPT_DIR / "export_to_gemara.py"
    for label, extra in (
        ("an empty --products", ["--products", ""]),
        ("an unknown product", ["--products", "no_such_product"]),
    ):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            keep = out / "governance" / "policies" / "keep-policy.yaml"
            keep.parent.mkdir(parents=True)
            keep.write_text("previous output", encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, str(script), "--mode", "profiles", *extra,
                 "--output-dir", str(out)],
                capture_output=True, text=True, env=os.environ.copy(),
            )
            result.check(
                proc.returncode != 0 and keep.exists(),
                f"{label} fails and leaves the previous output in place",
                f"rc={proc.returncode} output_kept={keep.exists()}",
            )


def test_baseline_filter_is_per_requirement(result: TestResult) -> None:
    """Baseline filtering must not leak a control's other rules.

    A low control that first-owns a rule shared with a moderate control used to
    pull its entire rule set into the moderate baseline (the filter included any
    control with one in-baseline requirement). Which control owns a shared
    requirement is arbitrary — the control files' family files are loaded in
    filesystem order — so the moderate baseline content differed between
    checkouts of the same commit (22 vs 164 rules for rhel9).
    """
    catalog = {"controls": [
        # A low control that owns a rule shared with a moderate control.
        {"id": "ac-3", "state": "Active", "assessment-requirements": [
            {"id": "r_low_only", "state": "Active",
             "text": "Rule 'r_low_only' MUST be verified",
             "applicability": ["rhel9-low"]},
            # A real rule whose rule.yml references var_audit_backlog_limit.
            {"id": "grub2_audit_backlog_limit_argument", "state": "Active",
             "text": "Rule 'grub2_audit_backlog_limit_argument' MUST be verified",
             "applicability": ["rhel9-low", "rhel9-moderate"]},
        ]},
        # A moderate control whose rules are all declared elsewhere.
        {"id": "sc-4", "state": "Active", "assessment-requirements": [
            {"id": "sc-4-shared-requirements", "state": "Active",
             "text": "The requirements for this control are declared by other controls",
             "applicability": ["rhel9-moderate"]},
            {"id": "sc-4-var", "state": "Active",
             "text": "Variable 'var_audit_backlog_limit' is set to '8192'",
             "applicability": ["rhel9-moderate"]},
        ]},
        # A deprecated control must never contribute.
        {"id": "old-1", "state": "Retired", "assessment-requirements": [
            {"id": "r_retired", "state": "Active",
             "text": "Rule 'r_retired' MUST be verified",
             "applicability": ["rhel9-moderate"]},
        ]},
    ]}
    moderate = {r[0] for r in extract_rules_from_catalog(catalog, baseline="moderate", product="rhel9")}
    low = {r[0] for r in extract_rules_from_catalog(catalog, baseline="low", product="rhel9")}
    result.check(moderate == {"grub2_audit_backlog_limit_argument"},
                 "moderate is exactly the moderate-tagged requirement, not the owner's other rules",
                 f"moderate={moderate}")
    result.check(low == {"r_low_only", "grub2_audit_backlog_limit_argument"},
                 "low keeps the control's own rules and the shared one",
                 f"low={low}")

    # A moderate-tagged variable reaches the in-baseline rule that uses it,
    # and a low-only rule does not receive it at moderate (it is not extracted).
    with_var = extract_rules_from_catalog(catalog, baseline="moderate", product="rhel9")
    params = dict(with_var[0][2]) if with_var else {}
    result.check(params.get("var_audit_backlog_limit") == "8192",
                 "a baseline-tagged variable reaches the in-baseline rule",
                 f"params={params}")


def test_rule_variable_mapping_lifecycle(result: TestResult) -> None:
    """ensure_rule_variable_mapping: no-op when unbuilt, regenerate when stale.

    Uses a throwaway build tree with two tiny OVAL files, so it needs no real
    build and runs in every environment.
    """
    import os
    import tempfile

    from gemara.builddata import ensure_rule_variable_mapping

    path_before = list(sys.path)
    with tempfile.TemporaryDirectory() as tmp:
        build = Path(tmp)

        # 1. Unbuilt product: nothing to derive from, so nothing may be written.
        ensure_rule_variable_mapping("rhel9", build, _REPO_ROOT)
        result.check(
            not (build / "rhel9").exists(),
            "unbuilt product: no mapping (and no directory) is fabricated",
            "an empty mapping/dir was created for an unbuilt product",
        )

        # 2. Built product, no mapping yet: it is generated on demand.
        oval_dir = build / "rhel9" / "checks" / "oval"
        oval_dir.mkdir(parents=True)
        (oval_dir / "demo_rule.xml").write_text(
            '<def-group xmlns="http://oval.mitre.org/XMLSchema/oval-definitions-5">'
            '<definitions><definition id="oval:ssg-demo_rule:def:1"/></definitions>'
            "</def-group>",
            encoding="utf-8",
        )
        mapping = build / "rhel9" / "rule_variable_mapping.json"
        ensure_rule_variable_mapping("rhel9", build, _REPO_ROOT)
        result.check(mapping.exists(), "built product: mapping generated on demand",
                     "mapping was not generated for a built product")

        # 3. Fresh mapping is left alone (not rewritten).
        mapping.write_text('{"sentinel": ["var_x"]}', encoding="utf-8")
        future = (oval_dir / "demo_rule.xml").stat().st_mtime + 100
        os.utime(mapping, (future, future))
        ensure_rule_variable_mapping("rhel9", build, _REPO_ROOT)
        result.check(
            mapping.read_text(encoding="utf-8") == '{"sentinel": ["var_x"]}',
            "fresh mapping is reused, not regenerated",
            "a fresh mapping was overwritten",
        )

        # 4. Mapping older than its OVAL input is regenerated.
        old = (oval_dir / "demo_rule.xml").stat().st_mtime - 100
        os.utime(mapping, (old, old))
        ensure_rule_variable_mapping("rhel9", build, _REPO_ROOT)
        result.check(
            "sentinel" not in mapping.read_text(encoding="utf-8"),
            "stale mapping (older than its OVAL) is regenerated",
            "a stale mapping was reused",
        )

        # 5. A malformed cached mapping is regenerated, not trusted.
        mapping.write_text("{not json", encoding="utf-8")
        future = (oval_dir / "demo_rule.xml").stat().st_mtime + 100
        os.utime(mapping, (future, future))
        ensure_rule_variable_mapping("rhel9", build, _REPO_ROOT)
        try:
            repaired = isinstance(json.loads(mapping.read_text(encoding="utf-8")), dict)
        except ValueError:
            repaired = False
        result.check(repaired, "a malformed cached mapping is regenerated",
                     "a malformed mapping was reused")

        # 6. An OVAL file the extractor cannot read is a hard error: a partial
        # mapping would silently drop the variables only that check uses.
        (oval_dir / "unreadable.xml").write_bytes(b"\xff\xfe\xfa")
        mapping.unlink()
        try:
            ensure_rule_variable_mapping("rhel9", build, _REPO_ROOT)
            raised = False
        except RuntimeError:
            raised = True
        result.check(raised and not mapping.exists(),
                     "extractor errors fail instead of writing a partial mapping",
                     f"raised={raised} mapping_written={mapping.exists()}")

    # 7. Loading the extractor must not leave build-scripts on sys.path.
    result.check(
        sys.path == path_before,
        "sys.path is not modified by ensure_rule_variable_mapping",
        f"sys.path gained: {[p for p in sys.path if p not in path_before]}",
    )


def test_staging_consistency(result: TestResult) -> None:
    """generate_policies_pr.py must refuse to stage one framework's export as
    another.

    Both frameworks write to the same build/gemara/<product>/ paths, so staging
    cis right after a stig export used to copy STIG artifacts into CIS file
    names (guidance id, catalog id, mapping-ref and split-catalog names all
    disagreed with the staged names).
    """
    import tempfile

    import generate_policies_pr as gpp
    from export_to_gemara import export_product
    from gemara.frameworks import get_framework

    stig = get_framework("stig")
    cis = get_framework("cis")
    with tempfile.TemporaryDirectory() as tmp:
        gemara_dir = Path(tmp) / "gemara"
        export_product(
            "rhel9", _REPO_ROOT, None, gemara_dir,
            include_mapping=False, include_guidance=True, validate=False,
            gemara_schema=None, verbose=False, framework=stig,
        )

        ok_out = Path(tmp) / "stage-ok"
        ok = gpp.stage_product("rhel9", gemara_dir, ok_out, stig, False)
        result.check(ok, "staging the same framework succeeds",
                     "staging the same framework failed")
        staged_guidance = ok_out / "governance" / "guidance" / "stig-rhel9-guidance.yaml"
        guidance_ok = (
            staged_guidance.exists()
            and load_yaml(staged_guidance)["metadata"]["id"] == "stig-rhel9-guidance"
        )
        result.check(guidance_ok,
                     "staged guidance id matches the staged framework",
                     "staged guidance id does not match the staged framework")

        bad_out = Path(tmp) / "stage-bad"
        bad = gpp.stage_product("rhel9", gemara_dir, bad_out, cis, False)
        result.check(not bad, "staging a different framework is refused",
                     "staging a different framework was not refused")
        leaked = (
            list((bad_out / "governance").rglob("*.yaml"))
            if (bad_out / "governance").exists() else []
        )
        result.check(not leaked,
                     f"no mismatched artifacts staged on refusal ({len(leaked)})",
                     f"{len(leaked)} mismatched artifacts staged on refusal")


def test_yaml_serialization(result: TestResult) -> None:
    """Keep generated YAML compatible with the shared yamllint defaults."""
    yaml = configure_yaml(YAML())
    data = {
        "layers": ["governance/catalog.yaml"],
        "metadata": {"groups": [{"id": "ac"}]},
        "description": "word " * 200,
    }
    output = io.StringIO()
    yaml.dump(data, output)
    text = output.getvalue()

    result.check(
        "layers:\n  - governance/catalog.yaml\n" in text,
        "nested sequences use yamllint-compatible indentation",
        "nested sequence is not indented beneath its mapping key",
    )
    result.check(
        not any(line.endswith((" ", "\t")) for line in text.splitlines()),
        "generated YAML has no trailing whitespace",
        "generated YAML contains trailing whitespace",
    )


# ---------------------------------------------------------------------------
# Test suites
# ---------------------------------------------------------------------------

def test_catalog_structure(catalog: Dict[str, Any], result: TestResult) -> None:
    """Verify internal cross-reference integrity of the ControlCatalog."""
    meta = catalog.get("metadata", {})
    result.check(
        meta.get("type") == "ControlCatalog",
        "metadata.type is 'ControlCatalog'",
        f"metadata.type is wrong: {meta.get('type')}",
    )
    result.check(
        "gemara-version" in meta,
        "metadata.gemara-version present",
        "metadata.gemara-version missing",
    )

    defined_group_ids = {g["id"] for g in catalog.get("groups", [])}
    app_group_ids = {g["id"] for g in meta.get("applicability-groups", [])}

    result.check(len(defined_group_ids) >= 20, f"{len(defined_group_ids)} NIST families defined as groups", "fewer than 20 NIST families defined")
    result.check(len(app_group_ids) >= 3, f"{len(app_group_ids)} applicability groups (baselines) defined", "fewer than 3 baselines defined")

    controls = catalog.get("controls", [])
    result.check(len(controls) > 0, f"{len(controls)} controls present in catalog", "no controls in catalog")

    bad_groups = []
    bad_app_refs = []
    missing_objective = []
    bad_states = []
    valid_states = {"Active", "Draft", "Deprecated", "Retired"}
    seen_ids = set()
    dup_ids = []

    for ctrl in controls:
        cid = ctrl.get("id", "<no-id>")
        if cid in seen_ids:
            dup_ids.append(cid)
        seen_ids.add(cid)

        if ctrl.get("group") not in defined_group_ids:
            bad_groups.append(cid)
        if ctrl.get("state") not in valid_states:
            bad_states.append(cid)
        if not ctrl.get("objective"):
            missing_objective.append(cid)
        for req in ctrl.get("assessment-requirements", []):
            for ref in req.get("applicability", []):
                if ref not in app_group_ids:
                    bad_app_refs.append(f"{cid}:{ref}")

    result.check(not dup_ids, "no duplicate control IDs", f"duplicate IDs: {dup_ids[:5]}")
    result.check(not bad_groups, "all control group references resolve", f"unresolved groups: {bad_groups[:5]}")
    result.check(not bad_states, "all control states are valid", f"invalid states: {bad_states[:5]}")
    result.check(not missing_objective, "all controls have an objective", f"missing objective: {missing_objective[:5]}")
    result.check(not bad_app_refs, "all applicability references resolve", f"unresolved: {bad_app_refs[:5]}")


def test_mapping_structure(mapping: Dict[str, Any], result: TestResult) -> None:
    """Verify internal cross-reference integrity of the MappingDocument."""
    meta = mapping.get("metadata", {})
    result.check(
        meta.get("type") == "MappingDocument",
        "metadata.type is 'MappingDocument'",
        f"metadata.type wrong: {meta.get('type')}",
    )

    mappings = mapping.get("mappings", [])
    result.check(len(mappings) > 0, f"{len(mappings)} mapping entries", "no mapping entries")

    valid_rels = {"implements", "implemented-by", "supports", "supported-by", "equivalent", "subsumes", "no-match", "relates-to"}
    bad_rels = []
    missing_targets = []
    seen_ids = set()
    dup_ids = []

    for m in mappings:
        mid = m.get("id", "<no-id>")
        if mid in seen_ids:
            dup_ids.append(mid)
        seen_ids.add(mid)
        rel = m.get("relationship")
        if rel not in valid_rels:
            bad_rels.append(f"{mid}:{rel}")
        if rel != "no-match" and not m.get("targets"):
            missing_targets.append(mid)
        for t in m.get("targets", []):
            s = t.get("strength", 0)
            if not (1 <= s <= 10):
                bad_rels.append(f"{mid}: strength {s} out of range")

    result.check(not dup_ids, "no duplicate mapping IDs", f"duplicate IDs: {dup_ids[:5]}")
    result.check(not bad_rels, "all relationships and strengths are valid", f"invalid: {bad_rels[:5]}")
    result.check(not missing_targets, "all non-no-match mappings have targets", f"missing targets: {missing_targets[:5]}")


def test_accuracy_vs_source(
    catalog: Dict[str, Any],
    mapping: Dict[str, Any],
    policy: ssg.controls.Policy,
    product: str,
    result: TestResult,
) -> None:
    """Cross-check generated output against the source CaC control files."""
    # Control count must match exactly
    src_count = len(policy.controls)
    out_count = len(catalog.get("controls", []))
    result.check(
        src_count == out_count,
        f"control count matches source: {out_count}",
        f"control count mismatch: source={src_count} output={out_count}",
    )

    catalog_by_id = {c["id"]: c for c in catalog.get("controls", [])}
    mapping_by_source = {}
    for m in mapping.get("mappings", []):
        mapping_by_source.setdefault(m["source"], []).append(m)

    # Requirement ids are unique across the whole catalog (complyctl rejects a
    # bundle that declares the same requirement id twice), so a rule mapped to
    # several controls is owned by the first one. Compare the catalog-wide set of
    # emitted rules against the source set rather than per-control.
    missing_controls = [
        c.id for c in policy.controls if c.id not in catalog_by_id
    ]

    src_all_rules = {
        r for c in policy.controls for r in (c.rules or []) if "=" not in r
    }
    out_all_rules = set()
    for out_ctrl in catalog.get("controls", []):
        for req in out_ctrl.get("assessment-requirements", []):
            req_id = req["id"]
            if req.get("text", "").startswith("Variable '"):
                continue
            if is_placeholder_requirement(req_id):
                continue
            out_all_rules.add(req_id)

    missing_from_output = src_all_rules - out_all_rules
    extra_in_output = out_all_rules - src_all_rules

    result.check(not missing_controls, "all source controls present in output", f"missing: {missing_controls[:5]}")
    result.check(
        not (missing_from_output or extra_in_output),
        "all source rules present in output assessment-requirements",
        f"missing={sorted(missing_from_output)[:5]} extra={sorted(extra_in_output)[:5]}",
    )

    dotted = sorted(
        req["id"]
        for out_ctrl in catalog.get("controls", [])
        for req in out_ctrl.get("assessment-requirements", [])
        if is_rule_attribute_assignment(req["id"])
    )
    result.check(
        not dotted,
        "dotted rule-level overrides (rule.role=...) are not emitted as requirements",
        f"offenders: {dotted[:5]}",
    )

    # A rule referenced by controls at several baselines (e.g. low and moderate)
    # is emitted once for id uniqueness, but must keep *every* baseline in its
    # applicability or baseline filtering would drop it from one of them.
    all_baselines = [lv.id for lv in policy.levels] or ["all"]
    src_levels = {}
    for ctrl in policy.controls:
        levels = list(ctrl.levels or [])
        app = ([f"{product}-{lv}" for lv in levels] if levels
               else [f"{product}-{b}" for b in all_baselines])
        for entry in ctrl.rules or []:
            if "=" in entry:
                continue
            src_levels.setdefault(entry, set()).update(app)
    out_app = {}
    for out_ctrl in catalog.get("controls", []):
        for req in out_ctrl.get("assessment-requirements", []):
            out_app.setdefault(req["id"], set()).update(req.get("applicability", []))
    missing_app = {
        rid: sorted(levels - out_app.get(rid, set()))
        for rid, levels in src_levels.items()
        if len(levels) > 1 and not levels <= out_app.get(rid, set())
    }
    result.check(
        not missing_app,
        "rules shared across baselines keep every baseline",
        f"missing baselines (first 5): {dict(list(missing_app.items())[:5])}",
    )

    # Spot-check ac-2.5 if it exists (known automated control with specific rules)
    ac25_src = next((c for c in policy.controls if c.id == "ac-2.5"), None)
    if ac25_src and ac25_src.rules:
        ac25_out = catalog_by_id.get("ac-2.5")
        if ac25_out:
            req_rule_ids = {
                req["id"]
                for req in ac25_out.get("assessment-requirements", [])
                if not req.get("text", "").startswith("Variable '")
                and not is_placeholder_requirement(req["id"])
            }
            # The rules may be owned by another control in the catalog (ids are
            # unique per catalog), so accept either here or anywhere in it.
            expected = {"accounts_tmout", "no_invalid_shell_accounts_unlocked"}
            found = expected & (req_rule_ids | out_all_rules)
            result.check(
                found == expected,
                f"ac-2.5 has expected rules: {sorted(found)}",
                f"ac-2.5 missing rules: {expected - found}",
            )
            result.check(
                ac25_out.get("state") == "Active",
                "ac-2.5 state is 'Active' (automated control)",
                f"ac-2.5 state is {ac25_out.get('state')!r}",
            )
            ac25_maps = mapping_by_source.get("ac-2.5", [])
            mapped_rule_ids = {t["entry-id"] for m in ac25_maps for t in m.get("targets", [])}
            result.check(
                "accounts_tmout" in mapped_rule_ids,
                "ac-2.5 → accounts_tmout appears in MappingDocument",
                "ac-2.5 → accounts_tmout missing from MappingDocument",
            )

    # Pending controls should not appear in mapping (they have no rules)
    pending_in_mapping = [
        m["source"] for m in mapping.get("mappings", [])
        if any(c.id == m["source"] and (c.status or "pending") in {"pending", "planned", "does not meet", "not applicable"}
               for c in policy.controls)
    ]
    result.check(
        not pending_in_mapping,
        "pending/planned/does-not-meet controls absent from MappingDocument",
        f"pending controls leaked into mapping: {pending_in_mapping[:5]}",
    )


def test_guidance_structure(guidance: Dict[str, Any], result: TestResult) -> None:
    """Verify internal cross-reference integrity of the GuidanceCatalog."""
    meta = guidance.get("metadata", {})
    result.check(
        meta.get("type") == "GuidanceCatalog",
        "metadata.type is 'GuidanceCatalog'",
        f"metadata.type is wrong: {meta.get('type')}",
    )
    result.check(
        "gemara-version" in meta,
        "metadata.gemara-version present",
        "metadata.gemara-version missing",
    )
    result.check(
        guidance.get("type") == "Standard",
        "type is 'Standard'",
        f"type is wrong: {guidance.get('type')}",
    )

    defined_group_ids = {g["id"] for g in guidance.get("groups", [])}
    app_group_ids = {g["id"] for g in meta.get("applicability-groups", [])}

    result.check(len(defined_group_ids) >= 20, f"{len(defined_group_ids)} NIST families defined as groups", "fewer than 20 NIST families defined")
    result.check("low" in app_group_ids and "moderate" in app_group_ids and "high" in app_group_ids,
                 "low/moderate/high applicability-groups present",
                 f"missing baseline applicability-groups: {app_group_ids}")

    guidelines = guidance.get("guidelines", [])
    result.check(len(guidelines) >= 1000, f"{len(guidelines)} guidelines present", f"fewer than 1000 guidelines: {len(guidelines)}")

    bad_groups = []
    bad_app_refs = []
    missing_objective = []
    bad_states = []
    valid_states = {"Active", "Draft", "Deprecated", "Retired"}
    seen_ids = set()
    dup_ids = []

    for gl in guidelines:
        gid = gl.get("id", "<no-id>")
        if gid in seen_ids:
            dup_ids.append(gid)
        seen_ids.add(gid)
        if gl.get("group") not in defined_group_ids:
            bad_groups.append(gid)
        if gl.get("state") not in valid_states:
            bad_states.append(gid)
        if not gl.get("objective"):
            missing_objective.append(gid)
        for ref in gl.get("applicability", []):
            if ref not in app_group_ids:
                bad_app_refs.append(f"{gid}:{ref}")

    result.check(not dup_ids, "no duplicate guideline IDs", f"duplicate IDs: {dup_ids[:5]}")
    result.check(not bad_groups, "all guideline group references resolve", f"unresolved groups: {bad_groups[:5]}")
    result.check(not bad_states, "all guideline states are valid", f"invalid states: {bad_states[:5]}")
    result.check(not missing_objective, "all guidelines have an objective", f"missing objective: {missing_objective[:5]}")
    result.check(not bad_app_refs, "all applicability references resolve", f"unresolved: {bad_app_refs[:5]}")

    # Spot-check ac-2.5: moderate+high only, not low
    ac25 = next((g for g in guidelines if g.get("id") == "ac-2.5"), None)
    if ac25:
        appl = set(ac25.get("applicability", []))
        result.check(
            "moderate" in appl and "high" in appl and "low" not in appl,
            "ac-2.5 applicability is [moderate, high] (not low)",
            f"ac-2.5 applicability wrong: {sorted(appl)}",
        )
        result.check(
            ac25.get("title") == "Inactivity Logout",
            "ac-2.5 title is 'Inactivity Logout'",
            f"ac-2.5 title wrong: {ac25.get('title')!r}",
        )
        result.check(
            "log out" in (ac25.get("objective") or "").lower(),
            "ac-2.5 objective mentions 'log out'",
            f"ac-2.5 objective unexpected: {ac25.get('objective')!r}",
        )
    else:
        result.fail("ac-2.5 not found in guidelines")


def test_policy_generation(catalog: Dict[str, Any], product: str, result: TestResult) -> None:
    """Test Policy generation from a ControlCatalog."""
    catalog_id = catalog["metadata"]["id"]
    rules = extract_rules_from_catalog(catalog, product=product)

    result.check(len(rules) > 0, f"extracted {len(rules)} rules from catalog", "no rules extracted from catalog")

    policy = generate_policy(product, catalog_id, rules)

    errors = validate_policy(policy)
    result.check(not errors, "generated Policy passes validate_policy()", f"validation errors: {errors[:3]}")

    meta = policy.get("metadata", {})
    result.check(
        meta.get("type") == "Policy",
        "metadata.type is 'Policy'",
        f"metadata.type is {meta.get('type')!r}",
    )
    result.check(
        meta.get("id") == f"nist-800-53-rev5-{product}-policy",
        f"metadata.id is 'nist-800-53-rev5-{product}-policy'",
        f"metadata.id is {meta.get('id')!r}",
    )

    plans = policy.get("adherence", {}).get("assessment-plans", [])
    result.check(
        len(plans) == len(rules),
        f"assessment-plans count matches extracted rules: {len(plans)}",
        f"count mismatch: plans={len(plans)} rules={len(rules)}",
    )

    plan_ids = {p["id"] for p in plans}
    rule_ids = {r[0] for r in rules}
    result.check(
        plan_ids == rule_ids,
        "assessment-plan IDs match extracted rule IDs",
        f"mismatch: only_in_plans={plan_ids - rule_ids} only_in_rules={rule_ids - plan_ids}",
    )

    imports = policy.get("imports", {})
    cat_refs = [c["reference-id"] for c in imports.get("catalogs", [])]
    result.check(
        catalog_id in cat_refs,
        f"imports.catalogs references catalog '{catalog_id}'",
        f"catalog not in imports: {cat_refs}",
    )


def test_policy_with_guidance(catalog: Dict[str, Any], product: str, result: TestResult) -> None:
    """Test Policy generation with guidance references (complytime-policies mode)."""
    catalog_id = catalog["metadata"]["id"]
    rules = extract_rules_from_catalog(catalog, product=product)
    guidance_id = "nist-800-53-rev5-guidance"

    policy = generate_policy(
        product, catalog_id, rules,
        guidance_id=guidance_id,
        catalog_url=f"file://../catalogs/nist-800-53-rev5-{product}-catalog.yaml",
        guidance_url=f"file://../guidance/{guidance_id}.yaml",
    )

    errors = validate_policy(policy)
    result.check(not errors, "Policy with guidance passes validation", f"errors: {errors[:3]}")

    mapping_refs = policy["metadata"]["mapping-references"]
    ref_ids = {r["id"] for r in mapping_refs}
    result.check(
        guidance_id in ref_ids,
        "guidance ID in mapping-references",
        f"guidance missing from mapping-references: {ref_ids}",
    )

    catalog_ref = next(r for r in mapping_refs if r["id"] == catalog_id)
    result.check(
        "file://" in catalog_ref.get("url", ""),
        "catalog mapping-reference has file:// URL",
        f"catalog URL: {catalog_ref.get('url')!r}",
    )

    guidance_imports = policy.get("imports", {}).get("guidance", [])
    result.check(
        any(g.get("reference-id") == guidance_id for g in guidance_imports),
        "imports.guidance references guidance catalog",
        f"guidance not in imports: {guidance_imports}",
    )


def test_baseline_filtering(catalog: Dict[str, Any], product: str, result: TestResult) -> None:
    """Test that baseline filtering reduces the rule set."""
    all_rules = extract_rules_from_catalog(catalog, product=product)
    low_rules = extract_rules_from_catalog(catalog, baseline="low", product=product)
    moderate_rules = extract_rules_from_catalog(catalog, baseline="moderate", product=product)
    high_rules = extract_rules_from_catalog(catalog, baseline="high", product=product)

    result.check(
        len(all_rules) > 0,
        f"all rules (no filter): {len(all_rules)}",
        "no rules without filter",
    )
    result.check(
        len(low_rules) >= len(moderate_rules),
        f"low ({len(low_rules)}) >= moderate ({len(moderate_rules)})",
        f"low ({len(low_rules)}) < moderate ({len(moderate_rules)})",
    )
    result.check(
        len(moderate_rules) >= len(high_rules),
        f"moderate ({len(moderate_rules)}) >= high ({len(high_rules)})",
        f"moderate ({len(moderate_rules)}) < high ({len(high_rules)})",
    )


def test_validate_policy_catches_errors(result: TestResult) -> None:
    """Test that validate_policy() catches structural problems."""
    errors = validate_policy({})
    result.check(
        len(errors) > 0,
        f"empty dict produces {len(errors)} errors",
        "empty dict produced no errors",
    )

    errors = validate_policy("not a dict")
    result.check(
        "policy must be a dict" in errors,
        "non-dict input detected",
        f"unexpected errors: {errors}",
    )

    minimal = {
        "title": "T",
        "metadata": {"id": "x", "type": "Policy", "gemara-version": "1.2.0",
                      "description": "d", "author": {"id": "a", "name": "n", "type": "Software"},
                      "mapping-references": [{"id": "c", "title": "t", "version": "v"}]},
        "contacts": {"responsible": [], "accountable": []},
        "scope": {"in": {"technologies": []}},
        "imports": {"catalogs": [{"reference-id": "c"}]},
        "adherence": {"assessment-plans": [{"id": "r1", "requirement-id": "r1"}]},
    }
    errors = validate_policy(minimal)
    result.check(
        len(errors) == 0,
        "minimal valid Policy passes validation",
        f"minimal Policy has errors: {errors}",
    )

    bad_ref = dict(minimal)
    bad_ref["imports"] = {"catalogs": [{"reference-id": "nonexistent"}]}
    errors = validate_policy(bad_ref)
    result.check(
        any("not in mapping-references" in e for e in errors),
        "mismatched catalog reference detected",
        f"reference mismatch not caught: {errors}",
    )


def test_policy_parameters_from_variables(result: TestResult) -> None:
    """Test that control-file variable overrides become assessment-plan parameters.

    Uses a real rule/variable pair (grub2_audit_backlog_limit_argument reads
    var_audit_backlog_limit via xccdf_value() in its own rule.yml) so the
    rule-content matching in extract_rules_from_catalog() is exercised against
    real repo data, not a synthetic fixture.
    """
    catalog = {
        "controls": [
            {
                "id": "au-2",
                "state": "Active",
                "assessment-requirements": [
                    {
                        "id": "grub2_audit_backlog_limit_argument",
                        "state": "Active",
                        "text": "Rule 'grub2_audit_backlog_limit_argument' MUST be verified",
                        "applicability": ["rhel9-low"],
                    },
                    {
                        "id": "service_auditd_enabled",
                        "state": "Active",
                        "text": "Rule 'service_auditd_enabled' MUST be verified",
                        "applicability": ["rhel9-low"],
                    },
                    {
                        "id": "var_audit_backlog_limit",
                        "state": "Active",
                        "text": "Variable 'var_audit_backlog_limit' is set to '8192'",
                        "applicability": ["rhel9-low"],
                    },
                ],
            },
        ],
    }

    rules = extract_rules_from_catalog(catalog, product="rhel9")
    by_id = {r[0]: r for r in rules}

    result.check(
        by_id.get("grub2_audit_backlog_limit_argument", (None, None, []))[2]
        == [("var_audit_backlog_limit", "8192")],
        "variable matched to the rule whose rule.yml references it",
        f"unexpected parameters: {by_id.get('grub2_audit_backlog_limit_argument')}",
    )
    result.check(
        by_id.get("service_auditd_enabled", (None, None, []))[2] == [],
        "variable NOT attached to an unrelated sibling rule",
        f"unexpected parameters leaked onto service_auditd_enabled: {by_id.get('service_auditd_enabled')}",
    )

    policy = generate_policy("rhel9", "nist-800-53-rev5-rhel9", rules)

    errors = validate_policy(policy)
    result.check(not errors, "Policy with parameters passes validate_policy()", f"errors: {errors}")

    plans_by_id = {p["id"]: p for p in policy["adherence"]["assessment-plans"]}
    param_plan = plans_by_id.get("grub2_audit_backlog_limit_argument", {})
    result.check(
        param_plan.get("parameters") == [
            {
                "id": "var_audit_backlog_limit",
                "label": "Audit Backlog Limit",
                "description": "ComplianceAsCode sets var_audit_backlog_limit to '8192' for this control.",
                "accepted-values": ["8192"],
            }
        ],
        "assessment-plan carries the matched parameter",
        f"unexpected parameters block: {param_plan.get('parameters')}",
    )
    result.check(
        "parameters" not in plans_by_id.get("service_auditd_enabled", {}),
        "unrelated assessment-plan has no parameters key",
        f"unexpected parameters key: {plans_by_id.get('service_auditd_enabled')}",
    )


def test_control_file_values_and_overrides(result: TestResult) -> None:
    """Control-file mode must resolve values, match whole names, skip overrides.

    Uses the real build (values/ and rule_variable_mapping.json) so a selector
    like ``1`` becomes ``-1`` exactly as the OpenSCAP provider needs.
    """
    from gemara.builddata import BuildData  # local import keeps the file's import block unchanged

    build_data = BuildData("rhel9", _REPO_ROOT / "build")
    if not build_data.variable_definitions():
        print("  [SKIP] build/rhel9/values not found — build first")
        return

    catalog = {
        "controls": [{
            "id": "ac-7",
            "state": "Active",
            "assessment-requirements": [
                {"id": "accounts_password_pam_ucredit",
                 "text": "Rule 'accounts_password_pam_ucredit' MUST be verified",
                 "applicability": ["rhel9-low"]},
                {"id": "accounts_tmout",
                 "text": "Rule 'accounts_tmout' MUST be verified",
                 "applicability": ["rhel9-low"]},
                {"id": "set_password_hashing_algorithm_passwordauth",
                 "text": "Rule 'set_password_hashing_algorithm_passwordauth' MUST be verified",
                 "applicability": ["rhel9-low"]},
                {"id": "var_password_pam_ucredit",
                 "text": "Variable 'var_password_pam_ucredit' is set to '1'",
                 "applicability": ["rhel9-low"]},
                {"id": "var_accounts_tmout",
                 "text": "Variable 'var_accounts_tmout' is set to '10_min'",
                 "applicability": ["rhel9-low"]},
                # rule-level overrides: must never become plans
                {"id": "audit_access_success.role=unscored",
                 "text": "Rule 'audit_access_success.role=unscored' MUST be verified",
                 "applicability": ["rhel9-low"]},
            ],
        }],
    }
    rules = extract_rules_from_catalog(catalog, product="rhel9", build_data=build_data)
    by_id = {r[0]: dict(r[2]) for r in rules}

    result.check(
        by_id.get("accounts_password_pam_ucredit", {}).get("var_password_pam_ucredit") == "-1",
        "selector 1 resolved to XCCDF value -1",
        f"got {by_id.get('accounts_password_pam_ucredit')}",
    )
    result.check(
        by_id.get("accounts_tmout", {}).get("var_accounts_tmout") == "600",
        "selector 10_min resolved to 600",
        f"got {by_id.get('accounts_tmout')}",
    )
    result.check(
        "var_password_hashing_algorithm"
        not in by_id.get("set_password_hashing_algorithm_passwordauth", {}),
        "short var name not matched inside var_..._pam",
        f"got {by_id.get('set_password_hashing_algorithm_passwordauth')}",
    )
    result.check(
        not any(is_rule_attribute_assignment(rid) for rid in by_id),
        "dotted rule-level overrides are not emitted as rules",
        f"offenders: {[rid for rid in by_id if is_rule_attribute_assignment(rid)]}",
    )


# ---------------------------------------------------------------------------
# Runner
# ---------------------------------------------------------------------------

def run_guidance(gemara_dir: Path, result: TestResult) -> None:
    guidance_path = gemara_dir / "guidance_catalog.yaml"
    if not guidance_path.exists():
        print("  [SKIP] guidance_catalog.yaml not found — OSCAL data not downloaded")
        print("         Run: python3 utils/nist_sync/download_oscal.py && python3 utils/nist_sync/export_to_gemara.py")
        return
    guidance = load_yaml(guidance_path)
    result.ok(f"guidance_catalog.yaml parsed ({guidance_path})")
    test_guidance_structure(guidance, result)


def run_product(product: str, gemara_dir: Path, repo_root: Path) -> TestResult:
    print(f"\n{'='*60}")
    print(f"Product: {product}")
    print(f"{'='*60}")
    result = TestResult()

    catalog_path = gemara_dir / product / "control_catalog.yaml"
    mapping_path = gemara_dir / product / "rules_mapping.yaml"

    if not catalog_path.exists():
        print(f"  [SKIP] {catalog_path} not found — run export_to_gemara.py first")
        return result

    print("\n[1] Loading output files...")
    catalog = load_yaml(catalog_path)
    result.ok(f"control_catalog.yaml parsed ({catalog_path})")
    mapping = None
    if mapping_path.exists():
        mapping = load_yaml(mapping_path)
        result.ok(f"rules_mapping.yaml parsed ({mapping_path})")
    else:
        result.fail(f"rules_mapping.yaml not found at {mapping_path}")

    print("\n[2] ControlCatalog structure...")
    test_catalog_structure(catalog, result)

    if mapping:
        print("\n[3] MappingDocument structure...")
        test_mapping_structure(mapping, result)

    print("\n[4] Accuracy vs source control files...")
    policy = load_policy(product, repo_root)
    test_accuracy_vs_source(catalog, mapping or {}, policy, product, result)

    print("\n[5] Policy generation...")
    test_policy_generation(catalog, product, result)

    print("\n[6] Policy with guidance (complytime-policies mode)...")
    test_policy_with_guidance(catalog, product, result)

    print("\n[7] Baseline filtering...")
    test_baseline_filtering(catalog, product, result)

    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="Test Gemara export output")
    parser.add_argument(
        "--products",
        default="rhel8,rhel9,rhel10",
        help="Comma-separated product list",
    )
    parser.add_argument(
        "--gemara-dir",
        type=Path,
        default=_REPO_ROOT / "build" / "gemara",
        help="Directory containing gemara export output",
    )
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=_REPO_ROOT,
    )
    args = parser.parse_args()
    products = [p.strip() for p in args.products.split(",") if p.strip()]

    all_passed = 0
    all_failed = 0

    print(f"\n{'='*60}")
    print("GuidanceCatalog (platform-independent)")
    print(f"{'='*60}")
    guidance_result = TestResult()
    run_guidance(args.gemara_dir, guidance_result)
    all_passed += len(guidance_result.passed)
    all_failed += len(guidance_result.failed)

    print(f"\n{'='*60}")
    print("Policy validation (product-independent)")
    print(f"{'='*60}")
    validation_result = TestResult()
    test_yaml_serialization(validation_result)
    test_validate_policy_catches_errors(validation_result)
    test_policy_parameters_from_variables(validation_result)
    test_control_file_values_and_overrides(validation_result)
    test_undeclared_levels_resolve(validation_result)
    test_variable_values_stay_with_their_control(validation_result)
    test_shared_requirements_placeholder_is_faithful(validation_result)
    test_parameters_pair_across_controls(validation_result)
    test_guidance_objective_uses_description(validation_result)
    test_control_file_of_another_framework_is_rejected(validation_result)
    test_stale_guidance_is_not_staged(validation_result)
    test_staging_checks_data_stream_and_values(validation_result)
    test_catalog_id_collision_is_rejected(validation_result)
    test_profile_skip_reasons(validation_result)
    test_unloadable_control_file_fails_loudly(validation_result)
    test_bad_profiles_request_destroys_nothing(validation_result)
    test_rule_variable_mapping_lifecycle(validation_result)
    test_baseline_filter_is_per_requirement(validation_result)
    test_staging_consistency(validation_result)
    all_passed += len(validation_result.passed)
    all_failed += len(validation_result.failed)

    for product in products:
        result = run_product(product, args.gemara_dir, args.repo_root)
        all_passed += len(result.passed)
        all_failed += len(result.failed)

    print(f"\n{'='*60}")
    print(f"SUMMARY: {all_passed} passed, {all_failed} failed")
    print(f"{'='*60}")
    sys.exit(0 if all_failed == 0 else 1)


if __name__ == "__main__":
    main()
