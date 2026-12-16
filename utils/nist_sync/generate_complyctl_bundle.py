#!/usr/bin/env python3
"""
Generate a complyctl-compatible OCI bundle from Gemara export artifacts.

This script:
  1. Reads a Gemara ControlCatalog produced by export_to_gemara.py
  2. Generates a Gemara Policy YAML with SHORT CaC rule names in assessment-plans
     (the OpenSCAP provider adds the xccdf_org.ssgproject.content_rule_ prefix internally
     and compares short names against data stream rules after stripping the prefix)
  3. Optionally packages everything into a split-layer OCI artifact using oras and
     pushes it to a local OCI registry

The generated complytime.yaml includes a 'datastream' target variable pointing to the
product's SCAP data stream, bypassing the provider's OS auto-detection and ensuring
the correct content is always used regardless of the host OS.

Usage:
    # Generate policy YAML only (no registry needed)
    python3 utils/nist_sync/generate_complyctl_bundle.py --product rhel9

    # Package and push to a local registry
    python3 utils/nist_sync/generate_complyctl_bundle.py --product rhel9 --push

    # Use a specific rule subset (baseline filter)
    python3 utils/nist_sync/generate_complyctl_bundle.py --product rhel9 --baseline moderate

Prerequisites for --push:
    - oras CLI (https://oras.land) on PATH
    - A running OCI registry at 127.0.0.1:5000 (start with:
        podman run -d -p 5000:5000 --name registry docker.io/library/registry:2)
    - complyctl binary on PATH or in ~/.complytime/
"""

import argparse
import io
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, List

try:
    from ruamel.yaml import YAML
except ImportError:
    sys.stderr.write("Error: ruamel.yaml is required. Install with: pip install ruamel.yaml\n")
    sys.exit(1)

_SCRIPT_DIR = Path(__file__).parent
_REPO_ROOT = _SCRIPT_DIR.parent.parent

sys.path.insert(0, str(_SCRIPT_DIR))
from gemara.policy import RuleEntry, extract_rules_from_catalog, generate_policy  # noqa: E402
from gemara.yaml_output import configure_yaml  # noqa: E402

# OCI media types for complyctl v1.0.0-alpha.0 (go-gemara v0.0.1 split-layer format)
_MEDIA_TYPE_POLICY = "application/vnd.gemara.policy.v1+yaml"
_MEDIA_TYPE_CATALOG = "application/vnd.gemara.catalog.v1+yaml"
_ARTIFACT_TYPE = "application/vnd.gemara.bundle.v1"


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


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


def generate_complytime_yaml(
    product: str, registry_url: str, bundle_tag: str, base_profile: str = "cis"
) -> str:
    """Generate a ~/.complytime/complytime.yaml for this bundle.

    Format expected by complyctl v1.0.0-alpha.0:
    - http:// prefix triggers PlainHTTP mode in the OCI client
    - 'profile' variable: short XCCDF profile name (provider adds xccdf_org.ssgproject.content_profile_ prefix)
    - 'datastream' variable: explicit path to the SCAP data stream, bypassing OS auto-detection
      (the provider's findMatchingDatastream() may pick the wrong file on mixed-OS systems)
    """
    policy_id = f"nist-800-53-rev5-{product}"
    # complyctl appends :latest by default — strip any existing tag to avoid "latest:latest"
    bundle_ref = bundle_tag.split(":")[0]
    # Product-specific SCAP data stream path
    datastream = f"/usr/share/xml/scap/ssg/content/ssg-{product}-ds.xml"
    return f"""\
# complytime.yaml — complyctl v1.0.0-alpha.0 workspace configuration
policies:
  - url: {registry_url}/{bundle_ref}
    id: {policy_id}

targets:
  - id: local
    policies:
      - {policy_id}
    variables:
      profile: {base_profile}
      datastream: {datastream}
"""


def push_bundle(
    policy_path: Path,
    catalog_path: Path,
    registry_url: str,
    tag: str,
    verbose: bool = False,
) -> bool:
    """Package and push split-layer OCI bundle using oras."""
    oras = shutil.which("oras")
    if not oras:
        sys.stderr.write("ERROR: 'oras' not found on PATH. Install from https://oras.land\n")
        return False

    # oras reference must not include the http(s):// scheme — that's handled by --plain-http
    registry_host = registry_url.removeprefix("http://").removeprefix("https://")

    if verbose:
        print(f"  Pushing to {registry_host}/{tag}")

    # oras push with two layers, each with a distinct media type.
    # complyctl v1.0.0-alpha.0 (go-gemara v0.0.1) uses split-layer detection:
    #   layer[mediaType=policy]  → policy file
    #   layer[mediaType=catalog] → catalog file
    # Run from the output dir so oras sees relative paths (avoids path-validation error).
    cwd = policy_path.parent
    policy_rel = policy_path.name
    catalog_rel = catalog_path.name

    cmd = [
        oras, "push",
        "--plain-http",
        f"{registry_host}/{tag}",
        f"--artifact-type={_ARTIFACT_TYPE}",
        f"{policy_rel}:{_MEDIA_TYPE_POLICY}",
        f"{catalog_rel}:{_MEDIA_TYPE_CATALOG}",
    ]

    result = subprocess.run(cmd, cwd=str(cwd), capture_output=not verbose, text=True)
    if result.returncode != 0:
        sys.stderr.write(f"ERROR: oras push failed:\n{result.stderr}\n")
        return False

    if verbose:
        print(f"  Pushed successfully: {registry_host}/{tag}")
    return True


def _policy_line_count(output_dir: Path, product: str) -> int:
    """Return the line count of the already-written Policy YAML for the HOWTO summary."""
    policy_path = output_dir / f"{product}_policy.yaml"
    return policy_path.read_text(encoding="utf-8").count("\n")


def write_instructions(output_dir: Path, product: str, registry_url: str, bundle_tag: str) -> Path:
    """Write a HOWTO file with complyctl commands."""
    instructions = f"""\
# Testing the NIST 800-53 Gemara bundle with complyctl
# Generated: {_now_iso()}

## Prerequisites

1. Start a local OCI registry (if not already running):
   podman run -d -p 5000:5000 --name registry docker.io/library/registry:2

2. Ensure complyctl is on PATH:
   export PATH="$HOME/.complytime:$PATH"

3. Copy complytime.yaml to your config directory:
   cp {output_dir}/complytime.yaml ~/.complytime/complytime.yaml

## Run the tests

### Step 1: Pull the bundle
complyctl get

### Step 2: Generate tailored XCCDF (validates the Policy and provider)
complyctl generate

### Step 3: Run the scan (requires OpenSCAP installed)
complyctl scan

### Step 4: View results
complyctl report

## Bundle contents

  Policy:  {output_dir}/{product}_policy.yaml
           {_policy_line_count(output_dir, product)} lines
           assessment-plans use SHORT CaC rule names (provider adds XCCDF prefix internally)

  Catalog: {output_dir}/{product}_catalog.yaml (copy of build/gemara/{product}/control_catalog.yaml)
           Maps NIST controls → XCCDF rules (for traceability and reporting)

## Traceability

After the scan, use the MappingDocument to interpret results at the NIST control level:
  build/gemara/{product}/rules_mapping.yaml

Example: if 'accounts_tmout' PASSES, then NIST ac-2.5 is satisfied.
"""
    path = output_dir / "HOWTO.txt"
    path.write_text(instructions, encoding="utf-8")
    return path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Generate a complyctl-compatible OCI bundle from Gemara export artifacts",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument("--product", default="rhel9", help="Product to generate bundle for (default: rhel9)")
    parser.add_argument(
        "--gemara-dir",
        type=Path,
        default=_REPO_ROOT / "build" / "gemara",
        help="Directory containing gemara export output (default: build/gemara)",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("/tmp/complyctl-bundle"),
        help="Output directory for bundle files (default: /tmp/complyctl-bundle)",
    )
    parser.add_argument(
        "--registry",
        default="127.0.0.1:5000",
        help="OCI registry host:port (default: 127.0.0.1:5000)",
    )
    parser.add_argument(
        "--tag",
        default=None,
        help="OCI tag (default: nist-800-53-rev5-{product}:latest)",
    )
    parser.add_argument(
        "--baseline",
        choices=["low", "moderate", "high"],
        default=None,
        help="Filter rules to a NIST baseline (default: all automated rules)",
    )
    parser.add_argument(
        "--base-profile",
        default="cis",
        help=(
            "XCCDF base profile for tailoring (short name without xccdf_org.ssgproject.content_profile_ prefix). "
            "Must contain all assessment-plan rules of the selected baseline "
            "(they are the requirements whose applicability lists that baseline). "
            "(default: cis)"
        ),
    )
    parser.add_argument("--push", action="store_true", help="Push bundle to the OCI registry using oras")
    parser.add_argument("--verbose", action="store_true")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    product = args.product
    gemara_dir = args.gemara_dir
    output_dir = args.output_dir
    registry_url = f"http://{args.registry}"
    tag = args.tag or f"nist-800-53-rev5-{product}:latest"

    catalog_yaml_path = gemara_dir / product / "control_catalog.yaml"
    if not catalog_yaml_path.exists():
        sys.stderr.write(
            f"ERROR: {catalog_yaml_path} not found.\n"
            f"Run first: python3 utils/nist_sync/export_to_gemara.py --products {product}\n"
        )
        sys.exit(1)

    output_dir.mkdir(parents=True, exist_ok=True)
    baseline_note = f" (baseline: {args.baseline})" if args.baseline else " (all automated rules)"
    print(f"Generating complyctl bundle for {product}{baseline_note}")

    # Load catalog and extract rules
    print(f"  Reading {catalog_yaml_path}")
    catalog = load_yaml(catalog_yaml_path)
    catalog_id = catalog["metadata"]["id"]
    rules_with_controls: List[RuleEntry] = extract_rules_from_catalog(
        catalog, baseline=args.baseline, product=product
    )
    print(f"  Found {len(rules_with_controls)} unique CaC rules")
    print(f"  Base profile:  {args.base_profile} (XCCDF tailoring base)")

    # Generate Policy YAML
    policy = generate_policy(product, catalog_id, rules_with_controls)
    policy_path = output_dir / f"{product}_policy.yaml"
    dump_yaml(policy, policy_path)
    print(f"  Wrote Policy:  {policy_path}")
    print(f"    {len(rules_with_controls)} assessment-plans with short CaC rule names")

    # Copy catalog (complyctl needs it in the bundle for traceability)
    catalog_copy_path = output_dir / f"{product}_catalog.yaml"
    shutil.copy2(catalog_yaml_path, catalog_copy_path)
    print(f"  Wrote Catalog: {catalog_copy_path}")

    # Generate complytime.yaml
    complytime_yaml = generate_complytime_yaml(product, registry_url, tag, base_profile=args.base_profile)
    complytime_path = output_dir / "complytime.yaml"
    complytime_path.write_text(complytime_yaml, encoding="utf-8")
    print(f"  Wrote complytime.yaml: {complytime_path}")

    # Write HOWTO
    howto_path = write_instructions(output_dir, product, registry_url, tag)
    print(f"  Wrote HOWTO:   {howto_path}")

    if args.push:
        print(f"\nPushing to OCI registry: {registry_url}/{tag}")
        ok = push_bundle(
            policy_path,
            catalog_copy_path,
            registry_url,
            tag,
            verbose=args.verbose,
        )
        if ok:
            print("\n  Bundle pushed. Next steps:")
            print(f"    cp {complytime_path} ~/.complytime/complytime.yaml")
            print("    complyctl get")
            print("    complyctl generate")
            print("    complyctl scan")
        else:
            sys.exit(1)
    else:
        print(f"\nBundle files written to {output_dir}")
        print("To push to a local registry:")
        print("  podman run -d -p 5000:5000 --name registry docker.io/library/registry:2")
        print(f"  python3 utils/nist_sync/generate_complyctl_bundle.py --product {product} --push")
        print("\nThen test with complyctl:")
        print(f"  cp {complytime_path} ~/.complytime/complytime.yaml")
        print("  complyctl get && complyctl generate && complyctl scan")


if __name__ == "__main__":
    main()
