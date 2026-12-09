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

    # 5. Loading the extractor must not leave build-scripts on sys.path.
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
    test_rule_variable_mapping_lifecycle(validation_result)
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
