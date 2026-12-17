"""Archives dropped into the chat (.zip, .rar): the files inside, each read as if it was sent alone.

A user sent their old program's eight exports as one .rar, and the chat turned it away (2026-12-12;
scenario DE4). The archive is opened in memory when the chat turn starts: at most ``MAX_MEMBERS``
files and ``MAX_TOTAL_BYTES`` in all, only a file's own name kept (no folders; nothing is written by a
path from the archive), and each file checked as an upload is (``store_attachment``: what it claims to
be, 20 MB at most). A file the chat can't use is said with why, never dropped unsaid.

A SQL Server database backup (the old program's whole database, Sepidar's among them) can't be read
here: the chat says what to export from the program instead (scenario DE5).
"""
from __future__ import annotations

import io
import unicodedata
import uuid
import zipfile
from pathlib import Path, PureWindowsPath

ARCHIVE_TYPES = {"application/zip", "application/vnd.rar"}
MAX_MEMBERS = 40
MAX_TOTAL_BYTES = 60 * 1024 * 1024
_JUNK = ("__MACOSX/", ".DS_Store", "Thumbs.db", "desktop.ini")

# The words a backup is answered with; app.core.messages says them in fa/es/ar (the upload's 400 too).
SQL_BACKUP_SEPIDAR = (
    "This is a Sepidar database backup (SQL Server), which the assistant can't read. From Sepidar, export "
    "these to Excel and send them here: the chart of accounts (group, kol, moein and tafsili, with their "
    "balances) and the vouchers with their lines (account, debit and credit on each line, for example the "
    "journal or the detailed voucher report)."
)
SQL_BACKUP = (
    "This is a SQL Server database backup, which the assistant can't read. From the program it came from, "
    "export these to Excel and send them here: the chart of accounts with its balances, and the vouchers "
    "with their lines (account, debit and credit on each line)."
)


class ArchiveError(Exception):
    """An archive that can't be opened here; ``why`` keys what the chat says."""

    def __init__(self, why: str):
        super().__init__(why)
        self.why = why


def sql_backup_program(data: bytes) -> str | None:
    """"Sepidar" (or "" for another program) when ``data`` is a SQL Server backup (Microsoft Tape Format,
    the .bak a program's backup makes, whatever its name), else None."""
    if data[:4] != b"TAPE":
        return None
    head = data[:262144]
    if "Microsoft SQL Server".encode("utf-16-le") not in head and b"Microsoft SQL Server" not in head:
        return None
    return "Sepidar" if "Sepidar".encode("utf-16-le") in head or b"Sepidar" in head else ""


def sql_backup_said(program: str | None) -> str:
    return SQL_BACKUP_SEPIDAR if program == "Sepidar" else SQL_BACKUP


def refuse_sql_backup(program: str | None):
    """The upload's answer to a backup: what to export instead (the words of SQL_BACKUP_SEPIDAR and SQL_BACKUP,
    written out so the translations' check finds them; tests/test_chat_archives.py holds the two the same)."""
    from fastapi import HTTPException
    raise HTTPException(status_code=400, detail=(
        "This is a Sepidar database backup (SQL Server), which the assistant can't read. From Sepidar, export "
        "these to Excel and send them here: the chart of accounts (group, kol, moein and tafsili, with their "
        "balances) and the vouchers with their lines (account, debit and credit on each line, for example the "
        "journal or the detailed voucher report)."
        if program == "Sepidar" else
        "This is a SQL Server database backup, which the assistant can't read. From the program it came from, "
        "export these to Excel and send them here: the chart of accounts with its balances, and the vouchers "
        "with their lines (account, debit and credit on each line)."))


def _own_name(raw: str) -> str:
    """A member's own name: no folders (either separator), composed as typed."""
    return unicodedata.normalize("NFC", PureWindowsPath(raw.replace("/", "\\")).name).strip()


def _zip_name(info: zipfile.ZipInfo) -> str:
    """A Windows zip without the UTF-8 flag keeps Persian names in the system's code page."""
    if info.flag_bits & 0x800:
        return info.filename
    raw = info.filename.encode("cp437", errors="replace")
    for enc in ("utf-8", "cp1256"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return info.filename


def _junk(name: str) -> bool:
    return any(j in name for j in _JUNK) or Path(name).name.startswith("._")


def unpack(data: bytes, content_type: str) -> list[tuple[str, bytes]]:
    """The regular files inside, as (own name, bytes). Raises ArchiveError: ``unreadable``, ``password``,
    ``too_big`` (more than MAX_MEMBERS files or MAX_TOTAL_BYTES), or ``rar_unavailable`` (no libarchive)."""
    from app.api.transactions import MAX_ATTACHMENT_SIZE_BYTES

    files: list[tuple[str, bytes]] = []
    total = 0

    def keep(raw_name: str, body: bytes) -> None:
        nonlocal total
        total += len(body)
        if len(files) >= MAX_MEMBERS or total > MAX_TOTAL_BYTES:
            raise ArchiveError("too_big")
        files.append((_own_name(raw_name), body))

    if content_type == "application/zip":
        try:
            zf = zipfile.ZipFile(io.BytesIO(data))
        except (zipfile.BadZipFile, ValueError) as exc:
            raise ArchiveError("unreadable") from exc
        for info in zf.infolist():
            name = _zip_name(info)
            if info.is_dir() or _junk(name):
                continue
            if info.flag_bits & 0x1:
                raise ArchiveError("password")
            try:
                with zf.open(info) as fh:       # a zip's own sizes can lie: read no more than an upload may be
                    body = fh.read(MAX_ATTACHMENT_SIZE_BYTES + 1)
            except (zipfile.BadZipFile, NotImplementedError, OSError, EOFError) as exc:
                raise ArchiveError("unreadable") from exc
            keep(name, body)
        return files

    try:
        import libarchive
    except (ImportError, OSError) as exc:      # the package without the system library
        raise ArchiveError("rar_unavailable") from exc
    try:
        with libarchive.memory_reader(data) as archive:
            for entry in archive:
                name = entry.pathname or ""
                if not entry.isfile or _junk(name):
                    continue
                body = bytearray()
                for block in entry.get_blocks():
                    body += block
                    if len(body) > MAX_ATTACHMENT_SIZE_BYTES:
                        break                    # store_attachment refuses it as too large, said as such
                keep(name, bytes(body))
    except libarchive.ArchiveError as exc:
        raise ArchiveError("password" if "passphrase" in str(exc).lower() or "encrypt" in str(exc).lower()
                           else "unreadable") from exc
    return files


def expand_archives(db, attachment_ids: list) -> tuple[list[str], list[dict]]:
    """The turn's attachments with each archive replaced by the files inside it, stored as uploads of
    their own; and what couldn't be used, each ``{"archive", "file_name", "why"}``."""
    from fastapi import HTTPException

    from app.api.transactions import attachment_type, store_attachment
    from app.models.transaction import TransactionAttachment

    ids: list[str] = []
    skipped: list[dict] = []
    for att_id in attachment_ids or []:
        try:
            att = db.get(TransactionAttachment, uuid.UUID(str(att_id)))
        except (ValueError, TypeError):
            att = None
        if att is None or (att.content_type or "").lower() not in ARCHIVE_TYPES:
            ids.append(att_id)
            continue
        archive = att.file_name or "archive"
        try:
            members = unpack(Path(att.file_path).read_bytes(), att.content_type.lower())
        except OSError:
            skipped.append({"archive": archive, "file_name": None, "why": "unreadable"})
            continue
        except ArchiveError as exc:
            skipped.append({"archive": archive, "file_name": None, "why": exc.why})
            continue
        if not members:
            skipped.append({"archive": archive, "file_name": None, "why": "empty"})
        for name, body in members:
            program = sql_backup_program(body)
            if program is not None:
                skipped.append({"archive": archive, "file_name": name, "why": "sql_backup", "program": program})
                continue
            if Path(name).suffix.lower() in (".zip", ".rar", ".7z"):
                skipped.append({"archive": archive, "file_name": name, "why": "nested"})
                continue
            try:
                row = store_attachment(db, body, name, attachment_type(None, name))
            except HTTPException as exc:
                too_big = "too large" in str(exc.detail).lower()
                skipped.append({"archive": archive, "file_name": name, "why": "too_large" if too_big else "unsupported"})
                continue
            ids.append(str(row.id))
    return ids, skipped


_SAID = {
    "unsupported": {
        "en": "{name} in {archive} isn't a kind of file the chat reads (images, PDF, CSV, XLS, XLSX).",
        "fa": "{name} در {archive} از فایل‌هایی نیست که گفتگو می‌خواند (عکس، PDF، CSV، XLS، XLSX).",
        "es": "{name} en {archive} no es un tipo de archivo que el chat lea (imágenes, PDF, CSV, XLS, XLSX).",
        "ar": "{name} في {archive} ليس من الملفات التي تقرؤها المحادثة (الصور وPDF وCSV وXLS وXLSX).",
    },
    "too_large": {
        "en": "{name} in {archive} is larger than 20 MB.",
        "fa": "{name} در {archive} بزرگ‌تر از ۲۰ مگابایت است.",
        "es": "{name} en {archive} supera los 20 MB.",
        "ar": "{name} في {archive} أكبر من 20 ميغابايت.",
    },
    "nested": {
        "en": "{name} is an archive inside {archive}: send the files in it.",
        "fa": "{name} خودش فایل فشرده‌ای داخل {archive} است؛ فایل‌های داخلش را بفرستید.",
        "es": "{name} es un archivo comprimido dentro de {archive}: envíe los archivos que contiene.",
        "ar": "{name} ملف مضغوط داخل {archive}: أرسل الملفات التي فيه.",
    },
    "password": {
        "en": "{archive} is locked with a password: send it without one.",
        "fa": "{archive} رمز دارد؛ آن را بدون رمز بفرستید.",
        "es": "{archive} tiene contraseña: envíelo sin ella.",
        "ar": "{archive} محمي بكلمة مرور: أرسله دونها.",
    },
    "too_big": {
        "en": "{archive} is too big to open here: at most 40 files and 60 MB in all.",
        "fa": "{archive} برای باز شدن اینجا بزرگ است: حداکثر ۴۰ فایل و روی هم ۶۰ مگابایت.",
        "es": "{archive} es demasiado grande para abrirlo aquí: como mucho 40 archivos y 60 MB en total.",
        "ar": "{archive} أكبر من أن يُفتح هنا: 40 ملفًا و60 ميغابايت كحد أقصى.",
    },
    "unreadable": {
        "en": "{archive} couldn't be opened. Send the files in it as they are.",
        "fa": "{archive} باز نشد. فایل‌های داخلش را جدا بفرستید.",
        "es": "No se pudo abrir {archive}. Envíe los archivos que contiene tal cual.",
        "ar": "تعذّر فتح {archive}. أرسل الملفات التي فيه كما هي.",
    },
    "rar_unavailable": {
        "en": "{archive} is a RAR archive, which this server can't open yet. Send it as a ZIP, or the files in it as they are.",
        "fa": "{archive} فایل RAR است و این سرور هنوز نمی‌تواند بازش کند. آن را ZIP کنید یا فایل‌های داخلش را جدا بفرستید.",
        "es": "{archive} es un RAR, que este servidor aún no puede abrir. Envíelo como ZIP, o los archivos que contiene.",
        "ar": "{archive} ملف RAR لا يستطيع هذا الخادم فتحه بعد. أرسله بصيغة ZIP، أو الملفات التي فيه كما هي.",
    },
    "empty": {
        "en": "{archive} has no files in it.",
        "fa": "{archive} فایلی ندارد.",
        "es": "{archive} no contiene archivos.",
        "ar": "{archive} لا يحتوي على ملفات.",
    },
}


def skipped_said(skipped: list[dict], lang: str) -> str:
    """What the turn couldn't use, one line each, in the user's language."""
    from app.core.messages import localize_detail

    rtl = lang in ("fa", "ar")
    lines: list[str] = []
    for s in skipped:
        if s["why"] == "sql_backup":
            line = localize_detail(sql_backup_said(s.get("program")), lang)
            name = s.get("file_name") or ""
            lines.append(f"⁨{name}⁩: {line}" if rtl and name else (f"{name}: {line}" if name else line))
            continue
        words = _SAID.get(s["why"], _SAID["unreadable"])
        text = words.get(lang) or words["en"]
        params = {"archive": s.get("archive") or "", "name": s.get("file_name") or ""}
        if rtl:
            params = {k: f"⁨{v}⁩" for k, v in params.items()}
        lines.append(text.format(**params))
    return "\n".join(lines)
