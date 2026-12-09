"""Builds a Gemara GuidanceCatalog from the NIST 800-53 Rev 5 OSCAL catalog.

The GuidanceCatalog is the abstract "what should be" layer — it contains the
official NIST 800-53 control text (objectives, statements, guidance prose)
independent of any particular platform or implementation.

Sources:
  - OSCAL catalog: utils/nist_sync/data/nist_800_53_rev5_catalog.json
  - Baseline profiles: utils/nist_sync/data/nist_800_53_rev5_{low,moderate,high}_baseline.json
"""

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

import ssg.controls

from .catalog import NIST_FAMILIES
from .frameworks import Framework, effective_levels
from .schema import GEMARA_VERSION

BASELINES = ["low", "moderate", "high"]


def _load_json(path: Union[str, Path]) -> Any:
    with open(path) as f:
        return json.load(f)


def _build_baseline_index(data_dir: Union[str, Path]) -> Dict[str, List[str]]:
    """Return dict mapping control_id (lowercase) -> list of applicable baseline IDs."""
    index: Dict[str, List[str]] = {}
    for baseline in BASELINES:
        path = Path(data_dir) / f"nist_800_53_rev5_{baseline}_baseline.json"
        if not path.exists():
            continue
        data = _load_json(path)
        for imp in data["profile"].get("imports", []):
            for incl in imp.get("include-controls", []):
                for ctrl_id in incl.get("with-ids", []):
                    ctrl_id = ctrl_id.lower()
                    if ctrl_id not in index:
                        index[ctrl_id] = []
                    index[ctrl_id].append(baseline)
    return index


def _build_param_index(
    ctrl: Dict[str, Any], parent_params: Optional[Dict[str, str]] = None
) -> Dict[str, str]:
    """Build param_id -> label dict for {{ insert: param, ... }} substitution."""
    index: Dict[str, str] = dict(parent_params) if parent_params else {}
    for param in ctrl.get("params", []):
        pid = param.get("id", "")
        label = param.get("label", "")
        if not label:
            select = param.get("select", {})
            if isinstance(select, dict):
                choices = select.get("choice", [])
                label = " or ".join(c for c in choices if isinstance(c, str))
        index[pid] = label or pid
    return index


_PARAM_RE = re.compile(r"\{\{\s*insert:\s*param,\s*([^}]+?)\s*\}\}")


def _sub_params(text: str, param_index: Dict[str, str]) -> str:
    """Replace OSCAL {{ insert: param, ID }} markers with human-readable labels."""
    def replacer(m: "re.Match[str]") -> str:
        pid = m.group(1).strip()
        return param_index.get(pid, f"[{pid}]")
    return _PARAM_RE.sub(replacer, text)


def _collect_part_prose(parts: List[Dict[str, Any]], name: str, param_index: Dict[str, str]) -> str:
    """Return prose from the first part matching name, substituting params."""
    for part in parts:
        if part.get("name") != name:
            continue
        prose = part.get("prose", "").strip()
        if prose:
            return _sub_params(prose, param_index)
        # Empty top-level prose: join sub-part items
        items = [
            _sub_params(sp.get("prose", "").strip(), param_index)
            for sp in part.get("parts", [])
            if sp.get("prose", "").strip()
        ]
        return " ".join(items)
    return ""


def _build_statements(
    parts: List[Dict[str, Any]], ctrl_id: str, param_index: Dict[str, str]
) -> List[Dict[str, str]]:
    """Build Gemara Statement list from OSCAL statement sub-parts."""
    statements: List[Dict[str, str]] = []
    for part in parts:
        if part.get("name") != "statement":
            continue
        top_prose = part.get("prose", "").strip()
        if top_prose:
            statements.append({
                "id": f"{ctrl_id}--stmt",
                "text": _sub_params(top_prose, param_index),
            })
        else:
            for i, sp in enumerate(part.get("parts", []), 1):
                sp_prose = sp.get("prose", "").strip()
                if sp_prose:
                    statements.append({
                        "id": f"{ctrl_id}--stmt-{i}",
                        "text": _sub_params(sp_prose, param_index),
                    })
    return statements


def _build_guideline(
    ctrl: Dict[str, Any],
    family_id: str,
    param_index: Dict[str, str],
    baseline_index: Dict[str, List[str]],
    all_baselines: List[str],
) -> Dict[str, Any]:
    """Convert one OSCAL control to a Gemara Guideline dict."""
    ctrl_id = ctrl["id"].lower()
    parts = ctrl.get("parts", [])

    # Objective: statement prose (verbatim NIST text), fall back to title
    objective = _collect_part_prose(parts, "statement", param_index)
    if not objective:
        objective = ctrl.get("title", ctrl_id)

    # Applicability: which baselines include this control
    applicability = baseline_index.get(ctrl_id)

    # Detailed statements from OSCAL statement sub-parts
    statements = _build_statements(parts, ctrl_id, param_index)

    # Rationale from OSCAL guidance prose
    guidance_prose = _collect_part_prose(parts, "guidance", param_index)

    guideline = {
        "id": ctrl_id,
        "title": ctrl["title"],
        "objective": objective,
        "group": family_id,
        "state": "Active",
    }

    if applicability:
        guideline["applicability"] = applicability

    if statements:
        guideline["statements"] = statements

    if guidance_prose:
        guideline["rationale"] = {
            "importance": guidance_prose,
            "goals": [f"Satisfy NIST 800-53 Rev 5 control {ctrl_id.upper()}"],
        }

    return guideline


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class GemaraGuidanceCatalogBuilder:
    """Builds a Gemara GuidanceCatalog from the NIST 800-53 OSCAL catalog."""

    def __init__(
        self,
        oscal_catalog: Optional[Dict[str, Any]],
        data_dir: Optional[Union[str, Path]] = None,
    ) -> None:
        """
        Args:
            oscal_catalog: Parsed OSCAL catalog dict (top-level with 'catalog' key,
                           or already the inner 'catalog' dict).
            data_dir: Path to the directory containing baseline JSON files.
                      When provided, control applicability is set from the baselines.
        """
        raw = oscal_catalog if isinstance(oscal_catalog, dict) else {}
        self._catalog = raw.get("catalog", raw)
        if data_dir:
            self._baseline_index = _build_baseline_index(data_dir)
        else:
            self._baseline_index = {}

    def _metadata(self) -> Dict[str, Any]:
        return {
            "id": "nist-800-53-rev5-guidance",
            "type": "GuidanceCatalog",
            "gemara-version": GEMARA_VERSION,
            "description": (
                "NIST Special Publication 800-53 Revision 5 — Security and Privacy Controls "
                "for Information Systems and Organizations. This catalog provides the abstract "
                "'what should be' layer: official control objectives and guidance prose."
            ),
            "author": {
                "id": "nist",
                "name": "National Institute of Standards and Technology",
                "type": "Human",
                "uri": "https://csrc.nist.gov/publications/detail/sp/800-53/rev-5/final",
            },
            "version": "Revision 5",
            "date": _now_iso(),
            "applicability-groups": [
                {
                    "id": "low",
                    "title": "Low Baseline",
                    "description": "NIST 800-53 Low Impact Baseline",
                },
                {
                    "id": "moderate",
                    "title": "Moderate Baseline",
                    "description": "NIST 800-53 Moderate Impact Baseline",
                },
                {
                    "id": "high",
                    "title": "High Baseline",
                    "description": "NIST 800-53 High Impact Baseline",
                },
            ],
        }

    def _groups(self) -> List[Dict[str, str]]:
        return [
            {
                "id": fam_id,
                "title": fam_title,
                "description": f"NIST 800-53 {fam_id.upper()} family: {fam_title}",
            }
            for fam_id, fam_title in NIST_FAMILIES.items()
        ]

    def build(self) -> Dict[str, Any]:
        """Return a complete GuidanceCatalog dict ready for serialization."""
        guidelines: List[Dict[str, Any]] = []
        for oscal_group in self._catalog.get("groups", []):
            family_id = oscal_group.get("id", "").lower()
            if family_id not in NIST_FAMILIES:
                continue
            for ctrl in oscal_group.get("controls", []):
                param_index = _build_param_index(ctrl)
                guidelines.append(
                    _build_guideline(ctrl, family_id, param_index, self._baseline_index, BASELINES)
                )
                # Enhancements (ac-2.1, ac-2.2, …) — merge parent params
                for enh in ctrl.get("controls", []):
                    enh_params = _build_param_index(enh, parent_params=param_index)
                    guidelines.append(
                        _build_guideline(enh, family_id, enh_params, self._baseline_index, BASELINES)
                    )

        return {
            "metadata": self._metadata(),
            "title": "NIST Special Publication 800-53 Revision 5",
            "type": "Standard",
            "groups": self._groups(),
            "guidelines": guidelines,
        }


class GenericGuidanceCatalogBuilder:
    """Synthesize a GuidanceCatalog for a non-NIST framework from a CaC Policy.

    Frameworks other than NIST have no external guidance source (OSCAL), so the
    abstract "what should be" layer is derived directly from the control file:
    one guideline per control, grouped exactly like the ControlCatalog.  This
    keeps every framework's bundle a full three-layer artifact (guidance +
    catalog + policy).
    """

    def __init__(
        self,
        policy: ssg.controls.Policy,
        framework: Framework,
        guidance_id: Optional[str] = None,
        version: Optional[str] = None,
    ) -> None:
        self.policy = policy
        self.framework = framework
        self.guidance_id = guidance_id or framework.guidance_id()
        self.version = version or framework.version_label
        # Declared levels plus any a control references but the file never
        # declares, so a guideline's applicability always resolves to a group.
        self._levels = effective_levels(policy)

    def _metadata(self) -> Dict[str, Any]:
        return {
            "id": self.guidance_id,
            "type": "GuidanceCatalog",
            "gemara-version": GEMARA_VERSION,
            "description": (
                f"{self.framework.long_name} guidance, derived from the "
                "ComplianceAsCode control file. Provides the abstract "
                "'what should be' layer: one guideline per control."
            ),
            "author": dict(self.framework.author),
            "version": self.version,
            "date": _now_iso(),
            "applicability-groups": [
                {
                    "id": level_id,
                    "title": f"{level_id.capitalize()} Baseline",
                    "description": f"{self.framework.short_name} {level_id.capitalize()} level",
                }
                for level_id, _ in self._levels
            ],
        }

    def build(self) -> Dict[str, Any]:
        guidelines: List[Dict[str, Any]] = []
        seen = set()
        for ctrl in self.policy.controls:
            if ctrl.id in seen:
                continue
            seen.add(ctrl.id)
            # Schema requires non-empty strings; control files may omit titles.
            title = ctrl.title or ctrl.id
            # The objective is the control's own description when it has one
            # (ANSSI recommendations, CIS rationale text, ...); the title only
            # when it does not. Collapsing to the title discarded the text that
            # says what the guideline actually asks for.
            description = " ".join((getattr(ctrl, "description", None) or "").split())
            guideline = {
                "id": ctrl.id,
                "title": title,
                "objective": description or title,
                "group": self.framework.group_for(ctrl.id),
                "state": "Active",
            }
            if ctrl.levels:
                guideline["applicability"] = list(dict.fromkeys(ctrl.levels))
            guidelines.append(guideline)

        return {
            "metadata": self._metadata(),
            "title": self.framework.long_name,
            "type": "Standard",
            "groups": self.framework.groups(),
            "guidelines": guidelines,
        }
