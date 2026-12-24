"""Archives and database backups sent to the chat (scenarios DE4, DE5).

The user's old program (Sepidar) exported eight .xls files, sent as one .rar, which the chat turned
away (2026-12-12), and a SQL Server backup of its database, which it can't read. The archives here are
built in the test: a zip with the standard library, a RAR5 by hand (store method, from the format's
spec: no RAR writer is free to ship).
"""
from __future__ import annotations

import io
import zipfile
import zlib

import pytest

from app.core.messages import EXACT
from app.services.ai_accountant import archive_intake as ai
from tests.test_chat_mixed_export import VOUCHER_LIST
from tests.test_chat_sessions_intake import _chart_files, _chat, _upload_attachment

SEPIDAR_BACKUP = (b"TAPE\x00\x00\x03\x00" + b"\x00" * 64 + "Microsoft SQL Server".encode("utf-16-le")
                  + b"\x00" * 32 + "Sepidar01".encode("utf-16-le") + b"\x00" * 512)
OTHER_BACKUP = b"TAPE\x00\x00\x03\x00" + b"\x00" * 64 + "Microsoft SQL Server".encode("utf-16-le") + b"\x00" * 512


def _zip(files: list[tuple[str, bytes]]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, data in files:
            zf.writestr(name, data)
    return buf.getvalue()


def _vint(n: int) -> bytes:
    out = bytearray()
    while True:
        b, n = n & 0x7F, n >> 7
        if n:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def _block(body: bytes) -> bytes:
    size = _vint(len(body))
    return (zlib.crc32(size + body) & 0xFFFFFFFF).to_bytes(4, "little") + size + body


def _rar5(files: list[tuple[str, bytes]]) -> bytes:
    """A RAR5 archive, every file stored: main header, a file header and data each, end of archive."""
    out = b"Rar!\x1a\x07\x01\x00" + _block(_vint(1) + _vint(0) + _vint(0))
    for name, data in files:
        nm = name.encode()
        fields = (_vint(0x0004) + _vint(len(data)) + _vint(0x20)          # CRC32 present; size; attributes
                  + (zlib.crc32(data) & 0xFFFFFFFF).to_bytes(4, "little")
                  + _vint(0) + _vint(0) + _vint(len(nm)) + nm)              # stored; Windows; name
        out += _block(_vint(2) + _vint(0x0002) + _vint(len(data)) + fields) + data
    return out + _block(_vint(5) + _vint(0) + _vint(0))


def _has_libarchive() -> bool:
    try:
        import libarchive  # noqa: F401
    except (ImportError, OSError):
        return False
    return True


def _export() -> list[tuple[str, bytes]]:
    # in a folder, as the user's archive had them
    return [(f"050921/{name}", data) for name, data in _chart_files()] + [("050921/اسناد حسابداري.xls", VOUCHER_LIST)]


@pytest.mark.parametrize("kind", ["zip", "rar"])
def test_de4_an_archive_of_the_exports_is_read_as_its_files(auth_client, kind):
    if kind == "rar" and not _has_libarchive():
        pytest.skip("libarchive isn't installed here (the image and CI have it)")
    name, data, ctype = (("export.zip", _zip(_export()), "application/zip") if kind == "zip"
                         else ("export.rar", _rar5(_export()), "application/vnd.rar"))
    att = _upload_attachment(auth_client, name, data, ctype)
    assert att["content_type"] == ctype
    body = _chat(auth_client, "", attachment_ids=[att["id"]]).json()
    intake = body["intake"]
    assert intake["kind"] == "chart_export" and body["stop_reason"] == "intake"
    assert intake["summary"]["tiers"] == {"group": 2, "kol": 2, "tafsili": 1}
    assert intake["set_aside"] == [{"file_name": "اسناد حسابداري.xls", "why": "voucher_totals"}]

    # the files as if they were sent alone: the same staged chart
    alone = [_upload_attachment(auth_client, n, d, "application/vnd.ms-excel")["id"] for n, d in _chart_files()]
    assert _chat(auth_client, "", attachment_ids=alone).json()["intake"]["token"] == intake["token"]


def test_de4_what_an_archive_holds_that_cant_be_used_is_said(auth_client):
    data = _zip([("notes.docx", b"PK\x03\x04 not really"), ("inner.zip", _zip([("a.csv", b"a,b\n")])),
                 ("Sepidar.bak", SEPIDAR_BACKUP), ("__MACOSX/._x.csv", b"junk")])
    att = _upload_attachment(auth_client, "bits.zip", data, "application/zip")
    body = _chat(auth_client, "", attachment_ids=[att["id"]]).json()
    text = body["text"]
    assert body["stop_reason"] == "intake"                  # nothing for the model: only what was said
    assert "notes.docx" in text and "inner.zip" in text and "bits.zip" in text
    assert "Sepidar" in text and "vouchers with their lines" in text
    assert "_x.csv" not in text                              # a Mac's leftovers aren't files


def test_de4_the_model_is_told_what_couldnt_be_read(auth_client, monkeypatch):
    import app.api.ai_accountant as api_mod
    from app.services.ai_accountant.anthropic_client import AIAccountantError

    seen: dict = {}

    async def fake_turn(db, **kwargs):
        seen.update(kwargs)
        raise AIAccountantError("stop here")

    monkeypatch.setattr(api_mod, "run_chat_turn", fake_turn)
    data = _zip([("inventory.csv", "کالا,تعداد\nلپتاپ,۵\n".encode()), ("notes.docx", b"PK\x03\x04 x")])
    att = _upload_attachment(auth_client, "mixed.zip", data, "application/zip")
    assert _chat(auth_client, "این‌ها چیست؟", attachment_ids=[att["id"]]).status_code == 502
    assert "لپتاپ" in seen["ocr_context"] and "notes.docx" in seen["ocr_context"]
    assert seen["attachment_ids"] and len(seen["attachment_ids"]) == 1      # the csv, stored on its own


def test_de4_an_archive_opens_safely():
    # folders dropped (a path can't climb out), a Windows zip's Persian name in its code page read right
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("QQ.csv", b"a,b\n")
        zf.writestr("../../etc/b.csv", b"a,b\n")
    # a Windows zip without the UTF-8 flag: the name's bytes in the system's code page (cp1256)
    data = buf.getvalue().replace(b"QQ.csv", "كل.csv".encode("cp1256"))
    names = [n for n, _d in ai.unpack(data, "application/zip")]
    assert names == ["كل.csv", "b.csv"]
    with pytest.raises(ai.ArchiveError) as e:
        ai.unpack(_zip([(f"{i}.csv", b"a\n") for i in range(ai.MAX_MEMBERS + 1)]), "application/zip")
    assert e.value.why == "too_big"
    with pytest.raises(ai.ArchiveError) as e:
        ai.unpack(b"PK\x03\x04 broken", "application/zip")
    assert e.value.why == "unreadable"


def test_de5_a_database_backup_is_answered_with_what_to_export(auth_client):
    assert ai.sql_backup_program(SEPIDAR_BACKUP) == "Sepidar"
    assert ai.sql_backup_program(OTHER_BACKUP) == ""
    assert ai.sql_backup_program(b"TAPE but nothing else") is None
    for blob, said in ((SEPIDAR_BACKUP, ai.SQL_BACKUP_SEPIDAR), (OTHER_BACKUP, ai.SQL_BACKUP)):
        r = auth_client.post("/transactions/attachments",
                             files={"file": ("6598116893351550720_768245498206406.~", io.BytesIO(blob),
                                             "application/octet-stream")})
        assert r.status_code == 400 and r.json()["detail"] == said
        assert set(EXACT[said]) == {"fa", "es", "ar"}       # said in the user's language


def test_de5_the_web_chat_says_it_before_uploading():
    from pathlib import Path
    js = Path("app/static/js/15-ai-chat.js").read_text(encoding="utf-8")
    assert "_sqlBackupProgram(file)" in js and "'TAPE'" in js and "aiChatSqlBackupSepidar" in js
    assert "'.zip', '.rar'" in js
    html = Path("app/static/index.html").read_text(encoding="utf-8")
    assert '.zip,.rar,.bak' in html
    for f in ("app/static/js/02-i18n.js", "app/static/js/i18n/fa.js", "app/static/js/i18n/es.js",
              "app/static/js/i18n/ar.js"):
        text = Path(f).read_text(encoding="utf-8")
        assert "aiChatSqlBackupSepidar:" in text and "aiChatSqlBackup:" in text and "RAR" in text
