"""An Iranian party's national code / national id and economic code are
checked when saved (422) and by the مؤدیان readiness check (issue #3):
0012345678, 1111111111, «123» and 11053639140 were stored and only failed
later at the tax organisation."""
from __future__ import annotations

import uuid

import pytest

from app.utils.ir_ids import valid_economic_code, valid_legal_id, valid_national_code, valid_party_national_id
from tests.test_cheque_lifecycle import Books, _company, _login  # noqa: F401
from tests.test_moadian import _invoice, _setup, co  # noqa: F401 — the Iranian company fixture


@pytest.mark.parametrize("code,ok", [
    ("0499370899", True), ("0013542419", True), ("۰۴۹۹۳۷۰۸۹۹", True),
    ("0684159415", False), ("0012345678", False), ("1111111111", False), ("0000000000", False),
    ("123", False), ("04993708990", False), ("049937089x", False), ("", False), (None, False),
])
def test_national_code(code, ok):
    assert valid_national_code(code) is ok


@pytest.mark.parametrize("code,ok", [
    ("10380284790", True), ("14007650912", True), ("۱۰۳۸۰۲۸۴۷۹۰", True),
    ("11053639140", False), ("10101010101", False), ("10100000003", False), ("1038028479", False),
])
def test_legal_id(code, ok):
    assert valid_legal_id(code) is ok


def test_party_ids_by_length():
    assert valid_party_national_id("0499370899") and valid_party_national_id("10380284790")
    assert not valid_party_national_id("123") and not valid_party_national_id("041234567890")
    assert valid_economic_code("10380284790") and valid_economic_code("0499370899")
    assert valid_economic_code("411111111111") and valid_economic_code("41111111111111")   # 12 / 14 digits
    assert not valid_economic_code("11053639140") and not valid_economic_code("123")
    assert not valid_economic_code("4111111111111") and not valid_economic_code("4111-111")


def _party(api, **ids):
    return api.post("/entities", json={"type": "client", "name": f"خریدار {uuid.uuid4().hex[:6]}", **ids})


def test_an_iranian_company_refuses_bad_ids(co):
    api, _ = co
    for ids in ({"national_id": "0684159415"}, {"national_id": "1111111111"}, {"national_id": "0012345678"},
                {"national_id": "123"}, {"economic_code": "11053639140"}):
        r = _party(api, **ids)
        assert r.status_code == 422, ids
        assert "not valid" in r.json()["detail"]
    for ids in ({"national_id": "0499370899"}, {"national_id": "۰۰۱۳۵۴۲۴۱۹"},
                {"national_id": "10380284790", "economic_code": "10380284790"}, {"economic_code": "411111111111"},
                {"national_id": "", "economic_code": None}):
        assert _party(api, **ids).status_code == 201, ids


def test_an_edit_is_checked_too(co):
    api, _ = co
    e = _party(api, national_id="0499370899").json()
    assert api.patch(f"/entities/{e['id']}", json={"national_id": "0499370898"}).status_code == 422
    assert api.patch(f"/entities/{e['id']}", json={"economic_code": "11053639140"}).status_code == 422
    assert api.get(f"/entities/{e['id']}").json()["national_id"] == "0499370899"
    assert api.patch(f"/entities/{e['id']}", json={"phone": "02188776655"}).status_code == 200   # ids untouched
    assert api.patch(f"/entities/{e['id']}", json={"national_id": ""}).status_code == 200      # cleared


def test_the_refusal_is_in_persian(co):
    api, _ = co
    r = api.post("/entities", json={"type": "client", "name": "نادرست", "national_id": "1111111111"},
                 headers={"X-UI-Language": "fa"})
    assert r.status_code == 422 and "کد/شناسه ملی معتبر نیست" in r.json()["detail"]


@pytest.fixture()
def uk(client, db):
    from tests.test_admin_audit import _purge_company
    cid = _company(db, "uk", "GBP")
    yield Books(db, _login(client, cid), cid)
    client.cookies.clear()
    db.rollback()
    _purge_company(db, cid)


def test_other_countries_keep_their_own_ids(uk):
    # a UK party's national id is a National Insurance number, not a کد ملی
    assert _party(uk.api, national_id="AB123456C").status_code == 201


def test_moadian_readiness_checks_a_stored_id(co, db):
    """Parties saved before the check, or by another path, are still caught
    before the invoice goes to the tax organisation."""
    from app.db.tenant import use_company
    from app.models.entity import Entity
    api, cid = co
    _setup(api)
    e = _party(api, national_id="0499370899", postal_code="1234567890").json()
    inv = _invoice(api, e)
    preview = lambda: api.get(f"/moadian/invoices/{inv['id']}/preview").json()  # noqa: E731
    assert preview()["problems"] == []
    for nid, econ, says in (("0012345678", None, "check digit"), ("1111111111", None, "check digit"),
                            ("123", "10380284790", "10 digits"), ("0499370899", "11053639140", "economic code")):
        with use_company(cid):
            row = db.get(Entity, uuid.UUID(e["id"]))
            row.national_id, row.economic_code = nid, econ
            db.commit()
        db.expunge_all()
        pv = preview()
        assert pv["ready"] is False and any(says in p for p in pv["problems"]), (nid, econ, pv["problems"])


def test_the_ai_assistant_cannot_save_a_bad_economic_code(co, db):
    """The assistant's create/update cards carry an economic code too: one
    that fails its check is refused when proposed and when confirmed, and
    nothing is stored (review of #3)."""
    import asyncio

    from fastapi import HTTPException
    from sqlalchemy import select

    from app.db.tenant import use_company
    from app.models.ai_accountant import AIProposal
    from app.models.entity import Entity
    from app.services.ai_accountant.base import ToolContext, ToolError
    from app.services.ai_accountant.execute_service import execute_proposal
    from app.services.ai_accountant.proposal_tools import (
        ProposeCreateEntity,
        ProposeCreateEntityInput,
        ProposeUpdateEntity,
        ProposeUpdateEntityInput,
    )
    _, cid = co
    name = f"خریدار تازه {uuid.uuid4().hex[:6]}"
    with use_company(cid):
        e = Entity(type="client", name=f"مشتری {uuid.uuid4().hex[:6]}", economic_code="10380284790")
        db.add(e)
        db.commit()
        ctx = ToolContext(db=db, user_id="u-ir-ids", username="t", user_message="کد اقتصادی 11053639140")
        with pytest.raises(ToolError):
            asyncio.run(ProposeCreateEntity().run(
                ctx, ProposeCreateEntityInput(name=name, type="client", economic_code="11053639140")))
        with pytest.raises(ToolError):
            asyncio.run(ProposeUpdateEntity().run(
                ctx, ProposeUpdateEntityInput(entity_id=str(e.id), economic_code="11053639140")))
        # a card that already holds the bad code is refused on Confirm
        for tool, payload in (
                ("propose_create_entity", {"name": name, "type": "client",
                                           "details": {"economic_code": "11053639140"}}),
                ("propose_update_entity", {"entity_id": str(e.id), "new_name": None, "new_type": None,
                                           "details": {"economic_code": "11053639140"}})):
            token = uuid.uuid4()
            db.add(AIProposal(confirmation_token=token, user_id="u-ir-ids", tool_name=tool,
                              tool_input=payload, status="pending"))
            db.commit()
            with pytest.raises(HTTPException) as refused:
                execute_proposal(db, confirmation_token=str(token), actor_user_id="u-ir-ids", actor_username="t")
            assert refused.value.status_code == 422 and "not valid" in refused.value.detail
            db.rollback()
        db.expire_all()
        assert db.get(Entity, e.id).economic_code == "10380284790"
        assert db.execute(select(Entity.id).where(Entity.name == name)).first() is None
        # a valid code still goes through
        out = asyncio.run(ProposeUpdateEntity().run(
            ctx, ProposeUpdateEntityInput(entity_id=str(e.id), economic_code="14007650912")))
        execute_proposal(db, confirmation_token=out["confirmation_token"], actor_user_id="u-ir-ids",
                         actor_username="t")
        db.expire_all()
        assert db.get(Entity, e.id).economic_code == "14007650912"


def test_completing_a_migrated_party_checks_its_economic_code(co, db):
    """The migration queue's «complete this party» form saves an economic code
    too (review of #3)."""
    from app.db.tenant import use_company
    from app.models.entity import Entity
    from tests.test_migration_import import HEADER_4, HEADER_TAFSILI, _ss_xml, _upload
    api, cid = co
    tafsili = _ss_xml([HEADER_TAFSILI, ["50003", "مشتري كدچك", "طرف مقابل", "0", "0", "90.0000", "0"]])
    kol_file = _ss_xml([HEADER_4, ["7810", "موازنه كدچك", "0", "0", "0.0000", "90.0000"],
                        ["7811", "مقابل كدچك", "0", "0", "90.0000", "0.0000"]])
    r = api.post("/migration/import/preview", files=_upload([("tafsili.xls", tafsili), ("kol.xls", kol_file)]))
    assert api.post("/migration/import/confirm", json={"token": r.json()["token"], "opening": "replace"}).status_code == 200
    rec = next(p for p in api.get("/migration/pending").json() if p["entity_name"] == "مشتری کدچک")
    resp = api.post(f"/migration/pending/{rec['id']}/resolve",
                    json={"fields": {"address": "تهران", "phone": "02122334455", "economic_code": "11053639140"}})
    assert resp.status_code == 422 and "not valid" in resp.json()["detail"]
    with use_company(cid):
        db.expire_all()
        ent = db.get(Entity, uuid.UUID(rec["entity_id"]))
        assert ent.economic_code is None and ent.address is None
