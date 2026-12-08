import json
import os

import pytest

from utils import manifest_handler

SCHEMA_PATH = os.path.abspath(os.path.join(
    os.path.dirname(__file__), "..", "..", "..", "shared", "schemas", "build_manifest.json"))


@pytest.fixture
def repo(tmp_path):
    for product, profiles in {"ocp4": ["cis", "stig"], "rhel9": ["cis"], "my-prod": ["a"]}.items():
        profiles_dir = tmp_path / "products" / product / "profiles"
        profiles_dir.mkdir(parents=True)
        (tmp_path / "products" / product / "product.yml").write_text("product: %s\n" % product)
        for profile in profiles:
            (profiles_dir / ("%s.profile" % profile)).write_text("")
    return tmp_path


def load(tmp_path, repo, text):
    manifest = tmp_path / "manifest.yml"
    manifest.write_text(text)
    return manifest_handler.load_manifest(str(manifest), repo)


def test_load_manifest(tmp_path, repo):
    selection = load(tmp_path, repo, """
products:
  - name: ocp4
    profiles: [cis, stig]
  - name: rhel9
  - name: my-prod
    profiles: all
""")
    assert selection == {"ocp4": ["cis", "stig"], "rhel9": [], "my-prod": []}


def test_cmake_args_are_comma_separated(tmp_path, repo):
    selection = load(tmp_path, repo, """
products:
  - name: ocp4
    profiles: [cis, stig]
  - name: rhel9
  - name: my-prod
    profiles: [a]
""")
    assert manifest_handler.cmake_args(selection) == [
        "-DSSG_PRODUCT_OCP4_ENABLED_PROFILES=cis,stig",
        "-DSSG_PRODUCT_RHEL9_ENABLED_PROFILES=",
        "-DSSG_PRODUCT_MY_PROD_ENABLED_PROFILES=a",
    ]


@pytest.mark.parametrize("text, message", [
    ("{}", "non-empty 'products'"),
    ("products: []", "non-empty 'products'"),
    ("products: [{profiles: [cis]}]", "must have a 'name'"),
    ("products: [{name: nope}]", "Product 'nope' not found"),
    ("products: [{name: ocp4, profiles: [nope]}]", "Profile 'nope' not found"),
    ("products: [{name: ocp4, profiles: []}]", "non-empty list"),
    ("products: [{name: ocp4, profiles: 3}]", "non-empty list"),
    ("products: [{name: ocp4, profiles: cis}]", "non-empty list"),
    ("products: [{name: ocp4}, {name: ocp4}]", "more than once"),
])
def test_load_manifest_invalid(tmp_path, repo, text, message):
    with pytest.raises(ValueError, match=message):
        load(tmp_path, repo, text)


def test_example_manifest_matches_schema(tmp_path):
    jsonschema = pytest.importorskip("jsonschema")
    with open(SCHEMA_PATH) as f:
        schema = json.load(f)
    for example in schema["examples"]:
        jsonschema.validate(example, schema)
