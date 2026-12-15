#!/usr/bin/env python3

"""Read a build manifest that lists the products and profiles to build.

Example manifest:

    products:
      - name: ocp4
        profiles: [cis, stig]
      - name: rhcos4        # no "profiles": build every profile

The manifest is validated against shared/schemas/build_manifest.json, which
rejects unknown keys and wrong types, and then against products/<product>/ for
the products and profiles that exist. The result is either the list of products
or the CMake definitions that restrict each product to its listed profiles.
"""

import argparse
import difflib
import json
import sys
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
SCHEMA_PATH = REPO_ROOT / "shared" / "schemas" / "build_manifest.json"


def _available_profiles(repo_root, product):
    profiles_dir = repo_root / "products" / product / "profiles"
    return {p.stem for p in profiles_dir.glob("*.profile")}


def _available_products(repo_root):
    return {p.parent.name for p in (repo_root / "products").glob("*/product.yml")}


def _not_found(kind, name, available, where=""):
    """Return an error for an unknown name, suggesting the closest known ones."""
    message = "%s '%s' not found%s." % (kind, name, where)
    close = difflib.get_close_matches(name, available, n=3)
    if close:
        return "%s Did you mean: %s?" % (message, ", ".join(close))
    return "%s Available: %s" % (message, ", ".join(sorted(available)))


def _schema_error_path(error):
    path = "manifest"
    for part in error.absolute_path:
        path += "[%d]" % part if isinstance(part, int) else ".%s" % part
    return path


def _validate_schema(manifest, path):
    """Raise ValueError listing every way in which the manifest breaks the schema."""
    try:
        import jsonschema
    except ImportError:
        raise ValueError(
            "The Python module 'jsonschema' is needed to validate the manifest. "
            "Install it with 'pip install jsonschema' or the python3-jsonschema package"
        ) from None
    with open(SCHEMA_PATH, "r") as f:
        schema = json.load(f)
    validator = jsonschema.validators.validator_for(schema)(schema)
    errors = sorted(
        validator.iter_errors(manifest),
        key=lambda e: [str(part) for part in e.absolute_path])
    if not errors:
        return
    lines = []
    for error in errors:
        message = error.message
        if error.context:
            message += " (%s)" % jsonschema.exceptions.best_match(error.context).message
        lines.append("  %s: %s" % (_schema_error_path(error), message))
    raise ValueError(
        "%s does not conform to %s:\n%s"
        % (path, SCHEMA_PATH.relative_to(REPO_ROOT), "\n".join(lines)))


def load_manifest(path, repo_root=REPO_ROOT):
    """Return {product: [profile IDs]} from the manifest at path.

    An empty list means that the product is not restricted to any profile.
    Raise ValueError, listing every problem found, if the manifest does not
    conform to the schema or names a duplicated or unknown product or profile.
    """
    with open(path, "r") as f:
        manifest = yaml.safe_load(f)
    _validate_schema(manifest, path)

    selection = {}
    seen = set()
    errors = []
    for entry in manifest["products"]:
        name = entry["name"]
        if name in seen:
            errors.append("Product '%s' is listed more than once" % name)
            continue
        seen.add(name)
        if not (repo_root / "products" / name / "product.yml").is_file():
            errors.append(_not_found(
                "Product", name, _available_products(repo_root), " in products/"))
            continue

        profiles = entry.get("profiles")
        profiles = [] if profiles in (None, "all") else profiles
        available = _available_profiles(repo_root, name)
        for profile in profiles:
            if profile not in available:
                errors.append(_not_found(
                    "Profile", profile, available, " in product '%s'" % name))
        selection[name] = profiles
    if errors:
        raise ValueError(
            "%s is not valid:\n%s" % (path, "\n".join("  %s" % e for e in errors)))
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
