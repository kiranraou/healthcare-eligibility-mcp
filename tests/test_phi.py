"""PHI safeguards: tokenization, nothing identifying reaches Claude, and audit logging."""

import json
from datetime import date

import pytest
from mcp import Client

from src import agent, audit, llm, service
from src.phi import PhiVault, contains_phi
from tests.test_ai import ScriptedClaude, _text, _tool_use

DOS = date(2026, 10, 2)


def test_tokenize_round_trip_removes_all_identifiers():
    vault = PhiVault()
    result = service.check_eligibility("P001", DOS, save=False)
    assert contains_phi(result)

    tokenized = vault.tokenize(result)
    assert not contains_phi(tokenized)
    assert tokenized["patient"]["patient_id"] == "P001"  # internal ID kept for workflow
    assert tokenized["patient"]["last_name"].startswith("PHI-")
    assert "SMITH" not in tokenized["x12_270"] and "19800412" not in tokenized["x12_270"]

    assert vault.detokenize(tokenized) == result


def test_tokens_are_stable_and_shared_by_key():
    a, b = PhiVault("shared-key"), PhiVault("shared-key")
    assert a.tokenize("John Smith") == b.tokenize("John Smith")
    assert b.detokenize(a.tokenize("Member W123456789")) == "Member W123456789"
    assert PhiVault("other-key").tokenize("Smith") != a.tokenize("Smith")


@pytest.mark.anyio
async def test_mcp_tools_never_return_phi():
    import server

    async with Client(server.mcp) as client:
        found = (await client.call_tool("find_patient", {"name": "John Smith"})).structured_content
        assert found["result"][0]["patient_id"] == "P001"
        assert not contains_phi(found)

        # The model can search with the tokens it was given.
        token_name = f'{found["result"][0]["first_name"]} {found["result"][0]["last_name"]}'
        again = (await client.call_tool("find_patient", {"name": token_name})).structured_content
        assert again["result"][0]["patient_id"] == "P001"

        result = (await client.call_tool("check_patient_eligibility",
                                         {"patient_id": "P001", "include_x12": True})).structured_content
        assert result["status"] == "REJECTED"
        assert not contains_phi(result)

        record = (await client.read_resource("eligibility://patients/P001")).contents[0].text
        assert not contains_phi(record)


def test_explain_sends_no_phi_and_restores_names():
    vault = PhiVault()
    smith = vault.token("Smith")
    claude = ScriptedClaude([_text(f"{smith} was rejected for an invalid member ID.")])
    result = service.check_eligibility("P001", DOS, save=False)

    answer = llm.explain_eligibility(result, client=claude.sync_client())

    assert answer == "Smith was rejected for an invalid member ID."
    assert not contains_phi(claude.requests[0])


@pytest.mark.anyio
async def test_agent_conversation_with_claude_contains_no_phi():
    import server

    claude = ScriptedClaude([
        _tool_use("toolu_1", "check_patient_eligibility", {"patient_id": "P001"}),
        _text("Done."),
    ])
    async with Client(server.mcp) as mcp_client:
        result = await agent.run_with_session(
            "Check John Smith's eligibility (member W123456789, DOB 1980-04-12).",
            mcp_client.session, client=claude.async_client(),
        )

    assert result.answer == "Done."
    everything_claude_saw = json.dumps(claude.requests)
    assert not contains_phi(everything_claude_saw)
    assert "PHI-" in claude.requests[0]["messages"][0]["content"]


def test_audit_log_records_access_without_phi():
    service.check_eligibility("P001", DOS)
    with pytest.raises(service.EligibilityError):
        service.check_eligibility("P999", DOS)

    entries = audit.read()
    check = next(e for e in entries if e["action"] == "eligibility_check")
    assert check["patient_id"] == "P001" and check["status"] == "REJECTED" and check["outcome"] == "success"
    assert {"timestamp", "actor"} <= check.keys()
    assert not contains_phi(audit.log_path().read_text())


@pytest.mark.anyio
async def test_mcp_calls_are_audited():
    import server

    async with Client(server.mcp) as client:
        await client.call_tool("get_patient_coverage", {"patient_id": "P004"})
        await client.call_tool("get_patient_coverage", {"patient_id": "P999"})

    actions = [(e["action"], e["patient_id"], e["outcome"]) for e in audit.read()]
    assert ("mcp_tool:get_patient_coverage", "P004", "success") in actions
    assert ("mcp_tool:get_patient_coverage", "P999", "error") in actions
