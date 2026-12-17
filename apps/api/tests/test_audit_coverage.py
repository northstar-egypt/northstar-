"""Audit log coverage tests for submission lifecycle, organization creation, and flag decisions.

Covers audit-logged mutations that were not explicitly asserted in existing test modules:
`submission.update`, `submission.consent`, `submission.needs_info`, `submission.reject`,
`organization.create` (on approving a submission with a new club), and `flag.confirmed` /
`flag.needs_info`.

Evaluated with `pytest -q tests/test_audit_coverage.py` against `northstar_test`.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import date, timedelta
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.audit_log import AuditLog
from app.models.enums import FlagType
from app.services import flags as flag_service

TODAY = date.today()


def _submission_payload(**overrides: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "fullName": "Tariq Samir Mansour",
        "dateOfBirth": (TODAY - timedelta(days=int(22 * 365.25))).isoformat(),
        "sex": "male",
        "nationality": ["EG", "AT"],
        "eligibilityBasis": "egyptian_nationality",
        "position": "CM",
        "clubName": "FC Invented Sud",
        "clubCountry": "AT",
        "competition": "Invented Liga",
        "sourceUrl": "https://example.org/fc-invented-sud/squad",
        "note": "",
        "seasons": [
            {
                "competition": "Invented Liga",
                "season": "2024/25",
                "metrics": {
                    "position_group": "midfielder",
                    "appearances": 20,
                    "minutes_played": 1650,
                    "goals": 3,
                    "assists": 6,
                    "penalty_goals": 0,
                    "yellow_cards": 2,
                    "red_cards": 0,
                },
            }
        ],
        "consent": {"signed": True},
    }
    body.update(overrides)
    return body


def test_submission_update_and_needs_info_are_audited(
    client: TestClient,
    auth: Callable[[str], dict[str, str]],
    db: Session,
    world: dict[str, Any],
) -> None:
    created = client.post("/submissions", json=_submission_payload(), headers=auth("scout"))
    assert created.status_code == 201, created.text
    submission_id = uuid.UUID(created.json()["id"])

    asked = client.post(
        f"/submissions/{submission_id}/decision",
        json={"action": "needs_info", "reason": "Need a clearer squad link."},
        headers=auth("federation"),
    )
    assert asked.status_code == 200, asked.text

    edited = client.put(
        f"/submissions/{submission_id}",
        json=_submission_payload(sourceUrl="https://example.org/fc-invented-sud/players/tariq"),
        headers=auth("scout"),
    )
    assert edited.status_code == 200, edited.text

    rows = list(
        db.execute(
            select(AuditLog)
            .where(AuditLog.entity_type == "player_submission")
            .where(AuditLog.entity_id == submission_id)
        ).scalars()
    )
    by_action = {row.action: row for row in rows}
    assert "submission.needs_info" in by_action
    assert by_action["submission.needs_info"].actor_user_id == world["users"]["federation"].id
    assert "submission.update" in by_action
    assert by_action["submission.update"].actor_user_id == world["users"]["scout"].id


def test_submission_consent_is_audited(
    client: TestClient,
    auth: Callable[[str], dict[str, str]],
    db: Session,
    world: dict[str, Any],
) -> None:
    minor_dob = (TODAY - timedelta(days=int(16 * 365.25))).isoformat()
    created = client.post(
        "/submissions",
        json=_submission_payload(dateOfBirth=minor_dob, consent={"signed": False}),
        headers=auth("scout"),
    )
    assert created.status_code == 201, created.text
    submission_id = uuid.UUID(created.json()["id"])

    consented = client.post(
        f"/submissions/{submission_id}/consent",
        json={"signed": True, "guardianName": "Samir Mansour"},
        headers=auth("federation"),
    )
    assert consented.status_code == 200, consented.text

    row = db.execute(
        select(AuditLog)
        .where(AuditLog.entity_id == submission_id)
        .where(AuditLog.action == "submission.consent")
    ).scalar_one()
    assert row.actor_user_id == world["users"]["federation"].id
    assert row.event_metadata is not None
    assert row.event_metadata["guardian"] is True


def test_submission_rejection_is_audited(
    client: TestClient,
    auth: Callable[[str], dict[str, str]],
    db: Session,
    world: dict[str, Any],
) -> None:
    created = client.post("/submissions", json=_submission_payload(), headers=auth("scout"))
    assert created.status_code == 201, created.text
    submission_id = uuid.UUID(created.json()["id"])

    rejected = client.post(
        f"/submissions/{submission_id}/decision",
        json={"action": "reject", "reason": "Source URL does not list this player."},
        headers=auth("federation"),
    )
    assert rejected.status_code == 200, rejected.text

    row = db.execute(
        select(AuditLog)
        .where(AuditLog.entity_id == submission_id)
        .where(AuditLog.action == "submission.reject")
    ).scalar_one()
    assert row.actor_user_id == world["users"]["federation"].id
    assert row.event_metadata is not None
    assert row.event_metadata["reason"] == "Source URL does not list this player."


def test_submission_approval_new_club_audits_organization_create(
    client: TestClient,
    auth: Callable[[str], dict[str, str]],
    db: Session,
    world: dict[str, Any],
) -> None:
    created = client.post(
        "/submissions",
        json=_submission_payload(clubName="FC Invented Unique 99"),
        headers=auth("scout"),
    )
    assert created.status_code == 201, created.text
    submission_id = uuid.UUID(created.json()["id"])

    approved = client.post(
        f"/submissions/{submission_id}/decision",
        json={"action": "approve", "reason": "Verified against club roster."},
        headers=auth("federation"),
    )
    assert approved.status_code == 200, approved.text

    org_audit = db.execute(
        select(AuditLog)
        .where(AuditLog.entity_type == "organization")
        .where(AuditLog.action == "organization.create")
    ).scalars().first()
    assert org_audit is not None
    assert org_audit.actor_user_id == world["users"]["federation"].id
    assert org_audit.event_metadata is not None
    assert org_audit.event_metadata["from_submission"] == str(submission_id)


def test_flag_confirmed_and_needs_info_are_audited(
    client: TestClient,
    auth: Callable[[str], dict[str, str]],
    db: Session,
    world: dict[str, Any],
) -> None:
    flag_a, _ = flag_service.upsert(
        db,
        player_id=world["players"]["adult_a"].id,
        flag_type=FlagType.FRAUD.value,
        reason="Test fraud flag for audit coverage.",
        evidence={"points": ["row_1"]},
        detector_name="test_detector",
        detector_version="v1",
        fingerprint="audit-cov-a",
        confidence=0.8,
    )
    flag_b, _ = flag_service.upsert(
        db,
        player_id=world["players"]["adult_b"].id,
        flag_type=FlagType.ANOMALY.value,
        reason="Test anomaly flag for audit coverage.",
        evidence={"points": ["row_2"]},
        detector_name="test_detector",
        detector_version="v1",
        fingerprint="audit-cov-b",
        confidence=0.75,
    )
    db.commit()

    res_info = client.post(
        f"/integrity/flags/{flag_a.id}/decision",
        json={"decision": "needs_info", "reason": "Requesting match sheet from club."},
        headers=auth("federation"),
    )
    assert res_info.status_code == 200, res_info.text

    res_confirm = client.post(
        f"/integrity/flags/{flag_b.id}/decision",
        json={"decision": "confirmed", "reason": "Confirmed impossible match total."},
        headers=auth("federation"),
    )
    assert res_confirm.status_code == 200, res_confirm.text

    audit_a = db.execute(
        select(AuditLog)
        .where(AuditLog.entity_type == "flag")
        .where(AuditLog.entity_id == flag_a.id)
    ).scalar_one()
    assert audit_a.action == "flag.needs_info"
    assert audit_a.actor_user_id == world["users"]["federation"].id

    audit_b = db.execute(
        select(AuditLog)
        .where(AuditLog.entity_type == "flag")
        .where(AuditLog.entity_id == flag_b.id)
    ).scalar_one()
    assert audit_b.action == "flag.confirmed"
    assert audit_b.actor_user_id == world["users"]["federation"].id
