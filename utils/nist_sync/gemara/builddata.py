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
* ``build/<product>/fixes*/<language>/<rule>.*`` — the rendered remediations.
  Each declares the variables it uses with a fixed marker
  (``(bash-populate var_x)``, ``(xccdf-var var_x)``, ...). A variable that only
  a remediation uses (the check being SCE or not reading it) is invisible to the
  OVAL mapping and to ``rule.yml`` unless its prose happens to name it.
* ``build/<product>/controls/<stem>.json`` — the *compiled* control file, with
  cross-policy references (``rules: [other_policy:control]``) resolved.
  ``ssg.controls.Policy`` on the source YAML does not resolve them.

Nothing here is required for a control-file-only export; when the artifacts are
absent the helpers degrade to the raw values.
"""

import importlib.util
import json
import re
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

_REPO_ROOT = Path(__file__).resolve().parents[3]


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


# Markers the rendered remediations use to declare an XCCDF variable they read,
# one per remediation language: bash, Ansible, kickstart and blueprint.
_REMEDIATION_VARIABLE_RE = re.compile(
    r"\((?:bash-populate|kickstart-populate|blueprint-populate|xccdf-var)"
    r"\s+([A-Za-z0-9_]+)\)"
)
_REMEDIATION_DIRS = ("fixes", "fixes_from_templates")


class BuildData:
    """Lazy, per-product access to the build directory."""

    def __init__(self, product: str, build_dir: Path) -> None:
        self.product = product
        self.build_dir = Path(build_dir)
        self._variable_definitions: Optional[Dict[str, Dict[str, Any]]] = None
        self._rule_variables: Optional[Dict[str, List[str]]] = None
        self._remediation_variables: Optional[Dict[str, List[str]]] = None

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
        -> ``600``. A selector that is not an option key is returned unchanged:
        it is a literal value (profiles may set a variable directly, e.g. a
        regex or a number the variable accepts), as is a variable with no
        definition in the build.
        """
        definition = self.variable_definitions().get(var_name)
        if not isinstance(definition, dict):
            return selector
        options = definition.get("options")
        if not isinstance(options, dict):
            return selector
        if selector in options:
            return _to_str(options[selector])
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

    def remediation_variables(self) -> Dict[str, List[str]]:
        """Variables each rule's rendered remediations declare, by rule id.

        Read from ``build/<product>/fixes*/<language>/<rule>.*``: the build
        renders every remediation with a marker per XCCDF variable it uses, so
        this is exact, like the OVAL ``var_ref`` mapping. It catches variables
        used only by a remediation (e.g. ``var_system_crypto_policy`` for
        ``crypto_policy_not_overridden``, whose check is an SCE script that never
        reads it).
        """
        if self._remediation_variables is None:
            found: Dict[str, List[str]] = {}
            product_dir = self.build_dir / self.product
            for base in _REMEDIATION_DIRS:
                root = product_dir / base
                if not root.is_dir():
                    continue
                for language_dir in sorted(p for p in root.iterdir() if p.is_dir()):
                    for path in sorted(language_dir.iterdir()):
                        if not path.is_file():
                            continue
                        try:
                            text = path.read_text(encoding="utf-8", errors="ignore")
                        except OSError:
                            # An unreadable file is reported by the build itself;
                            # skip it rather than abort the export.
                            continue
                        names = _REMEDIATION_VARIABLE_RE.findall(text)
                        if names:
                            bucket = found.setdefault(path.stem, [])
                            for name in names:
                                if name not in bucket:
                                    bucket.append(name)
            self._remediation_variables = found
        return self._remediation_variables

    def variables_used_by(self, rule_id: str) -> List[str]:
        """Every XCCDF variable a rule's check OR remediation uses.

        The union of the OVAL-derived mapping and the rendered remediations.
        A profile's ``var=value`` applies to both, so either use makes the
        variable a parameter of the rule's assessment plan.
        """
        names = list(self.rule_variables().get(rule_id, []))
        for name in self.remediation_variables().get(rule_id, []):
            if name not in names:
                names.append(name)
        return names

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

    def datastream_rules(self) -> Optional[List[str]]:
        """Rule ids shipped in the built data stream, or ``None`` if it is absent.

        The data stream is the authoritative set of rules a scan can actually
        evaluate: a plan for a rule that is not in it cannot be scanned.
        """
        datastream = self.build_dir / f"ssg-{self.product}-ds.xml"
        if not datastream.exists():
            return None
        text = datastream.read_text(encoding="utf-8", errors="ignore")
        ids = re.findall(r'id="xccdf_org\.ssgproject\.content_rule_([^"]+)"', text)
        return list(dict.fromkeys(ids)) if ids else None

    def rule_universe(self, profiles: Iterable[Any]) -> List[str]:
        """Rule ids available for the product.

        Prefer the data stream (the authoritative set). When it is missing —
        e.g. an out-of-tree build directory — fall back to the union of every
        resolved profile's rules, so a shared catalog is never built from just
        the first frameworkless profile.
        """
        ids = self.datastream_rules()
        if ids:
            return ids
        rules: List[str] = []
        for profile in profiles:
            rules.extend(getattr(profile, "rules", []) or [])
        return list(dict.fromkeys(rules))


def _load_extractor(repo_root: Path) -> Any:
    """Load build-scripts/extract_rule_variable_mapping.py by file path.

    Loaded under a private module name instead of putting ``build-scripts`` on
    ``sys.path``: that directory holds generically named modules that would
    otherwise be importable (and could shadow other imports) for the rest of the
    process. The extractor only uses the standard library.
    """
    path = repo_root / "build-scripts" / "extract_rule_variable_mapping.py"
    spec = importlib.util.spec_from_file_location(
        "_cac_extract_rule_variable_mapping", path
    )
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _mapping_is_stale(out: Path, product_dir: Path) -> bool:
    """True if any OVAL input of the mapping is newer than the mapping itself.

    The mapping is derived from ``checks/oval`` and ``checks_from_templates/oval``.
    ``build_product`` wipes ``build/`` so a normal rebuild never leaves a stale
    one, but an incremental ``make`` inside an existing build directory can
    rebuild the OVAL without regenerating the mapping. Reusing it would attach
    variables to the wrong rules without any error.
    """
    mapping_mtime = out.stat().st_mtime
    for sub in ("checks/oval", "checks_from_templates/oval"):
        directory = product_dir / sub
        if not directory.is_dir():
            continue
        for oval_file in directory.glob("*.xml"):
            if oval_file.stat().st_mtime > mapping_mtime:
                return True
    return False


def _mapping_is_valid(out: Path) -> bool:
    """True if the cached mapping parses as a JSON object of rule -> [variables]."""
    try:
        data = json.loads(out.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(data, dict)


def ensure_rule_variable_mapping(
    product: str, build_dir: Path, repo_root: Optional[Path] = None
) -> None:
    """Make sure ``build/<product>/rule_variable_mapping.json`` exists and is good.

    The mapping is a build artifact (CMake target
    ``generate-<product>-rule-variable-mapping``), but a ``--datastream`` build
    only builds the data-stream target and does not emit it. Both the profiles
    export and the complytime-policies staging need it to pair variables through
    each rule's actual check dependencies (OVAL/templates) rather than raw
    ``rule.yml`` text, so generate it on demand from the already-built OVAL —
    and regenerate it if it is unreadable or older than the OVAL it was derived
    from.

    A product that is not built is skipped (nothing to derive from). For a built
    product a failure is an error, not a silent downgrade: falling back to
    ``rule.yml`` text would quietly drop every variable that only the OVAL or a
    template references (e.g. ``login_banner_text``), and a partial mapping
    would do the same for the files the extractor could not read.

    Raises:
        RuntimeError: the extractor could not be loaded, failed, or reported
            errors for some OVAL files.
    """
    build_dir = Path(build_dir)
    repo_root = Path(repo_root) if repo_root is not None else _REPO_ROOT
    out = build_dir / product / "rule_variable_mapping.json"
    product_dir = build_dir / product
    if not any(
        (product_dir / sub).is_dir()
        for sub in ("checks/oval", "checks_from_templates/oval")
    ):
        # Product not built: there is no OVAL to derive a mapping from, and an
        # empty file would just masquerade as a real (empty) build artifact.
        return
    if (
        out.exists()
        and _mapping_is_valid(out)
        and not _mapping_is_stale(out, product_dir)
    ):
        return
    try:
        ervm = _load_extractor(repo_root)
        mapping, errors = ervm.build_rule_variable_mapping(product, build_dir)
    except Exception as exc:  # noqa: BLE001 - re-raised with context
        raise RuntimeError(
            f"cannot build the rule-variable mapping for {product}: {exc}"
        ) from exc
    if errors:
        raise RuntimeError(
            f"the rule-variable extractor could not read {errors} OVAL file(s) "
            f"for {product}; refusing to write a partial mapping (variables "
            f"used only by those checks would be silently dropped)"
        )
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(mapping, indent=2, sort_keys=True), encoding="utf-8")
