"""SARIF 2.1.0 report of a validation, for code-scanning tools in CI.

The structure follows the OASIS SARIF 2.1.0 standard: one ``run`` whose
``tool.driver`` lists the rules that fired and whose ``results`` carry the
rule id, level, message and the line of the SPED file.
"""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
from typing import Any, Final

from sped.validation.context import ValidationIssue
from sped.validation.rules import RULES

SARIF_VERSION: Final = "2.1.0"
SARIF_SCHEMA: Final = "https://json.schemastore.org/sarif-2.1.0.json"
_INFORMATION_URI: Final = "https://github.com/hadagalberto/sped-py"


def _rule(rule_id: str) -> dict[str, Any]:
    rule = RULES.get(rule_id)
    if rule is None:
        return {"id": rule_id}
    return {
        "id": rule.id,
        "shortDescription": {"text": rule.title},
        "fullDescription": {"text": rule.source},
        "defaultConfiguration": {"level": rule.severity.value},
    }


def _result(issue: ValidationIssue, uri: str, index: dict[str, int]) -> dict[str, Any]:
    location: dict[str, Any] = {"artifactLocation": {"uri": uri}}
    if issue.line_no >= 1:
        location["region"] = {"startLine": issue.line_no}
    return {
        "ruleId": issue.rule,
        "ruleIndex": index[issue.rule],
        "level": issue.severity.value,
        "message": {"text": issue.message},
        "locations": [{"physicalLocation": location}],
        "properties": {"register": issue.code},
    }


def to_sarif(
    issues: Iterable[ValidationIssue], artifact: str | Path, *, version: str = ""
) -> dict[str, Any]:
    """Return the SARIF 2.1.0 log of ``issues`` found in ``artifact``."""
    found = list(issues)
    rule_ids = list(dict.fromkeys(issue.rule for issue in found))
    index = {rule_id: position for position, rule_id in enumerate(rule_ids)}
    uri = Path(artifact).as_posix()
    driver: dict[str, Any] = {
        "name": "sped-py",
        "informationUri": _INFORMATION_URI,
        "rules": [_rule(rule_id) for rule_id in rule_ids],
    }
    if version:
        driver["version"] = version
    return {
        "$schema": SARIF_SCHEMA,
        "version": SARIF_VERSION,
        "runs": [
            {
                "tool": {"driver": driver},
                "artifacts": [{"location": {"uri": uri}}],
                "results": [_result(issue, uri, index) for issue in found],
            }
        ],
    }
