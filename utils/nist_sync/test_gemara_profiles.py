#!/usr/bin/env python3
"""
Tests for the profile-driven Gemara export (export_to_gemara.py --mode profiles).

Runs the real exporter for one profile into a temporary tree, then loads the
generated Policy and the ControlCatalog(s) it imports and verifies that:
  1. the profile's customizations are honored (unselected rule absent, variable
     overrides captured as parameters);
  2. the assessment-plan count matches the resolved selection exactly;
  3. EVERY assessment-plan requirement-id is covered by an imported catalog —
     the invariant complyctl relies on to resolve a plan (regression guard for
     CUI cross-policy references and multi-control-file / extra-rule profiles);
  4. variable parameters carry the resolved *value* the check uses, not the
     profile's option selector (e.g. var_password_pam_ucredit -> -1, not 1);
  5. the Policy advertises the same benchmark version as the catalog it imports,
     and catalog ids carry no version suffix (version lives in metadata.version).

Build first:  ./build_product rhel9   (or --datastream)

Usage:
    python3 utils/nist_sync/test_gemara_profiles.py
    python3 utils/nist_sync/test_gemara_profiles.py --product rhel9 --profile stig
    python3 utils/nist_sync/test_gemara_profiles.py --expect-var login_banner_text
"""

import argparse
import sys
import tempfile
from pathlib import Path

from ruamel.yaml import YAML

_SCRIPT_DIR = Path(__file__).parent
_REPO_ROOT = _SCRIPT_DIR.parent.parent
sys.path.insert(0, str(_SCRIPT_DIR))

from export_to_gemara import export_profiles_for_product  # noqa: E402
from gemara.builddata import BuildData  # noqa: E402
from gemara.profiles import read_resolved_profile  # noqa: E402


class Result:
    def __init__(self):
        self.failed = 0

    def check(self, cond, msg):
        print(f"  [{'PASS' if cond else 'FAIL'}] {msg}")
        if not cond:
            self.failed += 1


def _load_yaml(path: Path):
    return YAML().load(path.read_text())


def _catalog_req_ids(catalog) -> set:
    return {
        req.get("id")
        for ctrl in catalog.get("controls", [])
        for req in ctrl.get("assessment-requirements", [])
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--product", default="rhel9")
    ap.add_argument("--profile", default="stig")
    ap.add_argument("--unselected-rule", default="audit_rules_immutable_login_uids")
    ap.add_argument("--expect-var", default="var_password_pam_minlen")
    args = ap.parse_args()

    build_dir = _REPO_ROOT / "build"
    prof = build_dir / args.product / "profiles" / f"{args.profile}.profile"
    if not prof.exists():
        sys.stderr.write(
            f"ERROR: {prof} not found. Build first: ./build_product {args.product}\n"
        )
        sys.exit(3)

    r = Result()
    resolved = read_resolved_profile(prof)
    print(f"Profile: {resolved.name}  rules={len(resolved.rules)} "
          f"vars={len(resolved.variables)}  policies={resolved.policies}")

    # --- run the real exporter into a temp tree --------------------------
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp)
        export_profiles_for_product(
            args.product, _REPO_ROOT, build_dir, out,
            profiles_want={args.profile}, skip=set(),
            validate=True, verbose=False,
        )
        policies_dir = out / "governance" / "policies"
        catalogs_dir = out / "governance" / "catalogs"
        pid = f"{args.product}-{args.profile}".replace("_", "-")
        policy = _load_yaml(policies_dir / f"{pid}-policy.yaml")
        imported = {
            ref["reference-id"] for ref in policy["imports"]["catalogs"]
        }
        catalogs = {
            cid: _load_yaml(catalogs_dir / f"{cid}-catalog.yaml") for cid in imported
        }

    plans = policy["adherence"]["assessment-plans"]
    plan_ids = {p["id"] for p in plans}

    # --- customization fidelity ------------------------------------------
    print("\n[1] Customization fidelity")
    r.check(args.unselected_rule not in resolved.rules,
            f"unselected rule {args.unselected_rule!r} absent from resolved selection")
    r.check(args.unselected_rule not in plan_ids,
            "unselected rule absent from assessment-plans")
    r.check(len(plans) == len(resolved.rules),
            f"assessment-plan count matches resolved rules: {len(plans)}")

    # --- catalog coverage (the key invariant) -----------------------------
    print("\n[2] Catalog coverage")
    covered = set().union(*(_catalog_req_ids(c) for c in catalogs.values())) \
        if catalogs else set()
    uncovered = plan_ids - covered
    r.check(not uncovered,
            f"every assessment-plan requirement-id is covered by an imported "
            f"catalog (uncovered={len(uncovered)})")
    if uncovered:
        for rid in sorted(uncovered)[:8]:
            print(f"        uncovered: {rid}")

    # --- variable capture + value resolution ------------------------------
    print("\n[3] Variable parameters")
    build_data = BuildData(args.product, build_dir)
    params_by_var = {
        p["id"]: p
        for plan in plans
        for p in plan.get("parameters", [])
    }
    r.check(args.expect_var in params_by_var,
            f"variable {args.expect_var!r} captured as a plan parameter")

    # Every parameter value must be the resolved value, not the option selector.
    selectors = {}
    for k, v in resolved.variables:
        selectors.setdefault(k, v)
    mismatches = []
    for var, prm in params_by_var.items():
        sel = selectors.get(var)
        if sel is None:
            continue
        expected = build_data.resolve_variable_value(var, sel)
        got = (prm.get("accepted-values") or [None])[0]
        if got != expected:
            mismatches.append((var, sel, expected, got))
    r.check(not mismatches,
            f"parameter values are resolved to the check value, not the selector "
            f"({len(mismatches)} mismatched)")
    for var, sel, exp, got in mismatches[:8]:
        print(f"        {var}: selector={sel!r} expected={exp!r} got={got!r}")

    # --- version consistency ---------------------------------------------
    print("\n[4] Policy/catalog version consistency")
    refs = {ref["id"]: ref.get("version") for ref in policy["metadata"]["mapping-references"]}
    version_ok = True
    for cid, catalog in catalogs.items():
        cat_version = catalog["metadata"].get("version") or ""
        if (refs.get(cid) or "") != cat_version:
            version_ok = False
            print(f"        {cid}: ref={refs.get(cid)!r} catalog={cat_version!r}")
        if cat_version and cat_version in cid:
            version_ok = False
            print(f"        {cid}: id carries version suffix {cat_version!r}")
    r.check(version_ok,
            "each mapping-reference version matches its catalog, no version in id")

    print("\n" + "=" * 56)
    print(f"SUMMARY: {'FAILED' if r.failed else 'OK'} ({r.failed} failed)")
    print("=" * 56)
    sys.exit(1 if r.failed else 0)


if __name__ == "__main__":
    main()
