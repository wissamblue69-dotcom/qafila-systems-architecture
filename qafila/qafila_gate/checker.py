"""Deterministic Qafila governance gate for experimental dry-run validation.

The module deliberately uses only the Python standard library. It performs no network
calls, does not load plugins, and writes evidence only to caller-selected local paths.
"""
from __future__ import annotations

import csv
import hashlib
import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

SHA_PREFIX = "sha256:"
ALLOWED_CONTENT_TYPES = {"note", "source", "claim", "decision", "sync_intent"}
ALLOWED_CLASSIFICATIONS = {"source", "summary", "inference", "proposal", "hypothesis"}
ALLOWED_STATUSES = {"raw", "normalized", "review", "approved", "rejected", "hold"}
ALLOWED_EXTRACTION_METHODS = {"manual", "api", "export", "browser_visible", "fixture"}
EVENT_KEYS = {
    "event_id", "schema_version", "created_at", "source_ref", "actor_ref",
    "correlation_id", "idempotency_key", "content_type", "payload",
    "provenance", "classification", "status",
}
PAYLOAD_KEYS = {"text", "original_term", "normalized_label", "relations", "payload_hash"}
PROVENANCE_KEYS = {"uri", "locator", "extraction_method", "source_hash", "captured_at"}


@dataclass(frozen=True)
class Finding:
    fixture_id: str
    status: str
    hold_reason: str | None
    payload_hash: str | None
    receipt_hash: str
    policy_version: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "fixture_id": self.fixture_id,
            "status": self.status,
            "hold_reason": self.hold_reason,
            "payload_hash": self.payload_hash,
            "receipt_hash": self.receipt_hash,
            "policy_version": self.policy_version,
        }


def canonical_bytes(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def sha256(value: Any) -> str:
    return SHA_PREFIX + hashlib.sha256(canonical_bytes(value)).hexdigest()


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def load_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def is_sha256(value: Any) -> bool:
    if not isinstance(value, str) or not value.startswith(SHA_PREFIX):
        return False
    digest = value[len(SHA_PREFIX):]
    return len(digest) == 64 and all(char in "0123456789abcdef" for char in digest)


def nonempty_string(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def is_datetime(value: Any) -> bool:
    pattern = r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})"
    if not isinstance(value, str) or re.fullmatch(pattern, value) is None:
        return False
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return False
    return parsed.tzinfo is not None and parsed.utcoffset() is not None


def _bounded_string(value: Any, minimum: int, maximum: int) -> bool:
    return isinstance(value, str) and minimum <= len(value) <= maximum


def event_schema_valid(event: Any) -> bool:
    """Check qafila-event.v1 constraints without an external JSON Schema dependency."""
    if not isinstance(event, dict) or set(event) != EVENT_KEYS:
        return False
    if not re.fullmatch(r"evt_[A-Za-z0-9_-]{8,128}", event["event_id"] if isinstance(event["event_id"], str) else ""):
        return False
    if event["schema_version"] != "qafila-event.v1" or not is_datetime(event["created_at"]):
        return False
    if not _bounded_string(event["source_ref"], 3, 256):
        return False
    if not _bounded_string(event["actor_ref"], 3, 256):
        return False
    if not _bounded_string(event["correlation_id"], 8, 256) or not is_sha256(event["idempotency_key"]):
        return False
    if not isinstance(event["content_type"], str) or event["content_type"] not in ALLOWED_CONTENT_TYPES:
        return False
    if (
        not isinstance(event["classification"], str)
        or event["classification"] not in ALLOWED_CLASSIFICATIONS
        or not isinstance(event["status"], str)
        or event["status"] not in ALLOWED_STATUSES
    ):
        return False

    payload = event["payload"]
    if not isinstance(payload, dict) or set(payload) - PAYLOAD_KEYS or not {"text", "payload_hash"}.issubset(payload):
        return False
    if not _bounded_string(payload["text"], 1, 50000) or not is_sha256(payload["payload_hash"]):
        return False
    for field in ("original_term", "normalized_label"):
        value = payload.get(field)
        if value is not None and not _bounded_string(value, 0, 2048):
            return False
    relations = payload.get("relations")
    if relations is not None and (
        not isinstance(relations, list)
        or len(relations) > 100
        or not all(_bounded_string(item, 1, 256) for item in relations)
    ):
        return False

    return True


def hold(policy: dict[str, Any], fixture_id: str, reason: str, payload_hash: str | None) -> Finding:
    receipt_input = {
        "fixture_id": fixture_id,
        "status": "hold",
        "hold_reason": reason,
        "payload_hash": payload_hash,
        "policy_version": policy["policy_version"],
    }
    return Finding(
        fixture_id=fixture_id,
        status="hold",
        hold_reason=reason,
        payload_hash=payload_hash,
        receipt_hash=sha256(receipt_input),
        policy_version=policy["policy_version"],
    )


def validate_event(event: Any, policy: dict[str, Any], fixture_id: str, operation: str = "validate") -> Finding:
    """Return allow or hold with deterministic reason; never raises for malformed fixture data."""
    payload_hash: str | None = None
    if not event_schema_valid(event):
        return hold(policy, fixture_id, "schema_invalid", payload_hash)
    if operation not in policy["operations"]["allowed"]:
        return hold(policy, fixture_id, "operation_denied", payload_hash)
    if event["source_ref"] not in policy["allowed_sources"]:
        return hold(policy, fixture_id, "source_not_allowed", payload_hash)

    payload = event.get("payload")
    payload_hash = payload["payload_hash"]
    canonical_payload = {key: payload.get(key) for key in sorted(PAYLOAD_KEYS - {"payload_hash"})}
    expected_payload_hash = sha256(canonical_payload)
    if policy.get("require_recomputed_payload_hash") and payload_hash != expected_payload_hash:
        return hold(policy, fixture_id, "payload_hash_mismatch", payload_hash)

    provenance = event.get("provenance")
    required_provenance = policy["required_provenance_fields"]
    if not isinstance(provenance, dict) or set(provenance) != PROVENANCE_KEYS:
        return hold(policy, fixture_id, "provenance_missing", payload_hash)
    if not all(nonempty_string(provenance.get(field)) for field in required_provenance):
        return hold(policy, fixture_id, "provenance_missing", payload_hash)
    if (
        not _bounded_string(provenance["uri"], 3, 4096)
        or not _bounded_string(provenance["locator"], 1, 2048)
        or not isinstance(provenance["extraction_method"], str)
        or provenance["extraction_method"] not in ALLOWED_EXTRACTION_METHODS
        or not is_sha256(provenance["source_hash"])
        or not is_datetime(provenance["captured_at"])
    ):
        return hold(policy, fixture_id, "provenance_missing", payload_hash)

    expected_idempotency = sha256({
        "event_id": event["event_id"],
        "source_ref": event["source_ref"],
        "payload_hash": payload_hash,
    })
    if policy.get("require_recomputed_idempotency_key") and event["idempotency_key"] != expected_idempotency:
        return hold(policy, fixture_id, "idempotency_key_mismatch", payload_hash)

    receipt_input = {
        "fixture_id": fixture_id,
        "status": "allow",
        "payload_hash": payload_hash,
        "policy_version": policy["policy_version"],
        "source_ref": event["source_ref"],
        "schema_version": event["schema_version"],
    }
    return Finding(
        fixture_id=fixture_id,
        status="allow",
        hold_reason=None,
        payload_hash=payload_hash,
        receipt_hash=sha256(receipt_input),
        policy_version=policy["policy_version"],
    )


def validate_batch(
    fixtures: Iterable[tuple[str, Any, str]], policy: dict[str, Any]
) -> list[Finding]:
    """Validate fixtures in order and hold repeated valid idempotency keys."""
    seen_idempotency_keys: set[str] = set()
    findings: list[Finding] = []
    for fixture_id, event, operation in fixtures:
        finding = validate_event(event, policy, fixture_id, operation)
        if finding.status == "allow":
            idempotency_key = event["idempotency_key"]
            if idempotency_key in seen_idempotency_keys:
                finding = hold(policy, fixture_id, "duplicate_event", finding.payload_hash)
            else:
                seen_idempotency_keys.add(idempotency_key)
        findings.append(finding)
    return findings


def iter_fixtures(paths: Iterable[Path]) -> Iterable[tuple[str, dict[str, Any], str]]:
    for path in sorted(paths):
        source = load_json(path)
        yield path.stem, source.get("event", source), source.get("operation", "validate")


def write_jsonl(path: Path, rows: Iterable[dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def write_benchmark(path: Path, experiment_id: str, findings: list[Finding], run_label: str) -> None:
    fields = [
        "experiment_id", "run_label", "fixture_id", "policy_version", "status",
        "hold_reason", "payload_hash", "receipt_hash", "network_egress",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for finding in findings:
            writer.writerow({
                "experiment_id": experiment_id,
                "run_label": run_label,
                "fixture_id": finding.fixture_id,
                "policy_version": finding.policy_version,
                "status": finding.status,
                "hold_reason": finding.hold_reason or "",
                "payload_hash": finding.payload_hash or "",
                "receipt_hash": finding.receipt_hash,
                "network_egress": "deny",
            })
