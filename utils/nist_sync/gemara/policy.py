"""Gemara Policy builder for NIST 800-53 controls.

Generates a Policy YAML that complyctl uses to drive OpenSCAP scans.
Assessment-plan IDs use SHORT CaC rule names (e.g. 'accounts_tmout');
the OpenSCAP provider adds the xccdf_org.ssgproject.content_rule_ prefix
internally via getDsRuleID().
"""

import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import ssg.products

from .builddata import BuildData, is_rule_attribute_assignment, mentions_name
from .catalog import VARIABLE_TEXT_RE, is_placeholder_requirement
from .frameworks import Framework, NistFramework
from .schema import GEMARA_VERSION

_REPO_ROOT = Path(__file__).resolve().parents[3]
_RULE_SEARCH_DIRS = ("linux_os/guide",)

# (rule_id, nist_control_ids, [(var_name, var_value), ...])
RuleEntry = Tuple[str, List[str], List[Tuple[str, str]]]

_rule_content_cache: Optional[Dict[str, str]] = None


def _rule_content_index() -> Dict[str, str]:
    """Lazily build and cache a rule_id -> rule.yml text index.

    Used to tell which sibling rule in a control actually reads a given
    control-file variable (e.g. 'var_audit_backlog_limit'), since CaC
    control files list rules and variable assignments as flat siblings
    with no explicit pairing between them.
    """
    global _rule_content_cache
    if _rule_content_cache is None:
        index: Dict[str, str] = {}
        for rel_dir in _RULE_SEARCH_DIRS:
            base = _REPO_ROOT / rel_dir
            if not base.is_dir():
                continue
            for rule_yml in base.rglob("rule.yml"):
                index[rule_yml.parent.name] = rule_yml.read_text(encoding="utf-8", errors="ignore")
        _rule_content_cache = index
    return _rule_content_cache


def product_full_name(product: str) -> str:
    """Return a product's display name (e.g. 'Red Hat Enterprise Linux 9') from its product.yml."""
    yaml_path = ssg.products.product_yaml_path(str(_REPO_ROOT), product)
    return ssg.products.load_product_yaml(yaml_path)["full_name"]


def _humanize_var_name(var_name: str) -> str:
    name = var_name
    if name.startswith("var_"):
        name = name[len("var_"):]
    if name.endswith("_value"):
        name = name[: -len("_value")]
    return name.replace("_", " ").strip().title() or var_name


def extract_rules_from_catalog(
    catalog: Dict[str, Any],
    baseline: Optional[str] = None,
    product: Optional[str] = None,
    build_data: Optional[BuildData] = None,
) -> List[RuleEntry]:
    """Extract unique XCCDF rule IDs from a ControlCatalog.

    Returns a sorted list of (rule_id, nist_control_ids, parameters) tuples where:
      - rule_id is the raw CaC rule ID (e.g. 'accounts_tmout')
      - nist_control_ids is the list of NIST controls that declare this rule
      - parameters is a sorted list of (var_name, var_value) tuples for control-file
        variable assignments whose rule actually uses var_name (empty if none apply).
        var_value is the *resolved* value (selector 1 -> -1), never the selector.

    Variables are paired with rules across the WHOLE catalog, not per control. A
    requirement id is unique per catalog, so a rule is declared by only one
    control even when several controls list it, and a variable may be assigned
    by a different control than the one that declares the rule; pairing inside a
    single control silently lost those parameters. This matches how a profile
    behaves: a ``var=value`` selection applies to every selected rule that uses
    the variable.

    Baseline filtering is per REQUIREMENT, not per control: a requirement
    belongs to the baseline when its own ``applicability`` lists it. Which
    control declares a shared requirement is arbitrary (first referencing
    control wins, and the control files' family files are loaded in filesystem
    order), so filtering whole controls made the baseline content depend on that
    order — one low control owning a moderate-shared rule pulled its entire rule
    set into the moderate baseline.

    ``build_data`` supplies the resolved variable values and the rule->variable
    mapping. Without it, values fall back to the raw selector and pairing to
    ``rule.yml`` text only (no build available).
    """
    baseline_key = f"{product}-{baseline}" if (baseline and product) else baseline

    def included(ctrl: Dict[str, Any]) -> bool:
        return ctrl.get("state", "") not in ("Deprecated", "Retired")

    def in_baseline(req: Dict[str, Any]) -> bool:
        return not baseline_key or baseline_key in req.get("applicability", [])

    controls = [ctrl for ctrl in catalog.get("controls", []) if included(ctrl)]

    # Pass 1: every variable assignment of the included controls. The variable
    # name comes from the requirement text, not its id (an id may be suffixed
    # with the control when controls assign different values).
    variables: Dict[str, str] = {}
    conflicts: Dict[str, List[str]] = {}
    for ctrl in controls:
        for req in ctrl.get("assessment-requirements", []):
            if not in_baseline(req):
                continue
            assignment = VARIABLE_TEXT_RE.match(req.get("text", ""))
            if not assignment:
                continue
            name, value = assignment.group(1), assignment.group(2)
            first = variables.setdefault(name, value)
            if value != first:
                conflicts.setdefault(name, [first])
                if value not in conflicts[name]:
                    conflicts[name].append(value)
    for name, values in sorted(conflicts.items()):
        sys.stderr.write(
            f"  [WARN] variable {name} is assigned different values by different "
            f"controls ({', '.join(map(repr, values))}); a single Policy can carry "
            f"only one, using {values[0]!r}. Use --mode profiles for per-profile "
            f"values.\n"
        )

    # Pass 2: rules, and the variables each one uses.
    rule_to_controls: Dict[str, List[str]] = {}
    rule_to_parameters: Dict[str, Dict[str, str]] = {}
    rule_index = _rule_content_index()

    for ctrl in controls:
        ctrl_id = ctrl.get("id", "")
        for req in ctrl.get("assessment-requirements", []):
            if not in_baseline(req):
                continue
            rule_id = req.get("id", "")
            if is_placeholder_requirement(rule_id):
                continue
            if is_rule_attribute_assignment(rule_id):
                continue
            if req.get("text", "").startswith("Variable '"):
                continue

            rule_to_controls.setdefault(rule_id, [])
            if ctrl_id not in rule_to_controls[rule_id]:
                rule_to_controls[rule_id].append(ctrl_id)

            if not variables or rule_id in rule_to_parameters:
                continue
            # Union of two complementary sources (same as profiles mode): the
            # OVAL-derived mapping catches OVAL/template-only variables, rule.yml
            # text catches remediation-only ones. Whole-name match.
            used = (
                {v for v in build_data.variables_used_by(rule_id) if v in variables}
                if build_data is not None else set()
            )
            rule_content = rule_index.get(rule_id, "")
            if rule_content:
                used |= {v for v in variables if mentions_name(rule_content, v)}
            for var_name in sorted(used):
                selector = variables[var_name]
                value = (
                    build_data.resolve_variable_value(var_name, selector)
                    if build_data is not None else selector
                )
                rule_to_parameters.setdefault(rule_id, {})[var_name] = value

    return sorted(
        (rule_id, ctrls, sorted(rule_to_parameters.get(rule_id, {}).items()))
        for rule_id, ctrls in rule_to_controls.items()
    )


def generate_policy(
    product: str,
    catalog_id: str,
    rules_with_controls: List[RuleEntry],
    guidance_id: Optional[str] = None,
    catalog_url: Optional[str] = None,
    guidance_url: Optional[str] = None,
    framework: Optional[Framework] = None,
    version: Optional[str] = None,
) -> Dict[str, Any]:
    """Build a Gemara Policy YAML dict.

    Args:
        product: Product ID (e.g. 'rhel9').
        catalog_id: The ControlCatalog metadata.id to reference.
        rules_with_controls: Output of extract_rules_from_catalog().
        guidance_id: Optional GuidanceCatalog ID to import.
        catalog_url: Optional file:// URL for the catalog mapping-reference.
        guidance_url: Optional file:// URL for the guidance mapping-reference.
        framework: Framework driver (defaults to NIST 800-53).

    When catalog_url/guidance_url are provided (complytime-policies mode),
    the Policy includes relative file:// URLs in mapping-references and an
    imports.guidance section.  When omitted (local Vagrant mode), those
    fields are absent — matching the existing local-push behavior.
    """
    framework = framework or NistFramework()
    version = version or framework.version_label
    full_name = product_full_name(product)
    policy_id = framework.policy_id(product)
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    assessment_plans = []
    for rule_id, _nist_controls, parameters in rules_with_controls:
        plan = {
            "id": rule_id,
            "requirement-id": rule_id,
            "frequency": "on-demand",
            "evaluation-methods": [
                {
                    "id": "openscap-automated",
                    "type": "Behavioral",
                    "mode": "Automated",
                }
            ],
        }
        if parameters:
            plan["parameters"] = [
                {
                    "id": var_name,
                    "label": _humanize_var_name(var_name),
                    "description": f"ComplianceAsCode sets {var_name} to {var_value!r} for this control.",
                    "accepted-values": [var_value],
                }
                for var_name, var_value in parameters
            ]
        assessment_plans.append(plan)

    mapping_refs = [
        {
            "id": catalog_id,
            "title": framework.catalog_ref_title(product),
            "version": version,
            "url": catalog_url or "https://github.com/ComplianceAsCode/content",
        }
    ]
    if guidance_id:
        ref = {
            "id": guidance_id,
            "title": framework.guidance_ref_title(),
            "version": version,
        }
        if guidance_url:
            ref["url"] = guidance_url
        mapping_refs.append(ref)

    imports = {
        "catalogs": [{"reference-id": catalog_id}],
    }
    if guidance_id:
        imports["guidance"] = [{"reference-id": guidance_id}]

    return {
        "title": framework.policy_title(full_name),
        "metadata": {
            "id": policy_id,
            "type": "Policy",
            "gemara-version": GEMARA_VERSION,
            "description": framework.policy_description(full_name),
            "author": dict(framework.author),
            "date": now_iso,
            "mapping-references": mapping_refs,
        },
        "contacts": {
            "responsible": [{"name": "System Administrator"}],
            "accountable": [{"name": "Security Team"}],
        },
        "scope": {
            "in": {
                "technologies": [full_name],
            }
        },
        "imports": imports,
        "adherence": {
            "evaluation-methods": [
                {
                    "id": "openscap-automated",
                    "type": "Behavioral",
                    "mode": "Automated",
                    "description": "OpenSCAP automated compliance evaluation",
                    "executor": {
                        "id": "openscap",
                        "name": "OpenSCAP",
                        "type": "Software",
                    },
                }
            ],
            "assessment-plans": assessment_plans,
        },
    }
