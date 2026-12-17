"""Files from another accounting program dropped into the chat together (scenarios DE1–DE3).

Eight files from the old program (Sepidar): its four coding files, three trial balances and a
voucher list. The chat took the chart only when every file was one, so the set was taken for a
bank statement (the first coding file has balance columns), the statement import declined it, and
the model was told of no file at all: "I can't see the files", twice (2026-12-17). The rows here
are made up; the columns are the program's own.
"""
from __future__ import annotations

import pytest

from app.models.transaction import TransactionAttachment
from tests.test_chat_sessions_intake import _chart_files, _chat, _upload_attachment
from tests.test_migration_import import _ss_xml

TRIAL_BALANCE = _ss_xml([
    ["كد معين", "معين", "بد طي دوره", "بس طي دوره", "مانده بد", "مانده بس", "خلاف ماهيت"],
    ["761001", "بانك چت", "500.000000", "0.000000", "500.000000", "0.000000", "0"],
    ["771001", "پرداختني چت", "0.000000", "500.000000", "0.000000", "500.000000", "0"],
])
VOUCHER_LIST = _ss_xml([
    ["ش سند", "ش عطف", "ش  فرعي", "تاريخ", "ش روزانه", "نوع سند", "وضعيت سند", "جمع كل", "توضيحات"],
    ["35", "35", "", "1405/01/01", "1", "افتتاحيه", "موقت", "500.0000", "ثبت بابت سند افتتاحيه"],
    ["1", "1", "", "1405/01/02", "1", "عمومي", "موقت", "200.0000", ""],
])
GROUP_TRIAL_BALANCE = _ss_xml([
    ["كد گروه", "گروه", "مانده بد", "مانده بس"],
    ["76", "دارايي چت", "500.0000", "0"],
    ["77", "بدهي چت", "0", "500.0000"],
])


def _upload(auth_client, files):
    return [_upload_attachment(auth_client, name, data, "application/vnd.ms-excel")["id"] for name, data in files]


def test_de1_the_chart_is_taken_with_the_files_sent_beside_it(auth_client):
    # the coding files first, as the user sent them: the first has balance columns
    files = _chart_files() + [("تراز معين.xls", TRIAL_BALANCE), ("اسناد حسابداري.xls", VOUCHER_LIST)]
    resp = _chat(auth_client, "بیا اسنادمون رو با این فایلا آپدیت کن", attachment_ids=_upload(auth_client, files))
    assert resp.status_code == 200, resp.text
    body = resp.json()
    intake = body["intake"]
    assert intake["kind"] == "chart_export" and body["stop_reason"] == "intake"     # no model call
    assert intake["summary"]["tiers"] == {"group": 2, "kol": 2, "tafsili": 1}
    assert intake["set_aside"] == [{"file_name": "تراز معين.xls", "why": "trial_balance"},
                                   {"file_name": "اسناد حسابداري.xls", "why": "voucher_totals"}]
    # each file said with what it is and what to do with it
    assert "تراز معين.xls" in body["text"] and "اسناد حسابداري.xls" in body["text"]

    # the same chart alone: the same staged import (the token is the chart's files only)
    alone = _chat(auth_client, "دوباره", attachment_ids=_upload(auth_client, _chart_files())).json()["intake"]
    assert alone["token"] == intake["token"] and alone["set_aside"] == []

    c = auth_client.post("/migration/import/confirm", json={"token": intake["token"], "opening": "replace"})
    assert c.status_code == 200, c.text


def test_de2_a_voucher_list_without_its_lines_is_said_so(db, tmp_path):
    from app.services.ai_accountant.file_intake import _said, sheets_digest

    p = tmp_path / "اسناد حسابداري.xls"
    p.write_bytes(VOUCHER_LIST)
    att = TransactionAttachment(file_name=p.name, file_path=str(p), content_type="application/vnd.ms-excel",
                                size_bytes=p.stat().st_size)
    digest = sheets_digest([att])
    assert "ثبت بابت سند افتتاحيه" in digest and "totals only" in digest
    for lang in ("en", "fa", "es", "ar"):
        assert "X.xls" in _said(lang, "aside_voucher_totals", names="X.xls")
        assert "X.xls" in _said(lang, "aside_trial_balance", names="X.xls")
        assert "X.xls" in _said(lang, "aside_later", names="X.xls")


def test_de3_sheets_no_importer_takes_still_reach_the_model(auth_client, monkeypatch):
    """A sheet the statement check takes and the statement import then declines: the model reads it,
    rather than a turn with files it isn't told of."""
    import app.api.ai_accountant as api_mod
    from app.services.ai_accountant.anthropic_client import AIAccountantError

    seen: dict = {}

    async def fake_turn(db, **kwargs):
        seen.update(kwargs)
        raise AIAccountantError("stop here")

    monkeypatch.setattr(api_mod, "run_chat_turn", fake_turn)
    ids = _upload(auth_client, [("تراز گروه.xls", GROUP_TRIAL_BALANCE)])
    resp = _chat(auth_client, "این چیه؟", attachment_ids=ids)
    assert resp.status_code == 502            # the fake model's stop, after the turn was built
    assert "تراز گروه.xls" in (seen.get("ocr_context") or "")
    assert "دارايي چت" in seen["ocr_context"]


@pytest.mark.parametrize("name,data,why", [
    ("تراز معين.xls", TRIAL_BALANCE, "trial_balance"),
    ("اسناد حسابداري.xls", VOUCHER_LIST, "voucher_totals"),
])
def test_why_a_file_is_set_aside(name, data, why):
    from app.services.ai_accountant.file_intake import _set_aside_why

    assert _set_aside_why(name, data) == why
