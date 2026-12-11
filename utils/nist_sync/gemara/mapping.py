"""Builds a Gemara MappingDocument linking CaC controls to rule IDs."""

import re
from datetime import datetime, timezone
from typing import Any, Dict, Optional

import ssg.controls

from .builddata import is_rule_attribute_assignment
from .frameworks import Framework, NistFramework, product_display
from .schema import GEMARA_VERSION
from .status_map import (
    has_mapping,
    map_confidence,
    map_relationship,
    map_strength,
)

_VAR_ASSIGN_RE = re.compile(r'^[a-z][a-z0-9_]*=[^\s]+$')

_RULES_REF_ID = "cac-rules"


def _is_variable_assignment(rule_entry: str) -> bool:
    return bool(_VAR_ASSIGN_RE.match(rule_entry))


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class GemaraMappingBuilder:
    """Builds a Gemara MappingDocument from CaC policy controls."""

    def __init__(
        self,
        product: str,
        catalog_id: str,
        policy: ssg.controls.Policy,
        framework: Optional[Framework] = None,
        version: Optional[str] = None,
    ) -> None:
        self.product = product
        self.catalog_id = catalog_id
        self.policy = policy
        self.framework = framework or NistFramework()
        self.version = version or self.framework.version_label
        self._catalog_ref_id = self.framework.mapping_catalog_ref_id()

    def _metadata(self) -> Dict[str, Any]:
        mapping_id = f"{self.catalog_id}-rules-mapping"
        return {
            "id": mapping_id,
            "type": "MappingDocument",
            "gemara-version": GEMARA_VERSION,
            "description": self.framework.mapping_description(self.product),
            "author": dict(self.framework.author),
            "date": _now_iso(),
            # #MappingReference requires id, title, version (version is required)
            "mapping-references": [
                {
                    "id": self._catalog_ref_id,
                    "title": self.framework.mapping_catalog_ref_title(self.product),
                    "version": self.version,
                    "url": "https://github.com/ComplianceAsCode/content",
                },
                {
                    "id": _RULES_REF_ID,
                    "title": f"ComplianceAsCode {product_display(self.product)} Rules",
                    "version": "1.0.0",
                    "url": "https://github.com/ComplianceAsCode/content",
                },
            ],
        }

    def _build_mapping_entry(self, control: ssg.controls.Control, rule_id: str) -> Dict[str, Any]:
        cac_status = control.status if control.status else "pending"
        relationship = map_relationship(cac_status) or "implements"
        strength = map_strength(cac_status) or 5
        confidence = map_confidence(cac_status) or "Medium"

        rationale = (
            control.notes.strip()
            if getattr(control, "notes", None)
            else "Automated enforcement via ComplianceAsCode rule"
        )

        return {
            "id": f"{control.id}--{rule_id}",
            "source": control.id,
            "relationship": relationship,
            "targets": [
                {
                    "entry-id": rule_id,
                    "strength": strength,
                    # #ConfidenceLevel: "Undetermined" | "Low" | "Medium" | "High"
                    "confidence-level": confidence,
                    "rationale": rationale,
                }
            ],
        }

    def build(self) -> Dict[str, Any]:
        """Return a complete MappingDocument dict ready for serialization."""
        mappings = []
        seen_ids = set()

        for control in self.policy.controls:
            cac_status = control.status if control.status else "pending"
            if not has_mapping(cac_status):
                continue

            for rule_entry in (control.rules or []):
                if _is_variable_assignment(rule_entry):
                    continue
                if is_rule_attribute_assignment(rule_entry):
                    # Rule-level override (e.g. "rule.role=unscored"), not a rule.
                    continue

                mapping_id = f"{control.id}--{rule_entry}"
                if mapping_id in seen_ids:
                    continue
                seen_ids.add(mapping_id)

                mappings.append(self._build_mapping_entry(control, rule_entry))

        return {
            "metadata": self._metadata(),
            "title": self.framework.mapping_title(self.product),
            # source-reference uses reference-id pointing to a mapping-reference
            "source-reference": {
                "reference-id": self._catalog_ref_id,
                # #EntryType: Guideline|Statement|Control|AssessmentRequirement|...
                "entry-type": "Control",
            },
            "target-reference": {
                "reference-id": _RULES_REF_ID,
                "entry-type": "AssessmentRequirement",
            },
            "mappings": mappings,
        }
