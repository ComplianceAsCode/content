"""Read ComplianceAsCode build artifacts that make the Gemara export faithful.

Three artifacts matter:

* ``build/<product>/values/<var>.json`` — the resolved variable definition.
  Its ``options`` map a profile *selector* (e.g. ``1``, ``10_min``) to the
  value the check actually uses (``-1``, ``600``). Gemara parameters must carry
  the value, not the selector, because the OpenSCAP provider writes them
  directly as XCCDF ``<set-value>``.
* ``build/<product>/rule_variable_mapping.json`` — which variables each rule's
  check (OVAL / template-generated) actually reads. Raw ``rule.yml`` text
  matching misses variables used only by OVAL or templates.
* ``build/<product>/controls/<stem>.json`` — the *compiled* control file, with
  cross-policy references (``rules: [other_policy:control]``) resolved.
  ``ssg.controls.Policy`` on the source YAML does not resolve them.

Nothing here is required for a control-file-only export; when the artifacts are
absent the helpers degrade to the raw values.
"""

import json
import re
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional


def _to_str(value: Any) -> str:
    """Render an option value the way XCCDF expects it."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def mentions_name(content: str, name: str) -> bool:
    """True if ``name`` occurs in ``content`` as a whole identifier.

    Plain substring matching treats ``var_password_hashing_algorithm`` as present
    in ``var_password_hashing_algorithm_pam``. Variable names are
    ``[A-Za-z0-9_]``, so require the name not be flanked by identifier chars.
    """
    return re.search(
        rf"(?<![A-Za-z0-9_]){re.escape(name)}(?![A-Za-z0-9_])", content
    ) is not None


# Rule-level override entries look like "rule_id.role=unscored" or
# "rule_id.severity=info". They are neither rules nor variables.
_RULE_ATTRIBUTE_RE = re.compile(r"^[A-Za-z0-9_-]+\.[A-Za-z0-9_]+\s*=")


def is_rule_attribute_assignment(entry: str) -> bool:
    """True for rule-level overrides (``rule.role=unscored``, ``.severity=info``)."""
    return bool(_RULE_ATTRIBUTE_RE.match(entry))


class BuildData:
    """Lazy, per-product access to the build directory."""

    def __init__(self, product: str, build_dir: Path) -> None:
        self.product = product
        self.build_dir = Path(build_dir)
        self._variable_definitions: Optional[Dict[str, Dict[str, Any]]] = None
        self._rule_variables: Optional[Dict[str, List[str]]] = None

    # -- variables ----------------------------------------------------------

    def variable_definitions(self) -> Dict[str, Dict[str, Any]]:
        if self._variable_definitions is None:
            definitions: Dict[str, Dict[str, Any]] = {}
            directory = self.build_dir / self.product / "values"
            if directory.is_dir():
                for path in directory.glob("*.json"):
                    try:
                        with open(path) as f:
                            data = json.load(f)
                    except (OSError, ValueError):
                        # A single unreadable/malformed value file must not sink
                        # the whole export; skip it and resolve the rest.
                        continue
                    if isinstance(data, dict):
                        definitions[path.stem] = data
            self._variable_definitions = definitions
        return self._variable_definitions

    def resolve_variable_value(self, var_name: str, selector: str) -> str:
        """Map a profile selector to the value the check uses.

        ``var_password_pam_ucredit=1`` -> ``-1``; ``var_accounts_tmout=10_min``
        -> ``600``. Returns the selector unchanged when it cannot be resolved
        (missing definition, or the selector already is the value).
        """
        definition = self.variable_definitions().get(var_name)
        if not isinstance(definition, dict):
            return selector
        options = definition.get("options")
        if not isinstance(options, dict):
            return selector
        if selector in options:
            return _to_str(options[selector])
        # Some profiles use the value directly rather than the option key.
        for value in options.values():
            if _to_str(value) == selector:
                return selector
        return selector

    # -- rule -> variables --------------------------------------------------

    def rule_variables(self) -> Dict[str, List[str]]:
        if self._rule_variables is None:
            path = self.build_dir / self.product / "rule_variable_mapping.json"
            data: Dict[str, List[str]] = {}
            if path.exists():
                try:
                    with open(path) as f:
                        raw = json.load(f)
                    if isinstance(raw, dict):
                        data = {
                            str(rule): [str(v) for v in vars_]
                            for rule, vars_ in raw.items()
                            if isinstance(vars_, list)
                        }
                except (OSError, ValueError):
                    # Mapping unreadable/malformed: leave data empty so callers
                    # fall back to rule.yml text matching (pair_vars_to_rules).
                    data = {}
            self._rule_variables = data
        return self._rule_variables

    # -- compiled controls --------------------------------------------------

    def compiled_control_file(self, stem: str) -> Optional[Path]:
        """Return the compiled control JSON for a control-file stem, if built.

        Control files are compiled as ``<stem>.json`` or ``<stem>_<product>.json``
        depending on the framework (e.g. ``nist_800_171.json`` vs
        ``bsi_sys_1_1_rhel9.json``).
        """
        directory = self.build_dir / self.product / "controls"
        for name in (f"{stem}.json", f"{stem}_{self.product}.json"):
            candidate = directory / name
            if candidate.exists():
                return candidate
        return None

    # -- rule universe ------------------------------------------------------

    def rule_universe(self, profiles: Iterable[Any]) -> List[str]:
        """Rule ids available for the product.

        Prefer the data stream (the authoritative set). When it is missing —
        e.g. an out-of-tree build directory — fall back to the union of every
        resolved profile's rules, so a shared catalog is never built from just
        the first frameworkless profile.
        """
        datastream = self.build_dir / f"ssg-{self.product}-ds.xml"
        if datastream.exists():
            text = datastream.read_text(encoding="utf-8", errors="ignore")
            ids = re.findall(r'id="xccdf_org\.ssgproject\.content_rule_([^"]+)"', text)
            if ids:
                return list(dict.fromkeys(ids))
        rules: List[str] = []
        for profile in profiles:
            rules.extend(getattr(profile, "rules", []) or [])
        return list(dict.fromkeys(rules))
