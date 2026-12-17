#!/usr/bin/env python3
"""
End-to-end test for the Gemara export pipeline (all frameworks, both modes).

Unlike test_gemara_profiles.py (deep checks on a few representative profiles)
this runs the REAL exporters for every shipped profile of each product and
audits the complete generated tree against the invariants complyctl depends on:

  1. coverage  — every assessment-plan requirement-id is declared by a catalog
     the Policy imports (otherwise complyctl cannot resolve the plan);
  2. uniqueness — no requirement id is declared twice within a catalog or by two
     catalogs of one Policy (complyctl rejects such bundles);
  3. values    — every parameter carries the resolved XCCDF value, never the
     profile's option selector (var_password_pam_ucredit=1 -> -1);
  4. hygiene   — hidden profiles are not exported; rule-level overrides
     (rule.role=unscored) never become requirement ids;
  5. versions  — each mapping-reference version matches its catalog.
  6. staging   — control-file mode: the staged tree's ids match the staged
     framework, and staging a DIFFERENT framework from the same export is
     refused (guards the stale build/gemara tree class of bug).
  7. CUE       — optional: `cue vet` against the upstream schema when cue is on
     PATH (skipped otherwise; the authoritative pinned run lives in
     export-to-gemara.yml and the complytime-policies CI).

Build first:  ./build_product rhel9 --datastream   (profiles mode needs it)

Usage:
    python3 utils/nist_sync/test_gemara_end_to_end.py
    python3 utils/nist_sync/test_gemara_end_to_end.py --products rhel9,fedora
"""

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Tuple

from ruamel.yaml import YAML

_SCRIPT_DIR = Path(__file__).parent
_REPO_ROOT = _SCRIPT_DIR.parent.parent
sys.path.insert(0, str(_SCRIPT_DIR))

from export_to_gemara import (  # noqa: E402
    DEFAULT_PROFILE_SKIP,
    export_profiles_for_product,
    export_product,
)
from gemara.builddata import (  # noqa: E402
    BuildData,
    is_rule_attribute_assignment,
    mentions_name,
)
from gemara.frameworks import get_framework  # noqa: E402
from gemara.policy import _rule_content_index  # noqa: E402
from gemara.profiles import read_resolved_profile, sanitize_id  # noqa: E402

_YAML = YAML()

# (export-and-stage framework, mismatched framework that must be refused).
# The first must have a control file for the product; the second only needs
# to be a registered framework, because staging fails on the id check before
# any control file is resolved.
DEFAULT_CONTROL_FRAMEWORKS: Dict[str, Tuple[str, str]] = {
    "rhel8": ("stig", "cis"),
    "rhel9": ("stig", "cis"),
    "rhel10": ("stig", "cis"),
    "fedora": ("cis", "anssi"),
}

PRODUCTS_WITH_GUIDANCE = ("rhel8", "rhel9", "rhel10", "fedora")


class Result:
    def __init__(self) -> None:
        self.failed = 0

    def check(self, cond: bool, msg: str, detail: str = "") -> None:
        print(f"  [{'PASS' if cond else 'FAIL'}] {msg}"
              + (f" — {detail}" if detail and not cond else ""))
        if not cond:
            self.failed += 1


# Independent copy of the remediation variable markers, deliberately NOT imported
# from gemara.builddata: the audit must not share the exporter's code, or a bug
# there would be invisible here.
_REMEDIATION_MARKER = re.compile(
    r"\((?:bash-populate|kickstart-populate|blueprint-populate|xccdf-var)"
    r"\s+([A-Za-z0-9_]+)\)"
)

# A rule refinement in a resolved profile: rule.role=unscored, rule.severity=info.
_REFINEMENT_RE = re.compile(
    r"^(?P<rule>[A-Za-z0-9_.-]+)\.(?P<attr>[A-Za-z]+)=(?P<value>.+)$"
)

# Parsed data streams, keyed by (build_dir, product): profile -> refinements.
_DS_REFINEMENTS: Dict[Tuple[str, str], Dict[str, Dict[Tuple[str, str], str]]] = {}


def _ds_profile_refinements(
    build_dir: Path, product: str
) -> Dict[str, Dict[Tuple[str, str], str]]:
    """Profile refinements from the built data stream: name -> {(rule, attr): value}.

    The tailoring the OpenSCAP provider generates extends the profile in the
    data stream, so these refine-rule elements are what makes a profile's
    rule.role=... / rule.severity=... selections take effect in a scan.
    """
    key = (str(build_dir), product)
    if key not in _DS_REFINEMENTS:
        found: Dict[str, Dict[Tuple[str, str], str]] = {}
        ds = build_dir / f"ssg-{product}-ds.xml"
        if ds.exists():
            text = ds.read_text(encoding="utf-8", errors="ignore")
            for pm in re.finditer(
                r'<xccdf-1\.2:Profile[^>]*content_profile_(?P<name>[^"]+)"[^>]*>'
                r"(?P<body>.*?)</xccdf-1\.2:Profile>",
                text, re.DOTALL,
            ):
                refs: Dict[Tuple[str, str], str] = {}
                for rm in re.finditer(
                    r"<xccdf-1\.2:refine-rule(?P<attrs>[^>]*)/>", pm.group("body")
                ):
                    attrs = dict(re.findall(r'([\w-]+)="([^"]*)"', rm.group("attrs")))
                    rule = attrs.get("idref", "").rsplit("content_rule_", 1)[-1]
                    for attr in ("role", "severity", "weight"):
                        if attr in attrs:
                            refs[(rule, attr)] = attrs[attr]
                if refs:
                    found[pm.group("name")] = refs
        _DS_REFINEMENTS[key] = found
    return _DS_REFINEMENTS[key]


class VariableTruth:
    """Which XCCDF variables each rule uses, read straight from the build.

    A variable belongs on a rule's assessment plan when the rule's check or any
    of its remediations uses it: the built OVAL (rule_variable_mapping.json),
    the rendered remediations' variable markers, or a whole-name mention in
    rule.yml. Computed independently of the exporter.
    """

    def __init__(self, product: str, build_dir: Path) -> None:
        self.product_dir = build_dir / product
        mapping = self.product_dir / "rule_variable_mapping.json"
        self.oval = json.loads(mapping.read_text()) if mapping.exists() else {}
        self.text = _rule_content_index()
        self._remediation: Dict[str, set] = {}

    def remediation(self, rule: str) -> set:
        if rule not in self._remediation:
            found: set = set()
            for base in ("fixes", "fixes_from_templates"):
                root = self.product_dir / base
                if not root.is_dir():
                    continue
                for language_dir in root.iterdir():
                    for path in language_dir.glob(f"{rule}.*"):
                        found |= set(_REMEDIATION_MARKER.findall(
                            path.read_text(encoding="utf-8", errors="ignore")))
            self._remediation[rule] = found
        return self._remediation[rule]

    def used(self, rule: str, candidates) -> set:
        content = self.text.get(rule, "")
        names = set(candidates)
        return (
            {v for v in self.oval.get(rule, []) if v in names}
            | {v for v in self.remediation(rule) if v in names}
            | {v for v in names if content and mentions_name(content, v)}
        )


def _load(path: Path) -> Any:
    return _YAML.load(path.read_text())


def _requirement_ids(catalog: Dict[str, Any]) -> List[str]:
    return [
        req.get("id")
        for ctrl in catalog.get("controls", [])
        for req in ctrl.get("assessment-requirements", [])
    ]


def audit_profiles_tree(
    product: str, out: Path, build_dir: Path, r: Result
) -> None:
    """Audits 1-5 over every policy generated by profiles mode."""
    policies_dir = out / "governance" / "policies"
    catalogs_dir = out / "governance" / "catalogs"
    prof_dir = build_dir / product / "profiles"

    # policy file name -> its resolved profile. Built from the profiles
    # themselves with the exporter's own naming (sanitize_id), never by
    # reversing it: a profile can legitimately contain a hyphen ('pci-dss'), and
    # a lossy reverse lookup silently skipped every value check for it.
    all_profiles = {p.stem: read_resolved_profile(p) for p in sorted(prof_dir.glob("*.profile"))}
    by_policy = {
        f"{sanitize_id(product)}-{sanitize_id(name)}-policy.yaml": profile
        for name, profile in all_profiles.items()
    }
    expected = {
        fname for fname, profile in by_policy.items()
        if profile.skip_reason(DEFAULT_PROFILE_SKIP) is None
    }
    policies = sorted(policies_dir.glob("*-policy.yaml"))
    generated = {pf.name for pf in policies}

    # Every eligible profile exported, nothing else (no hidden/test profile).
    r.check(generated == expected,
            f"{product}: exactly the exportable profiles were generated "
            f"({len(expected)} expected)",
            f"missing={sorted(expected - generated)[:4]} "
            f"unexpected={sorted(generated - expected)[:4]}")
    hidden_leaked = sorted(
        fname for fname, profile in by_policy.items()
        if profile.hidden and fname in generated
    )
    r.check(not hidden_leaked,
            f"{product}: hidden profiles not exported",
            f"leaked: {hidden_leaked}")

    catalog_cache: Dict[str, Dict[str, Any]] = {}

    def catalog(cid: str) -> Dict[str, Any]:
        if cid not in catalog_cache:
            catalog_cache[cid] = _load(catalogs_dir / f"{cid}-catalog.yaml")
        return catalog_cache[cid]

    build_data = BuildData(product, build_dir)
    truth = VariableTruth(product, build_dir)
    expected_params = 0
    missing_params: List[str] = []
    total_plans = 0
    uncovered = 0
    intra_dups = 0
    inter_overlaps = 0
    dotted = 0
    id_mismatch = 0
    rule_set_mismatch: List[str] = []
    unmatched: List[str] = []
    value_mismatches: List[str] = []
    refinement_mismatches: List[str] = []
    version_mismatches: List[str] = []

    for pf in policies:
        policy = _load(pf)
        plans = policy["adherence"]["assessment-plans"]
        plan_ids = [p["id"] for p in plans]
        # Coverage is about the id complyctl actually resolves.
        requirement_ids = [p["requirement-id"] for p in plans]
        total_plans += len(plans)
        id_mismatch += sum(1 for p in plans if p["id"] != p["requirement-id"])
        imported = [ref["reference-id"] for ref in policy["imports"]["catalogs"]]

        # 1. coverage
        covered = set()
        for cid in imported:
            covered |= set(_requirement_ids(catalog(cid)))
        uncovered += sum(1 for rid in requirement_ids if rid not in covered)

        # 2. uniqueness
        for cid in imported:
            ids = _requirement_ids(catalog(cid))
            if len(ids) != len(set(ids)):
                intra_dups += 1
        if len(imported) > 1:
            per_cat = [set(_requirement_ids(catalog(cid))) for cid in imported]
            if sum(len(s) for s in per_cat) != len(set().union(*per_cat)):
                inter_overlaps += 1

        # 4. hygiene (dotted overrides)
        dotted += sum(1 for rid in requirement_ids if is_rule_attribute_assignment(rid))

        # 5. versions
        refs = {
            ref["id"]: ref.get("version")
            for ref in policy["metadata"]["mapping-references"]
        }
        for cid in imported:
            cat_version = catalog(cid)["metadata"].get("version") or ""
            if (refs.get(cid) or "") != cat_version:
                version_mismatches.append(f"{pf.name}:{cid}")

        # 3. the plans ARE the profile's selection, with resolved values
        resolved = by_policy.get(pf.name)
        if resolved is None:
            unmatched.append(pf.name)
            continue
        if set(plan_ids) != set(resolved.rules):
            rule_set_mismatch.append(pf.name)
        selectors: Dict[str, str] = {}
        for var, sel in resolved.variables:
            selectors.setdefault(var, sel)
        # Every variable the profile sets that a selected rule's check OR
        # remediation uses must be a parameter of that rule's plan.
        plan_params = {p["id"]: {prm["id"] for prm in p.get("parameters", [])} for p in plans}
        # Rule refinements (rule.role=…, rule.severity=…) are deliberately not
        # carried in the Policy: the Gemara assessment-plan has no field for
        # them, and the scan does not need them there — the tailoring the
        # OpenSCAP provider generates extends this very profile in the data
        # stream, where the refinements live as refine-rule elements. Assert
        # that, so a refinement lost from the data stream fails loudly instead
        # of silently changing scan scoring or severity.
        ds_refs = _ds_profile_refinements(build_dir, product).get(resolved.name, {})
        plan_id_set = set(plan_ids)
        for entry in resolved.overrides:
            m = _REFINEMENT_RE.match(entry)
            if not m or m.group("rule") not in plan_id_set:
                continue  # not a refinement, or a refinement of an unselected rule
            rule, attr, value = m.groups()
            got = ds_refs.get((rule, attr))
            if got != value:
                refinement_mismatches.append(
                    f"{pf.name}:{rule}.{attr}={value} (data stream: {got!r})")
        for rule in resolved.rules:
            needed = truth.used(rule, selectors)
            expected_params += len(needed)
            for var in sorted(needed - plan_params.get(rule, set())):
                missing_params.append(f"{pf.name}:{rule}:{var}")
        for plan in plans:
            for prm in plan.get("parameters", []):
                sel = selectors.get(prm["id"])
                if sel is None:
                    continue
                expected_value = build_data.resolve_variable_value(prm["id"], sel)
                got = (prm.get("accepted-values") or [None])[0]
                if got != expected_value:
                    value_mismatches.append(
                        f"{pf.name}:{plan['id']}:{prm['id']}={sel!r}"
                        f" expected {expected_value!r} got {got!r}")

    r.check(not unmatched,
            f"{product}: every generated policy maps back to a resolved profile",
            f"no profile for {unmatched}")
    r.check(not rule_set_mismatch,
            f"{product}: every policy's plans equal its profile's selection",
            f"{rule_set_mismatch[:4]}")
    r.check(id_mismatch == 0,
            f"{product}: every plan id equals its requirement-id",
            f"{id_mismatch} plans differ")
    r.check(uncovered == 0,
            f"{product}: every requirement-id resolves to an imported catalog "
            f"({total_plans} plans)", f"{uncovered} uncovered")
    r.check(intra_dups == 0,
            f"{product}: no catalog declares a requirement id twice",
            f"{intra_dups} catalogs with duplicates")
    r.check(inter_overlaps == 0,
            f"{product}: no requirement id shared by two imported catalogs",
            f"{inter_overlaps} overlapping policies")
    r.check(dotted == 0,
            f"{product}: no rule-level override became a requirement id",
            f"{dotted} dotted ids")
    r.check(not missing_params,
            f"{product}: every variable a selected rule's check or remediation "
            f"uses is a plan parameter ({expected_params} expected)",
            f"{len(missing_params)} missing, e.g. {'; '.join(missing_params[:4])}")
    r.check(not value_mismatches,
            f"{product}: all parameter values are resolved values",
            "; ".join(value_mismatches[:5]))
    r.check(not refinement_mismatches,
            f"{product}: every rule refinement of a selected rule is in the "
            f"data stream's profile (the tailoring extends it)",
            "; ".join(refinement_mismatches[:4]))
    r.check(not version_mismatches,
            f"{product}: mapping-reference versions match their catalogs",
            "; ".join(version_mismatches[:5]))


def audit_control_file_staging(
    product: str, framework_a: str, framework_b: str, r: Result
) -> None:
    """Audit 6: control-file export + staging, including the refusal path."""
    import generate_policies_pr as gpp

    fw_a = get_framework(framework_a)
    fw_b = get_framework(framework_b)
    with tempfile.TemporaryDirectory() as tmp:
        gemara_dir = Path(tmp) / "gemara"
        try:
            export_product(
                product, _REPO_ROOT, None, gemara_dir,
                include_mapping=False,
                include_guidance=product in PRODUCTS_WITH_GUIDANCE,
                validate=True, gemara_schema=None, verbose=False, framework=fw_a,
            )
        except FileNotFoundError as exc:
            print(f"  [SKIP] no control file for {framework_a}/{product}: {exc}")
            return

        ok_out = Path(tmp) / "stage-ok"
        ok = gpp.stage_product(product, gemara_dir, ok_out, fw_a, False)
        r.check(ok, f"{product}: staging {framework_a} from a {framework_a} export succeeds")
        staged_catalog = ok_out / "governance" / "catalogs" / f"{fw_a.catalog_id(product)}-catalog.yaml"
        ids_match = (
            staged_catalog.exists()
            and _load(staged_catalog)["metadata"]["id"] == fw_a.catalog_id(product)
        )
        r.check(ids_match,
                f"{product}: staged catalog id matches the staged framework")
        if fw_a.reference_type != "nist":
            staged_guidance = (
                ok_out / "governance" / "guidance" / f"{fw_a.key}-{product}-guidance.yaml"
            )
            guidance_ok = (
                staged_guidance.exists()
                and _load(staged_guidance)["metadata"]["id"]
                == f"{fw_a.key}-{product}-guidance"
            )
            r.check(guidance_ok,
                    f"{product}: staged guidance id matches the staged framework")

        bad_out = Path(tmp) / "stage-bad"
        bad = gpp.stage_product(product, gemara_dir, bad_out, fw_b, False)
        r.check(not bad,
                f"{product}: staging {framework_b} from a {framework_a} export is refused")
        leaked = (
            list((bad_out / "governance").rglob("*.yaml"))
            if (bad_out / "governance").exists() else []
        )
        r.check(not leaked,
                f"{product}: nothing is staged on refusal", f"{len(leaked)} files")


def audit_nist_staging_variables(product: str, build_dir: Path, r: Result) -> None:
    """The staged NIST Policy carries every variable its rules use.

    A control file's var=value applies to every rule of the catalog that uses
    the variable (a rule is declared by one control, the variable may be set by
    another). Compared against the independent VariableTruth.
    """
    import generate_policies_pr as gpp
    from gemara.catalog import VARIABLE_TEXT_RE

    nist = get_framework("nist")
    build_data = BuildData(product, build_dir)
    truth = VariableTruth(product, build_dir)
    with tempfile.TemporaryDirectory() as tmp:
        gemara_dir = Path(tmp) / "gemara"
        try:
            export_product(
                product, _REPO_ROOT, None, gemara_dir, include_mapping=False,
                include_guidance=False, validate=False, gemara_schema=None,
                verbose=False, framework=nist,
            )
        except FileNotFoundError as exc:
            print(f"  [SKIP] no NIST control file for {product}: {exc}")
            return
        out = Path(tmp) / "staged"
        ok = gpp.stage_product(product, gemara_dir, out, nist, False, build_data=build_data)
        r.check(ok, f"{product}: NIST control-file staging succeeds")
        if not ok:
            return
        catalog = _load(gemara_dir / product / "control_catalog.yaml")
        policy = _load(out / "governance" / "policies" / f"{nist.catalog_id(product)}-policy.yaml")

    assigned = {
        match.group(1)
        for ctrl in catalog["controls"]
        for req in ctrl["assessment-requirements"]
        for match in [VARIABLE_TEXT_RE.match(req.get("text", ""))]
        if match
    }
    missing: List[str] = []
    expected = 0
    for plan in policy["adherence"]["assessment-plans"]:
        have = {prm["id"] for prm in plan.get("parameters", [])}
        needed = truth.used(plan["id"], assigned)
        expected += len(needed)
        missing += [f"{plan['id']}:{v}" for v in sorted(needed - have)]
    r.check(not missing,
            f"{product}: staged NIST policy carries every variable its rules use "
            f"({expected} expected)",
            f"{len(missing)} missing, e.g. {'; '.join(missing[:4])}")


def cue_vet_tree(root: Path, r: Result) -> None:
    """Audit 7: optional CUE validation of every yaml under root."""
    cue = shutil.which("cue")
    if cue is None:
        print("  [SKIP] cue not on PATH — CUE validation skipped")
        return
    definitions = {
        "ControlCatalog": "governance/catalogs",
        "Policy": "governance/policies",
        "GuidanceCatalog": "governance/guidance",
    }
    schema = "github.com/gemaraproj/gemara@v1.2.0"
    total = failed = 0
    for definition, subdir in definitions.items():
        directory = root / subdir
        if not directory.is_dir():
            continue
        for f in sorted(directory.rglob("*.yaml")):
            total += 1
            proc = subprocess.run(
                [cue, "vet", "-c", "-d", f"#{definition}", schema, str(f)],
                capture_output=True, text=True,
            )
            if proc.returncode != 0:
                failed += 1
                print(f"        CUE FAIL {f}: "
                      f"{(proc.stdout + proc.stderr).strip()[:200]}")
    if total:
        r.check(failed == 0,
                f"CUE validation passes ({total} files)", f"{failed} failed")


def run_product(product: str, build_dir: Path, r: Result) -> None:
    print(f"\n{'=' * 60}")
    print(f"Product: {product}")
    print(f"{'=' * 60}")

    prof_dir = build_dir / product / "profiles"
    if not prof_dir.is_dir():
        sys.stderr.write(
            f"ERROR: {prof_dir} not found. Build first: "
            f"./build_product {product} --datastream\n"
        )
        sys.exit(3)

    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "profiles"
        print("\n[1-5] profiles mode: export every shipped profile, audit the tree")
        export_profiles_for_product(
            product, _REPO_ROOT, build_dir, out,
            profiles_want=None, skip=set(DEFAULT_PROFILE_SKIP),
            validate=True, verbose=False,
        )
        audit_profiles_tree(product, out, build_dir, r)

        print("\n[6] control-file mode: export + staging consistency")
        fw_a, fw_b = DEFAULT_CONTROL_FRAMEWORKS.get(product, ("stig", "cis"))
        audit_control_file_staging(product, fw_a, fw_b, r)

        print("\n[6b] control-file mode: NIST staging carries every used variable")
        audit_nist_staging_variables(product, build_dir, r)

        print("\n[7] CUE (optional)")
        cue_vet_tree(out, r)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--products", default="rhel9,fedora")
    ap.add_argument("--build-dir", type=Path, default=_REPO_ROOT / "build")
    args = ap.parse_args()
    products = [p.strip() for p in args.products.split(",") if p.strip()]

    r = Result()
    for product in products:
        run_product(product, args.build_dir, r)

    print("\n" + "=" * 60)
    print(f"SUMMARY: {'FAILED' if r.failed else 'OK'} ({r.failed} failed)")
    print("=" * 60)
    sys.exit(1 if r.failed else 0)


if __name__ == "__main__":
    main()
