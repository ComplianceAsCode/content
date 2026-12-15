#!/usr/bin/env python3
"""
Tests for the profile-driven Gemara export (export_to_gemara.py --mode profiles).

Runs the real exporter for one or more profiles into a temporary tree, then
loads each generated Policy and the ControlCatalog(s) it imports and verifies:
  1. the profile's customizations are honored (plan set == resolved selection);
  2. EVERY assessment-plan requirement-id is covered by an imported catalog;
  3. no requirement id is declared by more than one imported catalog, and no
     catalog declares the same id twice (complyctl rejects both);
  4. variable parameters carry the resolved *value* the check uses, not the
     profile's option selector (var_password_pam_ucredit -> -1, not 1), and are
     captured whether the variable is used by OVAL or only by remediation;
  5. the Policy advertises the same benchmark version as the catalog it imports,
     and catalog ids carry no version suffix (version lives in metadata.version).

Build first:  ./build_product rhel9   (or --datastream)

Usage:
    python3 utils/nist_sync/test_gemara_profiles.py
    python3 utils/nist_sync/test_gemara_profiles.py --product rhel9 --profile stig
    python3 utils/nist_sync/test_gemara_profiles.py --profile stig --expect-var login_banner_text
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

# (rule, variable, profile selector). Regression cases for variables referenced
# only by remediation, which the OVAL-derived rule-variable mapping does not see.
EXPECTED_PARAMS = {
    "rhel9": {
        "stig": (
            ("accounts_password_pam_minlen", "var_password_pam_minlen", None),
            ("networkmanager_dns_mode", "var_networkmanager_dns_mode", "explicit_default"),
            # Remediation-only: the banner text is written by the fix, the
            # OVAL check reads login_banner_text instead.
            ("banner_etc_issue", "login_banner_contents", "dod_default"),
        ),
        "ospp": (
            ("enable_authselect", "var_authselect_profile", "minimal"),
        ),
    },
}

# (rule, variable) that must NOT be paired: a shorter variable name must not be
# matched inside a longer one (var_password_hashing_algorithm vs
# ..._pam) when pairing by rule.yml text.
UNEXPECTED_PARAMS = {
    "rhel9": {
        "cui_enhanced": (
            ("set_password_hashing_algorithm_passwordauth", "var_password_hashing_algorithm"),
            ("set_password_hashing_algorithm_libuserconf", "var_password_hashing_algorithm"),
        ),
    },
}

# (rule, variable, resolved value) with a LITERAL expected value, so the check
# is not circular with BuildData.resolve_variable_value.
LITERAL_VALUES = {
    "rhel9": {
        "stig": (
            ("accounts_password_pam_ucredit", "var_password_pam_ucredit", "-1"),
            ("accounts_tmout", "var_accounts_tmout", "600"),
            # Used only by the remediations (the check is an SCE script that
            # never reads it): invisible to the OVAL mapping and to rule.yml.
            ("crypto_policy_not_overridden", "var_system_crypto_policy", "FIPS"),
        ),
    },
}


class Result:
    def __init__(self):
        self.failed = 0

    def check(self, cond, msg, detail=""):
        print(f"  [{'PASS' if cond else 'FAIL'}] {msg}"
              + (f" — {detail}" if detail and not cond else ""))
        if not cond:
            self.failed += 1


def _load_yaml(path: Path):
    return YAML().load(path.read_text())


def _catalog_req_ids(catalog) -> list:
    """List (not set) of every assessment-requirement id a catalog declares.

    A list exposes duplicates: complyctl rejects a requirement id declared twice
    within a catalog or by two catalogs in the same bundle.
    """
    return [
        req.get("id")
        for ctrl in catalog.get("controls", [])
        for req in ctrl.get("assessment-requirements", [])
    ]


def test_profile(product: str, profile_name: str, expect_var, unselected_rule, r: Result) -> None:
    build_dir = _REPO_ROOT / "build"
    prof = build_dir / product / "profiles" / f"{profile_name}.profile"
    if not prof.exists():
        sys.stderr.write(
            f"ERROR: {prof} not found. Build first: ./build_product {product}\n"
        )
        sys.exit(3)

    resolved = read_resolved_profile(prof)
    print(f"\nProfile: {resolved.name}  rules={len(resolved.rules)} "
          f"vars={len(resolved.variables)}  policies={resolved.policies}")

    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp)
        export_profiles_for_product(
            product, _REPO_ROOT, build_dir, out,
            profiles_want={profile_name}, skip=set(),
            validate=True, verbose=False,
        )
        pid = f"{product}-{profile_name}".replace("_", "-")
        policy = _load_yaml(out / "governance" / "policies" / f"{pid}-policy.yaml")
        imported = [ref["reference-id"] for ref in policy["imports"]["catalogs"]]
        catalogs = {
            cid: _load_yaml(out / "governance" / "catalogs" / f"{cid}-catalog.yaml")
            for cid in imported
        }

    plans = policy["adherence"]["assessment-plans"]
    plan_ids = {p["id"] for p in plans}

    # --- customization fidelity ------------------------------------------
    print("\n[1] Customization fidelity")
    r.check(plan_ids == set(resolved.rules) and len(plans) == len(resolved.rules),
            f"assessment-plans are exactly the resolved selection ({len(plans)} rules)",
            f"missing={sorted(set(resolved.rules) - plan_ids)[:3]} "
            f"extra={sorted(plan_ids - set(resolved.rules))[:3]}")
    if unselected_rule:
        r.check((unselected_rule in resolved.rules) == (unselected_rule in plan_ids),
                f"rule {unselected_rule!r} presence matches the resolved selection")

    # --- catalog coverage + uniqueness -----------------------------------
    print("\n[2] Catalog coverage and uniqueness")
    req_ids_by_catalog = {cid: _catalog_req_ids(c) for cid, c in catalogs.items()}
    covered = {rid for ids in req_ids_by_catalog.values() for rid in ids}
    uncovered = plan_ids - covered
    r.check(not uncovered,
            f"every assessment-plan requirement-id is covered by an imported "
            f"catalog (uncovered={len(uncovered)})")
    for rid in sorted(uncovered)[:8]:
        print(f"        uncovered: {rid}")

    intra_dups = {
        cid: len(ids) - len(set(ids)) for cid, ids in req_ids_by_catalog.items()
        if len(ids) != len(set(ids))
    }
    r.check(not intra_dups,
            f"no catalog declares the same requirement-id twice ({intra_dups})")

    owners = {}
    for cid, ids in req_ids_by_catalog.items():
        for rid in set(ids):
            owners.setdefault(rid, []).append(cid)
    cross_dupes = {rid: cids for rid, cids in owners.items() if len(cids) > 1}
    r.check(not cross_dupes,
            f"no requirement-id is declared by more than one imported catalog "
            f"(dupes={len(cross_dupes)})")
    for rid, cids in sorted(cross_dupes.items())[:8]:
        print(f"        duplicate: {rid!r} declared by {cids}")

    # --- variable capture + value resolution ------------------------------
    print("\n[3] Variable parameters")
    build_data = BuildData(product, build_dir)
    params_by_var = {p["id"]: p for plan in plans for p in plan.get("parameters", [])}
    if expect_var:
        r.check(expect_var in params_by_var,
                f"variable {expect_var!r} captured as a plan parameter")

    plans_by_rule = {plan["id"]: plan for plan in plans}
    selectors = {}
    for k, v in resolved.variables:
        selectors.setdefault(k, v)
    for rule, var, selector in EXPECTED_PARAMS.get(product, {}).get(profile_name, ()):
        r.check(rule in plans_by_rule, f"rule {rule!r} is selected for {profile_name}")
        if selector is not None:
            r.check(selectors.get(var) == selector,
                    f"profile selects {var}={selector} (got {selectors.get(var)!r})")
        selected = selectors.get(var)
        if selected is None:
            continue
        expected_value = build_data.resolve_variable_value(var, selected)
        rule_params = {
            p["id"]: p for p in plans_by_rule.get(rule, {}).get("parameters", [])
        }
        got = rule_params.get(var, {}).get("accepted-values")
        r.check(got == [expected_value],
                f"{rule} captures {var}={expected_value!r} (got {got!r})")

    for rule, var in UNEXPECTED_PARAMS.get(product, {}).get(profile_name, ()):
        rule_vars = {
            p["id"] for p in plans_by_rule.get(rule, {}).get("parameters", [])
        }
        r.check(var not in rule_vars,
                f"{rule} does not capture {var} (whole-name match, not a substring)")

    for rule, var, expected in LITERAL_VALUES.get(product, {}).get(profile_name, ()):
        rule_params = {
            p["id"]: p for p in plans_by_rule.get(rule, {}).get("parameters", [])
        }
        got = rule_params.get(var, {}).get("accepted-values")
        r.check(got == [expected],
                f"{rule} resolves {var} to {expected!r} (got {got!r})")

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


def test_hidden_profiles(r: Result) -> None:
    """Hidden profiles are not in the data stream and must not be exported.

    Runs on the first built product that has any hidden profile (every product
    has the hidden ``default`` profile), so it is not skipped just because one
    particular product was not built.
    """
    build_dir = _REPO_ROOT / "build"
    for product in ("rhel8", "rhel9", "rhel10", "fedora"):
        prof_dir = build_dir / product / "profiles"
        if not prof_dir.is_dir():
            continue
        hidden = {
            p.stem for p in prof_dir.glob("*.profile")
            if read_resolved_profile(p).hidden
        }
        if hidden:
            break
    else:
        print("\n[SKIP] hidden-profile check: no built product has a hidden profile")
        return

    print(f"\n[5] Hidden profiles skipped ({product})")
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp)
        export_profiles_for_product(
            product, _REPO_ROOT, build_dir, out,
            profiles_want=None, skip=set(), validate=False, verbose=False,
        )
        policies = {p.name for p in (out / "governance" / "policies").glob("*-policy.yaml")}
    leaked = sorted(
        f"{product}-{name.replace('_', '-')}-policy.yaml"
        for name in hidden
        if f"{product}-{name.replace('_', '-')}-policy.yaml" in policies
    )
    r.check(not leaked,
            f"hidden profiles not exported ({len(hidden)} hidden in {product})",
            f"leaked={leaked}")


def test_subset_run_cleans_own_outputs(r: Result) -> None:
    """A --profiles subset run must not leave a profile's old outputs behind.

    The output directory is reused between runs. If a profile used to need a
    merged per-profile catalog and no longer does, that catalog (plus the old
    policy and bundle) used to linger and get staged next to the new ones.
    """
    build_dir = _REPO_ROOT / "build"
    if not (build_dir / "rhel9" / "profiles" / "stig.profile").exists():
        print("\n[SKIP] subset-run cleanup check: rhel9 not built")
        return

    print("\n[6] Subset run drops the profile's own stale outputs")
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp)
        catalogs = out / "governance" / "catalogs"
        policies = out / "governance" / "policies"
        bundles = out / "bundles"
        for directory in (catalogs, policies, bundles):
            directory.mkdir(parents=True)
        # stig uses the shared stig-rhel9 catalog, so a per-profile merged
        # rhel9-stig catalog can only be left over from an older layout.
        stale_catalog = catalogs / "rhel9-stig-catalog.yaml"
        stale_policy = policies / "rhel9-stig-policy.yaml"
        stale_bundle = bundles / "rhel9-stig.yaml"
        bystander = policies / "rhel9-unrelated-policy.yaml"
        for stale in (stale_catalog, stale_policy, stale_bundle):
            stale.write_text("stale", encoding="utf-8")
        bystander.write_text("keep", encoding="utf-8")

        export_profiles_for_product(
            "rhel9", _REPO_ROOT, build_dir, out,
            profiles_want={"stig"}, skip=set(), validate=False, verbose=False,
        )

        r.check(not stale_catalog.exists(),
                "stale per-profile catalog from an older layout is removed")
        r.check(stale_policy.read_text(encoding="utf-8") != "stale",
                "stale policy is rewritten")
        bundle_text = stale_bundle.read_text(encoding="utf-8")
        r.check(bundle_text != "stale" and "rhel9-stig-catalog" not in bundle_text,
                "stale bundle is rewritten and no longer references the old catalog")
        r.check(bystander.read_text(encoding="utf-8") == "keep",
                "another profile's files are left untouched")
        # stig_gui shares the stig-rhel9 catalog that this run rewrites; leaving
        # its Policy from an earlier run would pair it with the new catalog.
        r.check((policies / "rhel9-stig-gui-policy.yaml").exists(),
                "a profile sharing the rewritten catalog is regenerated too")


def test_bad_profile_request_fails_cleanly(r: Result) -> None:
    """Naming a profile that cannot be exported is an error, not a silent no-op."""
    import os
    import subprocess

    if not (_REPO_ROOT / "build" / "rhel9" / "profiles" / "stig.profile").exists():
        print("\n[SKIP] profile-request check: rhel9 not built")
        return
    print("\n[7] Invalid --profiles requests fail without touching the output")
    script = _SCRIPT_DIR / "export_to_gemara.py"
    for name, why in (
        ("definitely_not_a_profile", "an unknown profile"),
        ("default", "a hidden profile excluded from export"),
    ):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            keep = out / "governance" / "policies" / "rhel9-stig-policy.yaml"
            keep.parent.mkdir(parents=True)
            keep.write_text("previous output", encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, str(script), "--mode", "profiles", "--products",
                 "rhel9", "--profiles", name, "--output-dir", str(out)],
                capture_output=True, text=True, env=os.environ.copy(),
            )
            r.check(
                proc.returncode != 0 and keep.read_text(encoding="utf-8") == "previous output",
                f"{why} fails and leaves the previous output alone",
                f"rc={proc.returncode}",
            )


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--product", default="rhel9")
    ap.add_argument("--profile", help="test one profile (default: STIG, OSPP and BSI on rhel9)")
    ap.add_argument("--unselected-rule", default="audit_rules_immutable_login_uids")
    ap.add_argument("--expect-var", help="additionally require this variable in any plan")
    args = ap.parse_args()

    profiles = [args.profile] if args.profile else (
        ["stig", "ospp", "bsi", "cui_enhanced"] if args.product == "rhel9" else ["stig"]
    )
    r = Result()
    for profile_name in profiles:
        test_profile(args.product, profile_name, args.expect_var,
                     args.unselected_rule, r)
    test_hidden_profiles(r)
    test_subset_run_cleans_own_outputs(r)
    test_bad_profile_request_fails_cleanly(r)

    print("\n" + "=" * 56)
    print(f"SUMMARY: {'FAILED' if r.failed else 'OK'} ({r.failed} failed)")
    print("=" * 56)
    sys.exit(1 if r.failed else 0)


if __name__ == "__main__":
    main()
