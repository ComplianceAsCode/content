#!/usr/bin/env python3
"""
Stage Gemara artifacts for a PR to complytime/complytime-policies.

Reads the Gemara export output (ControlCatalog, GuidanceCatalog) and generates
a directory tree matching the complytime-policies repository layout:

    output-dir/
    ├── bundles/
    │   └── nist-800-53-rev5-{product}.yaml        # bundle manifest
    ├── governance/
    │   ├── catalogs/
    │   │   ├── nist-800-53-rev5-{product}-catalog.yaml   # combined, used by the Policy
    │   │   └── nist-800-53/{product}/nist-800-53-{product}/
    │   │       └── nist-800-53-rev5-{product}-{family}-catalog.yaml  # split by NIST family
    │   ├── guidance/
    │   │   └── nist-800-53-rev5-guidance.yaml      # shared across products
    │   └── policies/
    │       └── nist-800-53-rev5-{product}-policy.yaml

Optionally opens a PR on a local clone of complytime-policies via `gh pr create`.

Usage:
    # Stage files only
    python3 utils/nist_sync/generate_policies_pr.py --products rhel9

    # Stage and copy into a local clone, then create PR
    python3 utils/nist_sync/generate_policies_pr.py \\
        --products rhel9 \\
        --policies-repo ~/complytime-policies \\
        --create-pr
"""

import argparse
import io
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, List, Optional

try:
    from ruamel.yaml import YAML
except ImportError:
    sys.stderr.write("Error: ruamel.yaml is required. Install with: pip install ruamel.yaml\n")
    sys.exit(1)

_SCRIPT_DIR = Path(__file__).parent
_REPO_ROOT = _SCRIPT_DIR.parent.parent

sys.path.insert(0, str(_SCRIPT_DIR))
from gemara.builddata import BuildData, ensure_rule_variable_mapping  # noqa: E402
from gemara.frameworks import Framework, get_framework, known_frameworks  # noqa: E402
from gemara.policy import extract_rules_from_catalog, generate_policy  # noqa: E402
from gemara.schema import validate_policy  # noqa: E402
from gemara.yaml_output import configure_yaml  # noqa: E402


def _yaml() -> YAML:
    return configure_yaml(YAML())


def load_yaml(path: Path) -> Any:
    y = _yaml()
    with open(path) as f:
        return y.load(f)


def dump_yaml(data: Any, path: Path) -> None:
    y = _yaml()
    buf = io.StringIO()
    y.dump(data, buf)
    path.write_text(buf.getvalue(), encoding="utf-8")


def policy_id_for(framework: Framework, product: str) -> str:
    return framework.catalog_id(product)


def stage_product(
    product: str,
    gemara_dir: Path,
    output_dir: Path,
    framework: Framework,
    has_shared_guidance: bool,
    build_data: Optional[BuildData] = None,
    allow_unresolved_values: bool = False,
) -> bool:
    """Stage one product's artifacts into complytime-policies layout.

    Guidance handling depends on the framework:
      * NIST — a single shared GuidanceCatalog (staged once by stage_guidance).
      * other — a per-product GuidanceCatalog synthesized from the control file
        and emitted next to the catalog by export_to_gemara.py.
    """
    catalog_path = gemara_dir / product / "control_catalog.yaml"
    if not catalog_path.exists():
        sys.stderr.write(
            f"ERROR: {catalog_path} not found.\n"
            f"Run first: python3 utils/nist_sync/export_to_gemara.py "
            f"--framework {_fw_cli_name(framework)} --products {product}\n"
        )
        return False

    pid = policy_id_for(framework, product)
    catalog = load_yaml(catalog_path)
    catalog_id = catalog["metadata"]["id"]
    version = catalog["metadata"].get("version") or None

    # Consistency: the export in gemara_dir must belong to the framework being
    # staged. Both frameworks write to the same build/gemara/<product>/ paths,
    # so staging cis right after a stig export would otherwise copy STIG
    # artifacts into CIS filenames (catalog id, guidance id, mapping-ref and
    # split-catalog names would all disagree with the staged file names).
    if catalog_id != pid:
        sys.stderr.write(
            f"ERROR: {catalog_path} holds a {catalog_id!r} export, but staging "
            f"{pid!r}. Re-run the export for this framework first:\n"
            f"  python3 utils/nist_sync/export_to_gemara.py "
            f"--framework {_fw_cli_name(framework)} --products {product}\n"
        )
        return False

    # A variable assignment in a control file names an option key ("15_min"),
    # but the scanner needs the value the check uses (900). The values come from
    # the product's build; without it the raw key would be published as the
    # value. Refuse that unless explicitly allowed.
    has_variables = any(
        req.get("text", "").startswith("Variable '")
        for ctrl in catalog.get("controls", [])
        for req in ctrl.get("assessment-requirements", [])
    )
    if (
        build_data is not None
        and has_variables
        and not build_data.variable_definitions()
        and not allow_unresolved_values
    ):
        sys.stderr.write(
            f"ERROR: {product} has no build output "
            f"({build_data.build_dir / product / 'values'}), so variable option "
            f"keys such as '15_min' cannot be resolved to their values and would "
            f"be staged as-is.\n"
            f"Build it first:  ./build_product {product} --datastream\n"
            f"or pass --allow-unresolved-values to stage the raw option keys.\n"
        )
        return False

    rules_with_controls = extract_rules_from_catalog(
        catalog, product=product, build_data=build_data
    )

    # A plan for a rule the product's data stream does not ship cannot be
    # scanned. The control file lists every rule the benchmark could ever use,
    # across platforms and releases, so keep only what this product can run.
    shipped = build_data.datastream_rules() if build_data is not None else None
    if shipped is not None:
        shipped_set = set(shipped)
        unavailable = [r[0] for r in rules_with_controls if r[0] not in shipped_set]
        if unavailable:
            rules_with_controls = [r for r in rules_with_controls if r[0] in shipped_set]
            listed = ", ".join(unavailable[:6]) + (", ..." if len(unavailable) > 6 else "")
            print(f"  [{product.upper()}] Dropped {len(unavailable)} rule(s) not in the "
                  f"{product} data stream: {listed}")
    elif build_data is not None:
        print(f"  [{product.upper()}] WARNING: no data stream built, cannot check that "
              f"every staged rule exists in {product}")

    print(f"\n  [{product.upper()}] {len(rules_with_controls)} rules extracted from catalog")

    catalogs_dir = output_dir / "governance" / "catalogs"
    policies_dir = output_dir / "governance" / "policies"
    guidance_dir = output_dir / "governance" / "guidance"
    bundles_dir = output_dir / "bundles"
    for d in (catalogs_dir, policies_dir, bundles_dir):
        d.mkdir(parents=True, exist_ok=True)

    # Resolve this product's guidance layer.
    guidance_id = None
    guidance_url = None
    guidance_layer = None
    if framework.reference_type == "nist":
        if has_shared_guidance:
            guidance_id = framework.guidance_id()
            guidance_url = f"file://../guidance/{guidance_id}.yaml"
            guidance_layer = f"governance/guidance/{guidance_id}.yaml"
    else:
        per_product_guidance = gemara_dir / product / "guidance_catalog.yaml"
        if per_product_guidance.exists():
            guidance_id = f"{framework.key}-{product}-guidance"
            staged_guidance = load_yaml(per_product_guidance)
            staged_guidance_id = (staged_guidance.get("metadata") or {}).get("id")
            staged_guidance_version = (staged_guidance.get("metadata") or {}).get("version") or None
            if staged_guidance_version != version:
                sys.stderr.write(
                    f"ERROR: {per_product_guidance} is version "
                    f"{staged_guidance_version!r} but its catalog is "
                    f"{version!r}: stale guidance from an earlier export. "
                    f"Re-run the export for this framework first:\n"
                    f"  python3 utils/nist_sync/export_to_gemara.py "
                    f"--framework {_fw_cli_name(framework)} --products {product}\n"
                )
                return False
            if staged_guidance_id != guidance_id:
                sys.stderr.write(
                    f"ERROR: {per_product_guidance} holds a "
                    f"{staged_guidance_id!r} guidance catalog, but staging "
                    f"{guidance_id!r}. Re-run the export for this framework "
                    f"first:\n"
                    f"  python3 utils/nist_sync/export_to_gemara.py "
                    f"--framework {_fw_cli_name(framework)} --products {product}\n"
                )
                return False
            guidance_dir.mkdir(parents=True, exist_ok=True)
            guidance_dest = guidance_dir / f"{guidance_id}.yaml"
            shutil.copy2(per_product_guidance, guidance_dest)
            guidance_url = f"file://../guidance/{guidance_id}.yaml"
            guidance_layer = f"governance/guidance/{guidance_id}.yaml"
            print(f"  [{product.upper()}] Guidance: {guidance_dest.relative_to(output_dir)}")

    catalog_url = f"file://../catalogs/{pid}-catalog.yaml"

    policy = generate_policy(
        product, catalog_id, rules_with_controls,
        guidance_id=guidance_id,
        catalog_url=catalog_url,
        guidance_url=guidance_url,
        framework=framework,
        version=version,
    )

    errors = validate_policy(policy)
    if errors:
        sys.stderr.write("ERROR: Generated Policy failed validation:\n")
        for e in errors:
            sys.stderr.write(f"  - {e}\n")
        return False

    catalog_dest = catalogs_dir / f"{pid}-catalog.yaml"
    shutil.copy2(catalog_path, catalog_dest)
    print(f"  [{product.upper()}] Catalog:  {catalog_dest.relative_to(output_dir)}")

    by_group_dir = gemara_dir / product / "by_group"
    if by_group_dir.is_dir():
        split_dir = catalogs_dir / framework.key / product / f"{framework.key}-{product}"
        split_dir.mkdir(parents=True, exist_ok=True)
        fam_files = sorted(by_group_dir.glob("*.yaml"))
        # Split catalogs are named "<framework.key>-<product>-<group>-catalog.yaml"
        # by the export; anything else means the tree belongs to another framework.
        expected_prefix = f"{framework.key}-{product}-"
        foreign = [f.name for f in fam_files if not f.name.startswith(expected_prefix)]
        if foreign:
            sys.stderr.write(
                f"ERROR: {by_group_dir} holds split catalogs from another "
                f"framework (e.g. {foreign[0]}), but staging {pid!r}. Re-run "
                f"the export for this framework first:\n"
                f"  python3 utils/nist_sync/export_to_gemara.py "
                f"--framework {_fw_cli_name(framework)} --products {product}\n"
            )
            return False
        for fam_file in fam_files:
            shutil.copy2(fam_file, split_dir / fam_file.name)
        print(f"  [{product.upper()}] Split catalogs: {split_dir.relative_to(output_dir)}/ ({len(fam_files)} files)")

    policy_dest = policies_dir / f"{pid}-policy.yaml"
    dump_yaml(policy, policy_dest)
    print(f"  [{product.upper()}] Policy:   {policy_dest.relative_to(output_dir)}")

    layers = []
    if guidance_layer:
        layers.append(guidance_layer)
    layers.append(f"governance/catalogs/{pid}-catalog.yaml")
    layers.append(f"governance/policies/{pid}-policy.yaml")

    bundle_manifest = {"layers": layers}
    bundle_dest = bundles_dir / f"{pid}.yaml"
    dump_yaml(bundle_manifest, bundle_dest)
    print(f"  [{product.upper()}] Bundle:   {bundle_dest.relative_to(output_dir)}")

    return True


def stage_guidance(gemara_dir: Path, output_dir: Path, framework: Framework) -> bool:
    """Copy the shared (NIST) GuidanceCatalog if it exists.

    Non-NIST frameworks use per-product guidance staged in stage_product.
    """
    if framework.reference_type != "nist":
        return False

    guidance_path = gemara_dir / "guidance_catalog.yaml"
    if not guidance_path.exists():
        print("  [GUIDANCE] Not found — bundles will omit the guidance layer")
        return False

    shared_guidance = load_yaml(guidance_path)
    shared_guidance_id = (shared_guidance.get("metadata") or {}).get("id")
    if shared_guidance_id != framework.guidance_id():
        sys.stderr.write(
            f"ERROR: {guidance_path} holds a {shared_guidance_id!r} guidance "
            f"catalog, but staging {framework.guidance_id()!r}. Re-run the "
            f"export for this framework first:\n"
            f"  python3 utils/nist_sync/export_to_gemara.py "
            f"--framework {_fw_cli_name(framework)} --products <products>\n"
        )
        sys.exit(1)

    guidance_dir = output_dir / "governance" / "guidance"
    guidance_dir.mkdir(parents=True, exist_ok=True)
    dest = guidance_dir / f"{framework.guidance_id()}.yaml"
    shutil.copy2(guidance_path, dest)
    print(f"  [GUIDANCE] {dest.relative_to(output_dir)}")
    return True


def _fw_cli_name(framework: Framework) -> str:
    """Best-effort reverse lookup of the --framework CLI name for messages."""
    return "nist" if framework.reference_type == "nist" else framework.key


def copy_to_repo(output_dir: Path, policies_repo: Path) -> None:
    """Copy staged files into a local clone of complytime-policies."""
    for subdir in ("bundles", "governance"):
        src = output_dir / subdir
        if not src.exists():
            continue
        for src_file in src.rglob("*"):
            if src_file.is_dir():
                continue
            rel = src_file.relative_to(output_dir)
            dest_file = policies_repo / rel
            dest_file.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src_file, dest_file)
            print(f"  Copied: {rel}")


def create_pr(
    policies_repo: Path,
    products: List[str],
    framework: Framework,
    branch_name: Optional[str] = None,
) -> bool:
    """Create a PR on the complytime-policies repo via gh CLI."""
    gh = shutil.which("gh")
    if not gh:
        sys.stderr.write("ERROR: 'gh' CLI not found on PATH. Install from https://cli.github.com\n")
        return False

    if not branch_name:
        short_sha = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=str(_REPO_ROOT), capture_output=True, text=True,
        ).stdout.strip()
        branch_name = f"update/{framework.key}-from-content-{short_sha}"

    fw = framework.short_name
    products_str = ", ".join(p.upper() for p in products)

    subprocess.run(
        ["git", "checkout", "-b", branch_name],
        cwd=str(policies_repo), check=True,
    )
    subprocess.run(
        ["git", "add", "-A"],
        cwd=str(policies_repo), check=True,
    )

    result = subprocess.run(
        ["git", "diff", "--cached", "--quiet"],
        cwd=str(policies_repo),
    )
    if result.returncode == 0:
        print("\n  No changes to commit — complytime-policies is already up to date.")
        return True

    guidance_note = (
        "GuidanceCatalog (shared)" if framework.reference_type == "nist"
        else "GuidanceCatalog (per product)"
    )
    subprocess.run(
        ["git", "commit", "-m",
         f"chore: update {fw} artifacts for {products_str}\n\n"
         f"Generated from ComplianceAsCode/content gemara branch."],
        cwd=str(policies_repo), check=True,
    )
    subprocess.run(
        ["git", "push", "-u", "origin", branch_name],
        cwd=str(policies_repo), check=True,
    )

    pr_body = (
        "## Summary\n\n"
        f"Update {fw} Gemara artifacts for: {products_str}.\n\n"
        "Generated by `generate_policies_pr.py` from "
        "[ComplianceAsCode/content](https://github.com/ComplianceAsCode/content).\n\n"
        "### Artifacts updated\n\n"
        "- ControlCatalog (per product)\n"
        f"- {guidance_note}\n"
        "- Policy (per product)\n"
        "- Bundle manifests (per product)\n\n"
        "### Verification\n\n"
        "- [ ] CUE schema validation passes\n"
        "- [ ] `gemara-publish-action` can assemble bundles\n"
    )

    subprocess.run(
        [gh, "pr", "create",
         "--title", f"Update {fw} artifacts for {products_str}",
         "--body", pr_body],
        cwd=str(policies_repo), check=True,
    )
    print("\n  PR created successfully.")
    return True


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Stage Gemara artifacts for a PR to complytime-policies",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument(
        "--framework",
        default="nist",
        choices=known_frameworks(),
        help="Compliance framework to stage (default: %(default)s). "
             "Must match the framework used for export_to_gemara.py.",
    )
    parser.add_argument(
        "--products",
        default="rhel9",
        help="Comma-separated product list (default: rhel9)",
    )
    parser.add_argument(
        "--gemara-dir",
        type=Path,
        default=_REPO_ROOT / "build" / "gemara",
        help="Directory containing gemara export output (default: build/gemara)",
    )
    parser.add_argument(
        "--build-dir",
        type=Path,
        default=_REPO_ROOT / "build",
        help="Build directory with values/ and rule_variable_mapping.json, used to "
             "resolve variable selectors to values (default: build)",
    )
    parser.add_argument(
        "--allow-unresolved-values",
        action="store_true",
        help="Stage a product that has no build output even though that publishes "
             "raw variable option keys (e.g. '15_min') instead of their values",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("/tmp/policies-staging"),
        help="Staging directory for the generated layout (default: /tmp/policies-staging)",
    )
    parser.add_argument(
        "--policies-repo",
        type=Path,
        default=None,
        help="Path to a local clone of complytime-policies (copies staged files there)",
    )
    parser.add_argument(
        "--create-pr",
        action="store_true",
        help="Create a PR on the policies repo via gh CLI (requires --policies-repo)",
    )
    parser.add_argument(
        "--branch",
        default=None,
        help="Branch name for the PR (default: update/nist-800-53-from-content-SHORTSHA)",
    )
    parser.add_argument("--verbose", action="store_true")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    products = [p.strip() for p in args.products.split(",") if p.strip()]
    gemara_dir = args.gemara_dir
    output_dir = args.output_dir

    if args.create_pr and not args.policies_repo:
        sys.stderr.write("ERROR: --create-pr requires --policies-repo\n")
        sys.exit(1)

    if output_dir.exists():
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True)

    framework = get_framework(args.framework)

    print("Staging Gemara artifacts for complytime-policies PR")
    print(f"  Framework: {args.framework} ({framework.key})")
    print(f"  Products: {', '.join(products)}")
    print(f"  Source:   {gemara_dir}")
    print(f"  Output:   {output_dir}")

    has_guidance = stage_guidance(gemara_dir, output_dir, framework)

    all_ok = True
    for product in products:
        # The rule-variable mapping is a full-build artifact; a --datastream
        # build does not emit it. Create it on demand so variable pairing uses
        # the rules' actual check dependencies instead of rule.yml text only.
        try:
            ensure_rule_variable_mapping(product, args.build_dir)
        except RuntimeError as exc:
            sys.stderr.write(f"ERROR: {exc}\n")
            all_ok = False
            continue
        ok = stage_product(
            product, gemara_dir, output_dir, framework, has_guidance,
            build_data=BuildData(product, args.build_dir),
            allow_unresolved_values=args.allow_unresolved_values,
        )
        if not ok:
            all_ok = False

    if not all_ok:
        sys.stderr.write("\nERROR: Some products failed. Fix errors and retry.\n")
        sys.exit(1)

    print("\nStaged files:")
    for f in sorted(output_dir.rglob("*")):
        if f.is_file():
            print(f"  {f.relative_to(output_dir)}")

    if args.policies_repo:
        print(f"\nCopying to {args.policies_repo} ...")
        copy_to_repo(output_dir, args.policies_repo)

        if args.create_pr:
            print("\nCreating PR ...")
            create_pr(args.policies_repo, products, framework, branch_name=args.branch)

    print("\nDone.")


if __name__ == "__main__":
    main()
