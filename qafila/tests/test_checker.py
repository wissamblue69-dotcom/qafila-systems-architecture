from __future__ import annotations

import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from qafila_gate.checker import load_json, validate_batch, validate_event
from qafila_gate.cli import main

ROOT = Path(__file__).resolve().parents[2]
POLICY = load_json(ROOT / "qafila/policy/governance-policy.v1.json")
VALID_EVENT = load_json(ROOT / "qafila/fixtures/positive/01_valid_event.json")["event"]


class EventSchemaTests(unittest.TestCase):
    def finding_for(self, transform):
        event = copy.deepcopy(VALID_EVENT)
        transform(event)
        return validate_event(event, POLICY, "unit-test")

    def test_valid_fixture_is_allowed(self):
        finding = validate_event(VALID_EVENT, POLICY, "valid")
        self.assertEqual(finding.status, "allow")
        self.assertIsNone(finding.hold_reason)

    def test_schema_constraints_fail_closed(self):
        invalid_changes = {
            "invalid_datetime": lambda event: event.update(created_at="not-a-date"),
            "timezone_required": lambda event: event.update(created_at="2026-01-01T00:00:00"),
            "timezone_offset_format": lambda event: event.update(created_at="2026-01-01T00:00:00+0000"),
            "event_id_pattern": lambda event: event.update(event_id="evt_short"),
            "actor_ref_min_length": lambda event: event.update(actor_ref="ab"),
            "correlation_id_min_length": lambda event: event.update(correlation_id="short"),
            "idempotency_hash_format": lambda event: event.update(idempotency_key="sha256:bad"),
            "payload_text_max_length": lambda event: event["payload"].update(text="x" * 50001),
            "payload_optional_type": lambda event: event["payload"].update(original_term=42),
            "relations_max_items": lambda event: event["payload"].update(relations=["r"] * 101),
        }
        for case, transform in invalid_changes.items():
            with self.subTest(case=case):
                finding = self.finding_for(transform)
                self.assertEqual(finding.status, "hold")
                self.assertEqual(finding.hold_reason, "schema_invalid")

    def test_provenance_errors_keep_their_specific_hold_reason(self):
        invalid_changes = {
            "missing_locator": lambda event: event["provenance"].pop("locator"),
            "invalid_source_hash": lambda event: event["provenance"].update(source_hash="sha256:bad"),
            "invalid_capture_time": lambda event: event["provenance"].update(captured_at="yesterday"),
            "invalid_extraction_method": lambda event: event["provenance"].update(extraction_method=[]),
        }
        for case, transform in invalid_changes.items():
            with self.subTest(case=case):
                finding = self.finding_for(transform)
                self.assertEqual(finding.status, "hold")
                self.assertEqual(finding.hold_reason, "provenance_missing")

    def test_unhashable_enum_values_do_not_raise(self):
        for field in ("content_type", "classification", "status"):
            with self.subTest(field=field):
                finding = self.finding_for(lambda event: event.update({field: []}))
                self.assertEqual(finding.hold_reason, "schema_invalid")

    def test_repeated_valid_idempotency_key_is_held(self):
        findings = validate_batch(
            [("first", VALID_EVENT, "validate"), ("second", VALID_EVENT, "validate")],
            POLICY,
        )
        self.assertEqual([finding.status for finding in findings], ["allow", "hold"])
        self.assertEqual(findings[1].hold_reason, "duplicate_event")

    def test_mixed_expectation_does_not_pass_for_allows_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            artifacts = Path(tmp) / "artifacts"
            args = [
                "qafila-gate",
                "--policy", str(ROOT / "qafila/policy/governance-policy.v1.json"),
                "--fixtures", str(ROOT / "qafila/fixtures/positive"),
                "--artifacts", str(artifacts),
                "--experiment-id", "TEST-MIXED",
                "--run-label", "allows-only",
                "--expect", "mixed",
            ]
            with patch("sys.argv", args):
                self.assertEqual(main(), 1)
            summary = json.loads((artifacts / "summary.json").read_text(encoding="utf-8"))
            self.assertFalse(summary["passed"])


if __name__ == "__main__":
    unittest.main()
