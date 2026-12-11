import json
import os
import sys

import pytest

from utils import manifest_handler

jsonschema = pytest.importorskip("jsonschema")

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
    ("{}", r"'products' is a required property"),
    ("products: []", r"manifest\.products: .*(non-empty|too short)"),
    ("- products", r"manifest: .* is not of type 'object'"),
    ("products: [{profiles: [cis]}]", r"manifest\.products\[0\]: 'name' is a required property"),
    ("products: [{name: ocp4, profile: [cis]}]",
     r"manifest\.products\[0\]: Additional properties are not allowed \('profile' was unexpected\)"),
    ("products: [{name: ocp4}]\nprofile: [cis]", r"Additional properties are not allowed"),
    ("products: [{name: ocp4, profiles: []}]", r"manifest\.products\[0\]\.profiles: .*not valid under any"),
    ("products: [{name: ocp4, profiles: 3}]", r"manifest\.products\[0\]\.profiles: .*not valid under any"),
    ("products: [{name: ocp4, profiles: cis}]", r"manifest\.products\[0\]\.profiles: .*not valid under any"),
    ("products: [{name: ocp4, profiles: }]", r"manifest\.products\[0\]\.profiles: .*not valid under any"),
    ("products: [{name: nope}]", "Product 'nope' not found"),
    ("products: [{name: ocp4, profiles: [nope]}]", "Profile 'nope' not found"),
    ("products: [{name: ocp4}, {name: ocp4}]", "more than once"),
])
def test_load_manifest_invalid(tmp_path, repo, text, message):
    with pytest.raises(ValueError, match=message):
        load(tmp_path, repo, text)


def test_load_manifest_reports_every_schema_error(tmp_path, repo):
    with pytest.raises(ValueError) as error:
        load(tmp_path, repo, "products: [{name: ocp4, profile: [cis]}, {profiles: [cis]}]")
    assert "profile' was unexpected" in str(error.value)
    assert "'name' is a required property" in str(error.value)


def test_load_manifest_reports_every_unknown_product_and_profile(tmp_path, repo):
    with pytest.raises(ValueError) as error:
        load(tmp_path, repo, """
products:
  - name: ocp4
    profiles: [cis, nope1, nope2]
  - name: rhel9
    profiles: [nope3]
  - name: missing
  - name: rhel9
""")
    message = str(error.value)
    for expected in ("Profile 'nope1' not found in product 'ocp4'",
                     "Profile 'nope2' not found in product 'ocp4'",
                     "Profile 'nope3' not found in product 'rhel9'",
                     "Product 'missing' not found",
                     "Product 'rhel9' is listed more than once"):
        assert expected in message
    assert "Profile 'cis'" not in message


def test_load_manifest_suggests_close_names(tmp_path, repo):
    with pytest.raises(ValueError) as error:
        load(tmp_path, repo, """
products:
  - name: ocp5
    profiles: [cis]
  - name: ocp4
    profiles: [cs, zzzzzz]
""")
    message = str(error.value)
    assert "Product 'ocp5' not found in products/. Did you mean: ocp4?" in message
    assert "Profile 'cs' not found in product 'ocp4'. Did you mean: cis?" in message
    # Nothing is close to the last one, so the available profiles are listed instead.
    assert "Profile 'zzzzzz' not found in product 'ocp4'. Available: cis, stig" in message


def test_load_manifest_requires_jsonschema(tmp_path, repo, monkeypatch):
    monkeypatch.setitem(sys.modules, "jsonschema", None)
    with pytest.raises(ValueError, match="'jsonschema' is needed"):
        load(tmp_path, repo, "products: [{name: ocp4}]")


def test_example_manifest_matches_schema(tmp_path):
    with open(SCHEMA_PATH) as f:
        schema = json.load(f)
    for example in schema["examples"]:
        jsonschema.validate(example, schema)
