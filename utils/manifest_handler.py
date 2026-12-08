#!/usr/bin/env python3

"""Read a build manifest that lists the products and profiles to build.

Example manifest:

    products:
      - name: ocp4
        profiles: [cis, stig]
      - name: rhcos4        # no "profiles": build every profile

The manifest is validated against products/<product>/profiles/. The result is
either the list of products or the CMake definitions that restrict each
product to its listed profiles.
"""

import argparse
import sys
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent


def _available_profiles(repo_root, product):
    profiles_dir = repo_root / "products" / product / "profiles"
    return {p.stem for p in profiles_dir.glob("*.profile")}


def _normalize_profiles(product, profiles):
    if profiles is None or profiles == "all":
        return []
    if not isinstance(profiles, list) or not profiles or not all(
            isinstance(p, str) for p in profiles):
        raise ValueError(
            "Product '%s': 'profiles' must be a non-empty list of profile IDs; "
            "omit it or use 'all' to build every profile" % product)
    return profiles


def load_manifest(path, repo_root=REPO_ROOT):
    """Return {product: [profile IDs]} from the manifest at path.

    An empty list means that the product is not restricted to any profile.
    Raise ValueError if the manifest is malformed or names an unknown product
    or profile.
    """
    with open(path, "r") as f:
        manifest = yaml.safe_load(f)

    entries = manifest.get("products") if isinstance(manifest, dict) else None
    if not isinstance(entries, list) or not entries:
        raise ValueError("Manifest must contain a non-empty 'products' list")

    selection = {}
    for entry in entries:
        name = entry.get("name") if isinstance(entry, dict) else None
        if not isinstance(name, str) or not name:
            raise ValueError("Each product entry must have a 'name'")
        if name in selection:
            raise ValueError("Product '%s' is listed more than once" % name)
        if not (repo_root / "products" / name / "product.yml").is_file():
            raise ValueError("Product '%s' not found in products/" % name)

        profiles = _normalize_profiles(name, entry.get("profiles"))
        available = _available_profiles(repo_root, name)
        for profile in profiles:
            if profile not in available:
                raise ValueError(
                    "Profile '%s' not found in product '%s'. Available profiles: %s"
                    % (profile, name, ", ".join(sorted(available))))
        selection[name] = profiles
    return selection


def cmake_args(selection):
    """Return one -DSSG_PRODUCT_<PRODUCT>_ENABLED_PROFILES definition per product.

    Profiles are comma separated because CMake would split a ';' separated
    value into several command line arguments.
    """
    return [
        "-DSSG_PRODUCT_%s_ENABLED_PROFILES=%s" % (
            product.upper().replace("-", "_"), ",".join(profiles))
        for product, profiles in selection.items()
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--config", required=True, help="Path to the manifest YAML file")
    output = parser.add_mutually_exclusive_group(required=True)
    output.add_argument(
        "--cmake-args", action="store_true",
        help="Print the CMake definitions that restrict the profiles, one per line")
    output.add_argument(
        "--products", action="store_true", help="Print the products to build, one per line")
    args = parser.parse_args()

    try:
        selection = load_manifest(args.config)
    except (OSError, ValueError, yaml.YAMLError) as e:
        print("Error: %s" % e, file=sys.stderr)
        return 1

    if args.cmake_args:
        print("\n".join(cmake_args(selection)))
    else:
        print("\n".join(selection))
    return 0


if __name__ == "__main__":
    sys.exit(main())
