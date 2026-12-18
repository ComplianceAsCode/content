"""Profile-driven Gemara export.

The authoritative "what a profile selects" is the *resolved* profile the build
emits at ``build/<product>/profiles/<name>.profile`` — a JSON document whose
``selections`` list has ``extends``, unselects (``!rule``) and ``var=value``
overrides already applied.  Driving the Gemara **Policy** from this (rather than
from the raw control file) means every shipped customization is captured
faithfully: an unselected rule is simply absent from the assessment-plans, and a
profile's variable choices become assessment-plan ``parameters``.

Catalog selection:
  * the resolved profile's ``policies`` field names the backing control file(s);
    that control file's ControlCatalog is used (universe), and the Policy scopes
    the subset the profile actually selects.
  * a profile with no control file (``policies: []``) uses a shared per-product
    generic "all-rules" catalog (see :class:`AllRulesCatalogBuilder`).
"""

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .builddata import is_rule_attribute_assignment, mentions_name
from .frameworks import COMPLIANCEASCODE_AUTHOR, product_display
from .policy import _humanize_var_name, _rule_content_index  # reuse pairing helpers
from .schema import GEMARA_VERSION

# (rule_id, [(var_name, selector, resolved_value), ...])
# selector is the profile's option key (e.g. "1", "10_min"); resolved_value is
# the value the check actually uses (e.g. "-1", "600") — see BuildData.
ProfileRuleEntry = Tuple[str, List[Tuple[str, str, str]]]


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sanitize_id(name: str) -> str:
    """Kubernetes-style id: lowercase, underscores -> hyphens."""
    return name.replace("_", "-").lower()


class ResolvedProfile:
    """A parsed resolved profile (build/<product>/profiles/<name>.profile)."""

    def __init__(self, name: str, data: Dict[str, Any]) -> None:
        self.name = name
        self.title: str = data.get("title") or name
        self.description: str = data.get("description") or ""
        self.policies: List[str] = list(data.get("policies") or [])
        self.scanner_type = data.get("scanner_type")
        self.hidden = bool(data.get("hidden"))
        # Set on the throw-away profile `build_product --rule-id` generates to
        # build a single rule; the regular data stream does not ship it.
        self.single_rule_profile = bool(data.get("single_rule_profile"))
        meta = data.get("metadata") or {}
        self.version: str = str(meta.get("version") or "")
        rules: List[str] = []
        variables: List[Tuple[str, str]] = []
        overrides: List[str] = []
        for sel in data.get("selections") or []:
            if not isinstance(sel, str):
                continue
            if sel.startswith("!"):
                continue  # already-applied unselect (defensive)
            if is_rule_attribute_assignment(sel):
                # Rule-level override (e.g. "audit_access_success.role=unscored"),
                # not a rule and not a variable.
                overrides.append(sel)
            elif "=" in sel:
                k, v = sel.split("=", 1)
                variables.append((k, v))
            else:
                rules.append(sel)
        # de-dup, preserve order
        self.rules: List[str] = list(dict.fromkeys(rules))
        self.variables: List[Tuple[str, str]] = variables
        self.overrides: List[str] = overrides

    def skip_reason(self, skip_names: Optional[Any] = None) -> Optional[str]:
        """Why this profile is not exported as a Policy, or ``None`` if it is.

        The single definition of "exportable": the exporter, the request
        validation and the tests all use it, so they cannot drift apart.
        """
        if skip_names and self.name in skip_names:
            return "excluded by name (not a scan profile)"
        if self.scanner_type:
            return f"scanner_type {self.scanner_type!r} (not an XCCDF profile)"
        if self.hidden:
            return "hidden: not shipped in the data stream"
        if self.single_rule_profile:
            return "single-rule build profile: not shipped in the data stream"
        if not self.rules:
            return "selects no rules"
        return None


def read_resolved_profile(path: Path) -> ResolvedProfile:
    """Parse a resolved profile JSON file produced by the build."""
    with open(path) as f:
        data = json.load(f)
    return ResolvedProfile(path.stem, data)


def pair_vars_to_rules(
    rules: List[str],
    variables: List[Tuple[str, str]],
    build_data: Optional[Any] = None,
) -> List[ProfileRuleEntry]:
    """Attach each profile variable to the selected rules whose check or fix uses it.

    CaC lists rules and variables as flat siblings in a profile, so they must be
    paired. A variable belongs to a rule when any of three sources says so, and
    none of them is complete on its own:

    * the built OVAL (``rule_variable_mapping.json``) — variables only an OVAL
      check or template reads, e.g. STIG's ``login_banner_text``;
    * the rendered remediations (``build/<product>/fixes*``) — variables only a
      remediation uses, e.g. ``var_system_crypto_policy`` for
      ``crypto_policy_not_overridden``, whose check is an SCE script;
    * a whole-name mention in ``rule.yml`` — when no build is available.

    The first two come from ``build_data.variables_used_by``; the third is always
    added.

    Separately, the profile records an option *selector*
    (``var_password_pam_ucredit=1``), but the OpenSCAP provider writes the
    parameter verbatim as a ``<set-value>``. We resolve the selector to the value
    the check uses (``-1``) through ``build_data.resolve_variable_value``.
    """
    # Keep the first selector seen for each variable, preserving profile order.
    selectors: Dict[str, str] = {}
    for var, sel in variables:
        if var and var not in selectors:
            selectors[var] = sel

    text_idx: Optional[Dict[str, str]] = None

    out: List[ProfileRuleEntry] = []
    for rule_id in rules:
        # Union of two complementary sources, because neither alone is complete:
        #   * rule_variable_mapping.json catches variables used only by OVAL or a
        #     template (absent from rule.yml);
        #   * rule.yml text catches variables used only by remediation (e.g.
        #     var_networkmanager_dns_mode, var_authselect_profile), which the
        #     OVAL-derived mapping never sees.
        used = (
            {v for v in build_data.variables_used_by(rule_id) if v in selectors}
            if build_data is not None else set()
        )
        if text_idx is None:
            text_idx = _rule_content_index()
        content = text_idx.get(rule_id, "")
        if content:
            # Match whole variable names only: "var_password_hashing_algorithm"
            # must not match inside "var_password_hashing_algorithm_pam".
            used |= {v for v in selectors if mentions_name(content, v)}

        params: List[Tuple[str, str, str]] = []
        for var in sorted(used):
            selector = selectors[var]
            value = (
                build_data.resolve_variable_value(var, selector)
                if build_data is not None
                else selector
            )
            params.append((var, selector, value))
        out.append((rule_id, params))
    return out


def generate_profile_policy(
    product: str,
    full_name: str,
    resolved: ResolvedProfile,
    catalog_refs: List[Dict[str, Any]],
    rules_with_params: List[ProfileRuleEntry],
) -> Dict[str, Any]:
    """Build a Gemara Policy dict for one resolved profile.

    policy id = ``<product>-<profile>-policy`` (hyphenated); assessment-plans are
    the profile's effective rules; parameters are the profile's variable choices.

    ``catalog_refs`` is the ordered list of catalogs the Policy imports, each a
    dict with ``id``, ``title``, ``version`` and ``url``. A profile may need more
    than one: a benchmark built from several control files (BSI), or one that
    selects rules outside its control file (OSPP) and is supplemented by the
    shared per-product rules catalog. Every assessment-plan's ``requirement-id``
    must be covered by one of these catalogs for complyctl to resolve it.

    Each ref's ``version`` should be the referenced catalog's ``metadata.version``
    so the Policy never advertises a different benchmark version than the catalog
    it imports.
    """
    policy_id = f"{sanitize_id(product)}-{sanitize_id(resolved.name)}-policy"

    assessment_plans: List[Dict[str, Any]] = []
    for rule_id, params in rules_with_params:
        plan: Dict[str, Any] = {
            "id": rule_id,
            "requirement-id": rule_id,
            "frequency": "on-demand",
            "evaluation-methods": [
                {"id": "openscap-automated", "type": "Behavioral", "mode": "Automated"}
            ],
        }
        if params:
            plan["parameters"] = [
                {
                    "id": var,
                    "label": _humanize_var_name(var),
                    "description": (
                        f"Profile '{resolved.name}' sets {var} to '{value}'"
                        + (f" (selector '{selector}')." if selector != value else ".")
                    ),
                    "accepted-values": [value],
                }
                for var, selector, value in params
            ]
        assessment_plans.append(plan)

    mapping_references = [
        {
            "id": ref["id"],
            "title": ref["title"],
            "version": ref.get("version") or "",
            "url": ref.get("url") or "https://github.com/ComplianceAsCode/content",
        }
        for ref in catalog_refs
    ]

    return {
        "title": resolved.title,
        "metadata": {
            "id": policy_id,
            "type": "Policy",
            "gemara-version": GEMARA_VERSION,
            "description": (
                f"Automated evaluation policy for the '{resolved.name}' profile on "
                f"{full_name}, generated from the resolved ComplianceAsCode profile. "
                "requirement-id values are short CaC rule names (the OpenSCAP "
                "provider adds the xccdf_org.ssgproject.content_rule_ prefix)."
            ),
            "author": dict(COMPLIANCEASCODE_AUTHOR),
            "date": _now_iso(),
            "mapping-references": mapping_references,
        },
        "contacts": {
            "responsible": [{"name": "System Administrator"}],
            "accountable": [{"name": "Security Team"}],
        },
        "scope": {"in": {"technologies": [full_name]}},
        "imports": {"catalogs": [{"reference-id": ref["id"]} for ref in catalog_refs]},
        "adherence": {
            "evaluation-methods": [
                {
                    "id": "openscap-automated",
                    "type": "Behavioral",
                    "mode": "Automated",
                    "description": "OpenSCAP automated compliance evaluation",
                    "executor": {"id": "openscap", "name": "OpenSCAP", "type": "Software"},
                }
            ],
            "assessment-plans": assessment_plans,
        },
    }


class AllRulesCatalogBuilder:
    """Shared per-product generic ControlCatalog: one control per rule.

    Used by profiles that have no backing control file.  Every rule in the
    product's rule universe becomes a 1:1 control/requirement, so any
    frameworkless profile can import this one catalog and select its subset via
    assessment-plans.
    """

    def __init__(self, product: str, rule_ids: List[str], version: str = "") -> None:
        self.product = product
        self.rule_ids = list(dict.fromkeys(rule_ids))
        self.version = version

    def catalog_id(self) -> str:
        return f"{sanitize_id(self.product)}-rules"

    def _metadata(self) -> Dict[str, Any]:
        return {
            "id": self.catalog_id(),
            "type": "ControlCatalog",
            "gemara-version": GEMARA_VERSION,
            "description": (
                f"Generic rule catalog for {product_display(self.product)}: every "
                "ComplianceAsCode rule as a standalone control. Backs profiles "
                "that are not derived from a framework control file."
            ),
            "author": dict(COMPLIANCEASCODE_AUTHOR),
            "version": self.version,
            "date": _now_iso(),
            "applicability-groups": [
                {
                    "id": f"{self.product}-all",
                    "title": f"{product_display(self.product)} (all rules)",
                    "description": f"All ComplianceAsCode rules for {product_display(self.product)}",
                }
            ],
        }

    def build(self) -> Dict[str, Any]:
        app = [f"{self.product}-all"]
        controls = [
            {
                "id": rule_id,
                "title": rule_id,
                "objective": f"Rule '{rule_id}' is satisfied",
                "group": "rules",
                "state": "Active",
                "assessment-requirements": [
                    {
                        "id": rule_id,
                        "state": "Active",
                        "text": f"Rule '{rule_id}' MUST be verified",
                        "applicability": app,
                    }
                ],
            }
            for rule_id in self.rule_ids
        ]
        return {
            "metadata": self._metadata(),
            "title": f"ComplianceAsCode Rules for {product_display(self.product)}",
            "groups": [
                {
                    "id": "rules",
                    "title": "Rules",
                    "description": "All ComplianceAsCode rules for the product",
                }
            ],
            "controls": controls,
        }
