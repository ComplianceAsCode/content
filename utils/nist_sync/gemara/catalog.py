"""Builds a Gemara ControlCatalog from ComplianceAsCode control files.

Framework-agnostic: the control→rule conversion lives here, while everything
that differs between frameworks (ids, grouping, wording, baselines) is supplied
by a :class:`gemara.frameworks.Framework`.  When no framework is given the
builder defaults to NIST 800-53, preserving the original output byte-for-byte.
"""

import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

import ssg.controls

from .builddata import is_rule_attribute_assignment
from .frameworks import NIST_FAMILIES, Framework, NistFramework, effective_levels
from .schema import GEMARA_VERSION
from .status_map import map_state

__all__ = [
    "GemaraCatalogBuilder",
    "NIST_FAMILIES",
    "is_placeholder_requirement",
]

_VAR_ASSIGN_RE = re.compile(r'^[a-z][a-z0-9_]*=[^\s]+$')

# Text of a variable-assignment requirement: "Variable 'x' is set to 'v'".
VARIABLE_TEXT_RE = re.compile(r"^Variable '(.*?)' is set to '(.*)'$", re.DOTALL)
_VARIABLE_TEXT_RE = VARIABLE_TEXT_RE

# Cap on how many shared rules a placeholder lists before summarising the rest.
_SHARED_LISTING_LIMIT = 12

# Placeholder requirement ids the catalog builder emits for controls that have
# no rule of their own (empty control, or all its rules owned by another control
# so the catalog-wide id stays unique). They are not real rules and must never
# become assessment plans.
_PLACEHOLDER_SUFFIXES = ("-no-automated-check", "-shared-requirements")


def is_placeholder_requirement(req_id: str) -> bool:
    """True for the synthetic requirement ids that are not real CaC rules."""
    return req_id == "no-automated-check" or req_id.endswith(_PLACEHOLDER_SUFFIXES)


def _is_variable_assignment(rule_entry: str) -> bool:
    return bool(_VAR_ASSIGN_RE.match(rule_entry))


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _build_oscal_index(oscal_catalog: Optional[Dict[str, Any]]) -> Dict[str, str]:
    """Build a dict mapping lowercase control IDs to their statement prose."""
    index: Dict[str, str] = {}
    if not oscal_catalog:
        return index
    catalog = oscal_catalog.get("catalog", {})
    for group in catalog.get("groups", []):
        for ctrl in group.get("controls", []):
            _index_control(ctrl, index)
    return index


def _index_control(ctrl: Dict[str, Any], index: Dict[str, str]) -> None:
    ctrl_id = ctrl.get("id", "").lower()
    prose = ""
    for part in ctrl.get("parts", []):
        if part.get("name") == "statement":
            prose = part.get("prose", "").strip()
            if not prose:
                sub_parts = [p.get("prose", "").strip() for p in part.get("parts", [])]
                prose = " ".join(p for p in sub_parts if p)
            break
    if ctrl_id and prose:
        index[ctrl_id] = prose
    for enhancement in ctrl.get("controls", []):
        _index_control(enhancement, index)


class GemaraCatalogBuilder:
    """Builds a Gemara ControlCatalog dict from a loaded CaC Policy object."""

    def __init__(
        self,
        product: str,
        policy: ssg.controls.Policy,
        oscal_catalog: Optional[Dict[str, Any]] = None,
        framework: Optional[Framework] = None,
        version: Optional[str] = None,
    ) -> None:
        self.product = product
        self.policy = policy
        self.framework = framework or NistFramework()
        # Version label: explicit (e.g. from the control file, "V2R9") wins,
        # else the framework default ("Revision 5" for NIST, "" otherwise).
        self.version = version or self.framework.version_label
        self._oscal_index = _build_oscal_index(oscal_catalog)
        # Normalize levels to (level_id, inherits_from) pairs: the declared
        # levels plus any a control references but the file never declares, so
        # every emitted applicability reference resolves. Control files with no
        # 'levels:' block get a single synthetic 'all' baseline so the non-empty
        # applicability constraint still holds.
        self._levels = effective_levels(policy)
        self._all_baselines = [lid for lid, _ in self._levels]

    # -- metadata -----------------------------------------------------------

    def _metadata(self) -> Dict[str, Any]:
        return {
            "id": self.framework.catalog_id(self.product),
            "type": "ControlCatalog",
            "gemara-version": GEMARA_VERSION,
            "description": self.framework.catalog_description(self.product),
            "author": dict(self.framework.author),
            "version": self.version,
            # #Datetime requires full ISO 8601 with time component
            "date": _now_iso(),
            "applicability-groups": self._applicability_groups(),
        }

    def _applicability_groups(self) -> List[Dict[str, str]]:
        return [
            self.framework.baseline_group(self.product, level_id, inherits)
            for level_id, inherits in self._levels
        ]

    def _groups(self) -> List[Dict[str, str]]:
        return self.framework.groups()

    # -- controls -----------------------------------------------------------

    def _objective(self, control: ssg.controls.Control) -> str:
        """Return objective text: OSCAL statement prose, else title, else id.

        Never returns None: some control files (e.g. STIG) leave titles empty,
        and the Gemara schema requires a non-empty string here.
        """
        ctrl_id = control.id.lower()
        if ctrl_id in self._oscal_index:
            return self._oscal_index[ctrl_id]
        return control.title or control.id

    def _applicability_for(self, control: ssg.controls.Control) -> List[str]:
        """Return non-empty product-scoped applicability list for a control."""
        seen = set()
        deduped = []
        for level in (control.levels or []):
            scoped = f"{self.product}-{level}"
            if scoped not in seen:
                seen.add(scoped)
                deduped.append(scoped)
        # applicability must be non-empty: fall back to all baselines
        return deduped if deduped else [f"{self.product}-{b}" for b in self._all_baselines]

    def _requirement_entries(
        self, control: ssg.controls.Control
    ) -> List[Tuple[str, str]]:
        """Return (requirement_id, text) pairs for a control's rules."""
        entries: List[Tuple[str, str]] = []
        for rule_entry in (control.rules or []):
            if is_rule_attribute_assignment(rule_entry):
                # Rule-level override (e.g. "rule.role=unscored"), not a
                # requirement.
                continue
            if _is_variable_assignment(rule_entry):
                var_name, var_value = rule_entry.split("=", 1)
                entries.append((var_name, f"Variable '{var_name}' is set to '{var_value}'"))
            else:
                entries.append((rule_entry, f"Rule '{rule_entry}' MUST be verified"))
        return entries

    def _plan_requirement_ownership(
        self,
    ) -> Tuple[Dict[str, int], Dict[str, List[str]], List[List[Tuple[str, str]]]]:
        """Assign each requirement id to one control and union its applicability.

        Requirement ids must be unique per catalog (complyctl rejects a bundle
        that declares one twice), but a rule can legitimately be referenced by
        several controls — e.g. one in the low baseline and one in moderate. The
        requirement is emitted once, under the first control that references it,
        with the *union* of every referencing control's applicability so that
        baseline filtering still sees it in both low and moderate.
        """
        owner: Dict[str, int] = {}
        applicability: Dict[str, List[str]] = {}
        per_control: List[List[Tuple[str, str]]] = []
        # A variable may be assigned by several controls. The same value shares
        # one requirement; a DIFFERENT value (e.g. ISM sets the minimum password
        # length to 14, 17 and 20 for its three levels) must stay a requirement
        # of its own control, otherwise every level would be told the first
        # value.
        first_value: Dict[str, str] = {}
        for idx, ctrl in enumerate(self.policy.controls):
            entries: List[Tuple[str, str]] = []
            for req_id, text in self._requirement_entries(ctrl):
                assignment = _VARIABLE_TEXT_RE.match(text)
                if assignment:
                    var, value = assignment.group(1), assignment.group(2)
                    if first_value.setdefault(var, value) != value:
                        req_id = f"{ctrl.id}-{var}"
                entries.append((req_id, text))
            per_control.append(entries)
            ctrl_app = self._applicability_for(ctrl)
            for req_id, _text in entries:
                if req_id not in owner:
                    owner[req_id] = idx
                    applicability[req_id] = []
                for app in ctrl_app:
                    if app not in applicability[req_id]:
                        applicability[req_id].append(app)
        return owner, applicability, per_control

    def _requirements_for(
        self,
        idx: int,
        control: ssg.controls.Control,
        owner: Dict[str, int],
        applicability: Dict[str, List[str]],
        per_control: List[List[Tuple[str, str]]],
    ) -> List[Dict[str, Any]]:
        """Build a control's assessment-requirements from the ownership plan."""
        reqs: List[Dict[str, Any]] = []
        seen_here: set = set()
        for req_id, text in per_control[idx]:
            if req_id in seen_here:
                continue
            seen_here.add(req_id)
            if owner[req_id] != idx:
                continue  # owned by another control; ids are unique per catalog
            reqs.append({
                "id": req_id,
                "state": "Active",
                "text": text,
                "applicability": applicability[req_id],
            })

        if not reqs:
            cac_status = control.status if control.status else "pending"
            if per_control[idx]:
                # Every rule of this control is declared by another control
                # (requirement ids are unique per catalog). Keep the link
                # readable: name the rules and who declares them. The
                # placeholder describes THIS control, so it carries this
                # control's own applicability, not its owners'.
                shared: List[str] = []
                for req_id, text in per_control[idx]:
                    if text.startswith("Rule '") and req_id not in shared:
                        shared.append(req_id)
                listed = [
                    f"{req_id} (declared by {self.policy.controls[owner[req_id]].id})"
                    for req_id in shared[:_SHARED_LISTING_LIMIT]
                ]
                if len(shared) > _SHARED_LISTING_LIMIT:
                    listed.append(f"and {len(shared) - _SHARED_LISTING_LIMIT} more")
                reqs.append({
                    "id": f"{control.id}-shared-requirements",
                    "state": "Active",
                    "text": (
                        "The requirements for this control are declared by "
                        "other controls in this catalog (requirement ids are "
                        "unique per catalog)"
                        + (": " + "; ".join(listed) + "." if listed else ".")
                    ),
                    "applicability": self._applicability_for(control),
                })
            else:
                reqs.append({
                    "id": f"{control.id}-no-automated-check",
                    "state": "Active",
                    "text": (
                        f"This control has no automated checks. "
                        f"ComplianceAsCode status: {cac_status}. Manual assessment required."
                    ),
                    "applicability": self._applicability_for(control),
                })
        return reqs

    def _build_control(
        self, control: ssg.controls.Control, requirements: List[Dict[str, Any]]
    ) -> Dict[str, Any]:
        group = self.framework.group_for(control.id)
        cac_status = control.status if control.status else "pending"
        # Gemara requires non-empty title/objective strings; some control files
        # leave the title blank, so fall back to the control id.
        title = control.title or control.id
        return {
            "id": control.id,
            "title": title,
            "objective": self._objective(control) or title,
            "group": group,
            "assessment-requirements": requirements,
            # #Lifecycle: "Active" | "Draft" | "Deprecated" | "Retired"
            "state": map_state(cac_status),
        }

    def build(self) -> Dict[str, Any]:
        """Return a complete ControlCatalog dict ready for serialization."""
        owner, applicability, per_control = self._plan_requirement_ownership()
        controls = [
            self._build_control(
                ctrl,
                self._requirements_for(i, ctrl, owner, applicability, per_control),
            )
            for i, ctrl in enumerate(self.policy.controls)
        ]
        return {
            "metadata": self._metadata(),
            "title": self.policy.title,
            "groups": self._groups(),
            "controls": controls,
        }

    def build_by_group(self) -> Dict[str, Dict[str, Any]]:
        """Return one ControlCatalog dict per group (NIST family / section).

        Mirrors the layout complytime-policies splits the combined catalog into
        (one file per group) for a reduced line count and to keep each catalog
        scoped to a single ``groups`` entry.  Groups with no controls are
        omitted.
        """
        # Bucket controls by their resolved group id. Ownership is planned once
        # across all controls so requirement ids stay unique across the split
        # catalogs (complyctl rejects duplicates if they are bundled together),
        # with applicability unioned across every referencing control.
        owner, applicability, per_control = self._plan_requirement_ownership()
        buckets: Dict[str, List[Dict[str, Any]]] = {}
        for i, ctrl in enumerate(self.policy.controls):
            built = self._build_control(
                ctrl,
                self._requirements_for(i, ctrl, owner, applicability, per_control),
            )
            buckets.setdefault(built["group"], []).append(built)

        by_group: Dict[str, Dict[str, Any]] = {}
        for group in self.framework.groups():
            gid = group["id"]
            fam_controls = buckets.get(gid)
            if not fam_controls:
                continue
            by_group[gid] = {
                "metadata": self._metadata_for_group(gid),
                "title": f"{self.policy.title} - {group['title']}",
                "groups": [self.framework.group_meta(gid)],
                "controls": fam_controls,
            }
        return by_group

    def _metadata_for_group(self, group_id: str) -> Dict[str, Any]:
        meta = self._metadata()
        meta["id"] = self.framework.catalog_group_id(self.product, group_id)
        meta["description"] = self.framework.catalog_group_description(
            self.product, group_id
        )
        return meta
