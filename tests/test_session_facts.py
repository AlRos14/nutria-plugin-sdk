"""Typed session facts and their placement in operation facts and provider receipts."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from nutria_plugin import (
    SESSION_FACTS_CONFORMANCE_VECTORS,
    SESSION_FACTS_CONFLICT,
    SESSION_FACTS_DIFF_INCOMPLETE,
    SESSION_FACTS_MALFORMED,
    SESSION_FACTS_OPERATION_VERIFICATION_MISMATCH,
    OperationFacts,
    SessionFacts,
    SessionFactsError,
    check_session_facts,
    extract_session_facts,
    parse_session_facts,
)
from nutria_plugin.operator import _session_facts_payload


def test_session_vectors_match_the_reference_rule() -> None:
    for vector in SESSION_FACTS_CONFORMANCE_VECTORS:
        assert check_session_facts(vector["facts"]) == vector["violations"], vector["name"]


def test_closed_session_facts_are_typed() -> None:
    facts = SessionFacts.model_validate(_session_facts_payload())

    assert facts.entry_ref == "entry:nutrivip:server:1"
    assert facts.files.created == 1
    assert facts.files.modified == 2
    assert facts.claimed_paths == 3
    assert facts.verification.state == "verified"
    assert [item.check_id for item in facts.verification.checks] == [
        "home-status",
        "error-log",
        "sshd",
    ]
    assert facts.rollback is None


def test_operation_facts_lift_session_facts_from_the_provider_receipt() -> None:
    payload = _session_facts_payload()
    facts = OperationFacts(
        provider_outcome="succeeded",
        mutation="confirmed",
        verification="verified",
        provider_receipt={"session_facts": payload, "commit": payload["commit_sha"]},
    )

    assert facts.session_facts is not None
    assert facts.session_facts.entry_ref == payload["entry_ref"]
    assert facts.session_facts.commit_sha == payload["commit_sha"]


def test_operation_facts_accept_the_typed_field_and_reject_a_conflict() -> None:
    payload = _session_facts_payload()
    facts = OperationFacts(
        provider_outcome="succeeded",
        mutation="confirmed",
        verification="verified",
        session_facts=payload,
    )
    assert facts.session_facts is not None

    with pytest.raises(ValidationError, match=SESSION_FACTS_CONFLICT):
        OperationFacts(
            provider_outcome="succeeded",
            mutation="confirmed",
            verification="verified",
            session_facts=_session_facts_payload(claimed_paths=1),
            provider_receipt={"session_facts": _session_facts_payload(claimed_paths=2)},
        )


def test_malformed_nested_session_facts_use_a_stable_code() -> None:
    with pytest.raises(ValidationError, match=SESSION_FACTS_MALFORMED):
        OperationFacts(
            provider_outcome="succeeded",
            mutation="confirmed",
            verification="verified",
            provider_receipt={"session_facts": {"entry_ref": "x"}},
        )


def test_operation_facts_verification_must_match_the_session_verification() -> None:
    with pytest.raises(
        ValidationError, match=SESSION_FACTS_OPERATION_VERIFICATION_MISMATCH
    ):
        OperationFacts(
            provider_outcome="succeeded",
            mutation="confirmed",
            verification="verified",
            session_facts=_session_facts_payload(
                verification={
                    "state": "mismatch",
                    "checks": [{"check_id": "home-status", "state": "mismatch"}],
                }
            ),
        )


def test_extract_session_facts_reads_the_supported_shapes() -> None:
    payload = _session_facts_payload()
    direct = SessionFacts.model_validate(payload)
    structured = {"ok": True, "operation_facts": {"session_facts": payload}}
    operation_facts = {"provider_receipt": {"session_facts": payload}}
    receipt = {"provider_receipt": {"session_facts": payload}}
    attribute = SimpleNamespace(
        session_facts=None, provider_receipt={"session_facts": payload}
    )
    operation = OperationFacts(
        provider_outcome="succeeded",
        mutation="confirmed",
        verification="verified",
        session_facts=payload,
    )
    direct_receipt = OperationFacts(
        provider_outcome="succeeded",
        mutation="confirmed",
        verification="verified",
        provider_receipt=payload,
    )

    assert direct_receipt.session_facts == direct
    assert extract_session_facts(direct) is direct
    assert extract_session_facts(payload) == direct
    assert extract_session_facts(structured) == direct
    assert extract_session_facts(operation_facts) == direct
    assert extract_session_facts(operation) == direct
    assert extract_session_facts(receipt) == direct
    assert extract_session_facts(attribute) == direct
    assert extract_session_facts({"ok": True}) is None


def test_parse_session_facts_accepts_json_and_reports_stable_codes() -> None:
    payload = _session_facts_payload()
    assert parse_session_facts(json.dumps(payload)).entry_ref == payload["entry_ref"]

    with pytest.raises(SessionFactsError) as malformed:
        parse_session_facts("{not json")
    assert malformed.value.code == SESSION_FACTS_MALFORMED
    assert malformed.value.violations == (SESSION_FACTS_MALFORMED,)

    with pytest.raises(SessionFactsError) as diff:
        parse_session_facts({**payload, "diff_sha256": None})
    assert SESSION_FACTS_DIFF_INCOMPLETE in diff.value.violations


def test_session_facts_reject_unknown_fields() -> None:
    payload = {**_session_facts_payload(), "remote_paths": ["docs/readme.txt"]}

    with pytest.raises(SessionFactsError) as error:
        parse_session_facts(payload)
    assert SESSION_FACTS_MALFORMED in "".join(error.value.violations)


def test_recovery_extension_cannot_bypass_the_typed_receipt() -> None:
    payload = {**_session_facts_payload(), "unverified_restoration": {"status": "verified"}}
    with pytest.raises(SessionFactsError) as error:
        parse_session_facts(payload)
    assert SESSION_FACTS_MALFORMED in "".join(error.value.violations)
