"""API error messages in the reader's language.

Endpoints raise ``HTTPException(detail="Invoice not found")`` in English, and
the page shows ``detail`` as it comes — so a Persian user read "Invalid
username or password". The exception handler in app/main.py passes every
string ``detail`` through ``localize_detail`` with the request's language:
the ``X-UI-Language`` header the page sends with every call (it knows the
language before sign-in too), else ``Accept-Language``, else English.

``EXACT`` maps a whole English message to its translations; ``PATTERNS``
matches a message built at run time ("Account not found: 6112") and fills
the translation with its parts. A message with no entry stays English, so
untranslated text is never lost. tests/test_api_messages.py keeps every entry
matched to a message the code really raises, in all three languages.
"""
from __future__ import annotations

import re
from collections.abc import Mapping

LANGS = ("fa", "es", "ar")
_RTL = ("fa", "ar")


def _iso(value: str, lang: str) -> str:
    """A value inside a right-to-left sentence keeps its own direction."""
    return f"⁨{value}⁩" if lang in _RTL else value


EXACT: dict[str, dict[str, str]] = {
    # the opening balances entry is deleted only with its word typed (chat review 2026-11-10, scenario BU1)
    ("This is the opening balances entry: deleting it removes the opening balance of every account on it. "
     "To delete it anyway, type the word the page asks for."): {
        "fa": "این سند افتتاحیه است: با حذفش ماندهٔ افتتاحیهٔ همهٔ حساب‌های آن پاک می‌شود. "
              "اگر باز هم می‌خواهید حذفش کنید، کلمه‌ای را که صفحه می‌خواهد بنویسید.",
        "es": "Este es el asiento de apertura: borrarlo quita el saldo de apertura de todas sus cuentas. "
              "Para borrarlo de todos modos, escriba la palabra que pide la página.",
        "ar": "هذا قيد الأرصدة الافتتاحية: حذفه يزيل الرصيد الافتتاحي لكل حساب فيه. "
              "لحذفه رغم ذلك، اكتب الكلمة التي تطلبها الصفحة."},
    # a company switched to its own account codes (docs/PLAN_OWN_CODES.md, scenarios AN3–AN7)
    "These books already use their own codes.": {
        "fa": "این دفاتر از قبل کدهای خودشان را دارند.",
        "es": "Estos libros ya usan sus propios códigos.",
        "ar": "هذه الدفاتر تستخدم رموزها الخاصة بالفعل."},
    "An account in the request isn't in these books.": {
        "fa": "یکی از حساب‌های درخواست در این دفاتر نیست.",
        "es": "Una de las cuentas de la solicitud no está en estos libros.",
        "ar": "أحد حسابات الطلب ليس في هذه الدفاتر."},
    "Choose the account it goes under: its kind comes from there.": {
        "fa": "حسابی را که زیر آن قرار می‌گیرد انتخاب کنید؛ نوع حساب از آن معلوم می‌شود.",
        "es": "Elige la cuenta de la que cuelga: su tipo viene de ahí.",
        "ar": "اختر الحساب الذي يندرج تحته: نوعه يأتي من هناك."},
    # a company's books cleared from the companies console (scenarios AI2, AI5)
    "Type the company's name exactly to reset its books.": {
        "fa": "برای پاک کردن دفاتر، نام شرکت را دقیقاً بنویسید.",
        "es": "Escribe el nombre exacto de la empresa para vaciar sus libros.",
        "ar": "اكتب اسم الشركة بالضبط لإفراغ دفاترها."},
    "Open a company first: its books are reset from Companies.": {
        "fa": "ابتدا یک شرکت را باز کنید؛ دفاتر هر شرکت از صفحهٔ «شرکت‌ها» پاک می‌شود.",
        "es": "Abre primero una empresa: sus libros se vacían desde Empresas.",
        "ar": "افتح شركة أولًا: تُفرغ دفاترها من صفحة «الشركات»."},
    # stock in the books (docs/PLAN_INVENTORY_GL.md)
    "Pick the date stock starts posting from.": {
        "fa": "تاریخ شروع ثبت موجودی کالا در دفاتر را انتخاب کنید.",
        "es": "Elija la fecha desde la que se contabilizan las existencias.",
        "ar": "اختر التاريخ الذي يبدأ منه ترحيل المخزون."},
    "The start date can't be in the future.": {
        "fa": "تاریخ شروع نمی‌تواند در آینده باشد.",
        "es": "La fecha de inicio no puede ser futura.",
        "ar": "لا يمكن أن يكون تاريخ البدء في المستقبل."},
    # ── shared ──
    "Request validation failed": {"fa": "درخواست نامعتبر است", "es": "La solicitud no es válida", "ar": "الطلب غير صالح"},
    "Internal server error": {"fa": "خطای داخلی سرور", "es": "Error interno del servidor", "ar": "خطأ داخلي في الخادم"},
    "Too many requests. Try again later.": {"fa": "تعداد درخواست‌ها بیش از حد مجاز است. بعداً دوباره امتحان کنید.",
                                            "es": "Demasiadas solicitudes. Inténtalo más tarde.",
                                            "ar": "طلبات كثيرة جداً. حاول لاحقاً."},
    # ── sign-in, accounts, two-factor ──
    "Invalid username or password": {"fa": "نام کاربری یا رمز عبور نادرست است", "es": "Usuario o contraseña incorrectos",
                                     "ar": "اسم المستخدم أو كلمة المرور غير صحيحة"},
    "A valid email address is required.": {"fa": "یک نشانی ایمیل معتبر وارد کنید.", "es": "Se necesita una dirección de correo válida.",
                                           "ar": "يلزم عنوان بريد إلكتروني صالح."},
    "Choose a password that is not the default and not your username.": {
        "fa": "رمز عبوری انتخاب کنید که نه رمز پیش‌فرض باشد و نه نام کاربری‌تان.",
        "es": "Elige una contraseña que no sea la predeterminada ni tu nombre de usuario.",
        "ar": "اختر كلمة مرور ليست الافتراضية ولا اسم المستخدم."},
    "Confirm your email address before signing in. Check your inbox for the link.": {
        "fa": "پیش از ورود، نشانی ایمیل خود را تأیید کنید. لینک تأیید را در صندوق ورودی ایمیل خود پیدا کنید.",
        "es": "Confirma tu correo antes de iniciar sesión. Busca el enlace en tu bandeja de entrada.",
        "ar": "أكّد بريدك الإلكتروني قبل تسجيل الدخول. ابحث عن الرابط في صندوق الوارد."},
    "Current password is incorrect.": {"fa": "رمز عبور فعلی نادرست است.", "es": "La contraseña actual no es correcta.",
                                       "ar": "كلمة المرور الحالية غير صحيحة."},
    "Password is incorrect.": {"fa": "رمز عبور نادرست است.", "es": "La contraseña no es correcta.", "ar": "كلمة المرور غير صحيحة."},
    # the support desk (app/api/support.py, scenarios DA1–DA8)
    "Write a message or attach a screenshot.": {"fa": "پیامی بنویسید یا تصویری از صفحه پیوست کنید.",
                                                "es": "Escribe un mensaje o adjunta una captura de pantalla.",
                                                "ar": "اكتب رسالة أو أرفق لقطة شاشة."},
    "That attachment isn't one of yours.": {"fa": "این پیوست مال شما نیست.", "es": "Ese adjunto no es tuyo.",
                                            "ar": "هذا المرفق ليس لك."},
    "after must be an ISO date and time": {"fa": "after باید تاریخ و ساعت ISO باشد",
                                           "es": "after debe ser una fecha y hora ISO",
                                           "ar": "يجب أن تكون after تاريخاً ووقتاً بصيغة ISO"},
    "Attach a picture or a PDF.": {"fa": "یک تصویر یا PDF پیوست کنید.", "es": "Adjunta una imagen o un PDF.",
                                   "ar": "أرفق صورة أو ملف PDF."},
    "Self-signup is disabled on this server.": {"fa": "ثبت‌نام در این سرور غیرفعال است.",
                                                "es": "El registro está desactivado en este servidor.",
                                                "ar": "التسجيل الذاتي معطّل على هذا الخادم."},
    "Sign-in timed out. Enter your password again.": {"fa": "مهلت ورود تمام شد. رمز عبور را دوباره وارد کنید.",
                                                      "es": "El inicio de sesión caducó. Vuelve a introducir tu contraseña.",
                                                      "ar": "انتهت مهلة تسجيل الدخول. أدخل كلمة المرور مرة أخرى."},
    "Start the setup again — scan a new code first.": {"fa": "راه‌اندازی را از نو شروع کنید؛ ابتدا یک کد تازه اسکن کنید.",
                                                       "es": "Vuelve a empezar la configuración: primero escanea un código nuevo.",
                                                       "ar": "ابدأ الإعداد من جديد — امسح رمزاً جديداً أولاً."},
    "That code is not right.": {"fa": "این کد درست نیست.", "es": "Ese código no es correcto.", "ar": "هذا الرمز غير صحيح."},
    # a Moadian export skipped because other exports kept taking the next serial (scenario CV5)
    "Another export kept taking the next serial; try again.": {
        "fa": "خروجی‌های دیگر پیاپی شماره سریال بعدی را گرفتند؛ دوباره امتحان کنید.",
        "es": "Otras exportaciones tomaron una y otra vez el siguiente número de serie; inténtalo de nuevo.",
        "ar": "أخذت عمليات تصدير أخرى الرقم التسلسلي التالي مراراً؛ حاول مرة أخرى."},
    "That code is not right. Check the time on your phone and try again.": {
        "fa": "این کد درست نیست. ساعت گوشی را بررسی کنید و دوباره امتحان کنید.",
        "es": "Ese código no es correcto. Revisa la hora de tu teléfono e inténtalo de nuevo.",
        "ar": "هذا الرمز غير صحيح. تحقّق من الوقت في هاتفك وحاول مرة أخرى."},
    "That code was already used. Wait for the next one.": {"fa": "این کد قبلاً استفاده شده است. منتظر کد بعدی بمانید.",
                                                           "es": "Ese código ya se usó. Espera al siguiente.",
                                                           "ar": "استُخدم هذا الرمز من قبل. انتظر الرمز التالي."},
    "The new password must differ from the current one.": {"fa": "رمز عبور جدید باید با رمز فعلی فرق داشته باشد.",
                                                           "es": "La nueva contraseña debe ser distinta de la actual.",
                                                           "ar": "يجب أن تختلف كلمة المرور الجديدة عن الحالية."},
    "This company account is suspended": {"fa": "حساب این شرکت معلق شده است", "es": "La cuenta de esta empresa está suspendida",
                                          "ar": "حساب هذه الشركة معلّق"},
    "Too many attempts. Try again later.": {"fa": "تعداد تلاش‌ها بیش از حد مجاز است. بعداً دوباره امتحان کنید.",
                                            "es": "Demasiados intentos. Inténtalo más tarde.", "ar": "محاولات كثيرة جداً. حاول لاحقاً."},
    "Too many login attempts. Try again later.": {"fa": "تعداد تلاش‌های ورود بیش از حد مجاز است. بعداً دوباره امتحان کنید.",
                                                  "es": "Demasiados intentos de inicio de sesión. Inténtalo más tarde.",
                                                  "ar": "محاولات دخول كثيرة جداً. حاول لاحقاً."},
    "Too many sign-up attempts. Try again later.": {"fa": "تعداد تلاش‌های ثبت‌نام بیش از حد مجاز است. بعداً دوباره امتحان کنید.",
                                                    "es": "Demasiados intentos de registro. Inténtalo más tarde.",
                                                    "ar": "محاولات تسجيل كثيرة جداً. حاول لاحقاً."},
    "No such phone is signed in to your account.": {"fa": "این گوشی به حساب شما وارد نشده است.",
                                                    "es": "Ningún teléfono así tiene la sesión iniciada en tu cuenta.",
                                                    "ar": "لا يوجد هاتف كهذا مسجّل الدخول إلى حسابك."},
    "Your session on this phone has ended. Sign in again.": {"fa": "نشست شما روی این گوشی تمام شده است. دوباره وارد شوید.",
                                                             "es": "Tu sesión en este teléfono ha terminado. Inicia sesión de nuevo.",
                                                             "ar": "انتهت جلستك على هذا الهاتف. سجّل الدخول مرة أخرى."},
    "You signed in with the default password. Set a new password on the web first, then sign in here.": {
        "fa": "با رمز عبور پیش‌فرض وارد شدید. ابتدا در نسخه وب رمز عبور جدیدی تعیین کنید، سپس اینجا وارد شوید.",
        "es": "Iniciaste sesión con la contraseña predeterminada. Primero pon una nueva en la web y luego entra aquí.",
        "ar": "سجّلت الدخول بكلمة المرور الافتراضية. عيّن كلمة مرور جديدة على الويب أولاً، ثم سجّل الدخول هنا."},
    "Too many wrong codes. Try again later.": {"fa": "تعداد کدهای نادرست بیش از حد مجاز است. بعداً دوباره امتحان کنید.",
                                               "es": "Demasiados códigos incorrectos. Inténtalo más tarde.",
                                               "ar": "رموز خاطئة كثيرة جداً. حاول لاحقاً."},
    "Two-factor sign-in is already on.": {"fa": "ورود دومرحله‌ای از قبل فعال است.",
                                          "es": "La verificación en dos pasos ya está activada.", "ar": "التحقق بخطوتين مفعّل بالفعل."},
    "Two-factor sign-in is already on. Turn it off first to move it to a new phone.": {
        "fa": "ورود دومرحله‌ای از قبل فعال است. برای انتقال آن به گوشی جدید، ابتدا ورود دومرحله‌ای را غیرفعال کنید.",
        "es": "La verificación en dos pasos ya está activada. Desactívala primero para pasarla a un teléfono nuevo.",
        "ar": "التحقق بخطوتين مفعّل بالفعل. أوقفه أولاً لنقله إلى هاتف جديد."},
    "Two-factor sign-in is not on.": {"fa": "ورود دومرحله‌ای فعال نیست.", "es": "La verificación en dos pasos no está activada.",
                                      "ar": "التحقق بخطوتين غير مفعّل."},
    "Unsupported language": {"fa": "این زبان پشتیبانی نمی‌شود", "es": "Idioma no admitido", "ar": "لغة غير مدعومة"},
    "User not found": {"fa": "کاربر پیدا نشد", "es": "Usuario no encontrado", "ar": "المستخدم غير موجود"},
    # ── journals and attachments ──
    "Transaction not found": {"fa": "سند پیدا نشد", "es": "Asiento no encontrado", "ar": "القيد غير موجود"},
    "Attachment file is missing": {"fa": "فایل پیوست موجود نیست", "es": "Falta el archivo adjunto", "ar": "ملف المرفق مفقود"},
    "Attachment is already linked to a transaction": {"fa": "این پیوست قبلاً به سندی متصل شده است",
                                                      "es": "El adjunto ya está vinculado a un asiento", "ar": "المرفق مرتبط بقيد بالفعل"},
    "Attachment is empty.": {"fa": "پیوست خالی است.", "es": "El adjunto está vacío.", "ar": "المرفق فارغ."},
    "Attachment not found": {"fa": "پیوست پیدا نشد", "es": "Adjunto no encontrado", "ar": "المرفق غير موجود"},
    # the phone's uploads in pieces (app/services/mobile_uploads.py)
    "More bytes than the file has.": {"fa": "داده‌های دریافتی از حجم فایل بیشتر است.", "es": "Llegaron más bytes de los que tiene el archivo.",
                                      "ar": "وصلت بايتات أكثر من حجم الملف."},
    "The file arrived damaged. It will be sent again.": {"fa": "فایل سالم نرسید؛ دوباره ارسال می‌شود.",
                                                         "es": "El archivo llegó dañado. Se enviará de nuevo.",
                                                         "ar": "وصل الملف تالفاً. سيُرسل مرة أخرى."},
    "A piece may be at most 1 MB.": {"fa": "هر تکه حداکثر ۱ مگابایت است.", "es": "Cada parte puede tener como máximo 1 MB.",
                                     "ar": "يجب ألا يتجاوز كل جزء 1 ميغابايت."},
    "Attachment too large. Max size is 20 MB.": {"fa": "حجم پیوست بیش از حد مجاز است (حداکثر ۲۰ مگابایت).",
                                                "es": "El adjunto es demasiado grande. El máximo es 20 MB.",
                                                "ar": "المرفق كبير جداً. الحد الأقصى 20 ميغابايت."},
    "Bank not found for fee calculation.": {"fa": "بانک برای محاسبه کارمزد پیدا نشد.",
                                            "es": "No se encontró el banco para calcular la comisión.",
                                            "ar": "لم يُعثر على البنك لحساب الرسوم."},
    "File too large (max 20MB)": {"fa": "حجم فایل بیش از حد مجاز است (حداکثر ۲۰ مگابایت)", "es": "Archivo demasiado grande (máx. 20 MB)",
                                  "ar": "الملف كبير جداً (الحد 20 ميغابايت)"},
    "Only .xlsx/.xls files are supported": {"fa": "فقط فایل‌های ⁦.xlsx/.xls⁩ پشتیبانی می‌شوند",
                                            "es": "Solo se admiten archivos .xlsx/.xls", "ar": "لا تُقبل إلا ملفات ⁦.xlsx/.xls⁩"},
    "Unsupported file type. Use JPG, PNG, WEBP, PDF, CSV, TSV, XLS, XLSX, ZIP, or RAR.": {
        "fa": "نوع فایل پشتیبانی نمی‌شود. از JPG، PNG، WEBP، PDF، CSV، TSV، XLS، XLSX، ZIP یا RAR استفاده کنید.",
        "es": "Tipo de archivo no admitido. Usa JPG, PNG, WEBP, PDF, CSV, TSV, XLS, XLSX, ZIP o RAR.",
        "ar": "نوع الملف غير مدعوم. استخدم JPG أو PNG أو WEBP أو PDF أو CSV أو TSV أو XLS أو XLSX أو ZIP أو RAR."},
    # a SQL Server backup sent to the chat (app.services.ai_accountant.archive_intake, scenario DE5)
    ("This is a Sepidar database backup (SQL Server), which the assistant can't read. From Sepidar, export "
     "these to Excel and send them here: the chart of accounts (group, kol, moein and tafsili, with their "
     "balances) and the vouchers with their lines (account, debit and credit on each line, for example the "
     "journal or the detailed voucher report)."): {
        "fa": "این فایل پشتیبان پایگاه‌دادهٔ سپیدار (SQL Server) است و دستیار نمی‌تواند آن را بخواند. از خود سپیدار "
              "این‌ها را به اکسل خروجی بگیرید و همین‌جا بفرستید: کدینگ حساب‌ها (گروه، کل، معین و تفصیلی، با "
              "مانده‌هایشان) و سندها همراه ردیف‌هایشان (حساب، بدهکار و بستانکار در هر ردیف؛ مثلاً دفتر روزنامه یا "
              "گزارش ریز اسناد).",
        "es": "Es una copia de seguridad de la base de datos de Sepidar (SQL Server), que el asistente no puede leer. "
              "Desde Sepidar, exporte a Excel y envíe aquí: el plan de cuentas (grupo, kol, moein y tafsili, con sus "
              "saldos) y los asientos con sus líneas (cuenta, debe y haber en cada línea; por ejemplo el libro diario "
              "o el informe detallado de asientos).",
        "ar": "هذا ملف نسخة احتياطية لقاعدة بيانات سپیدار (SQL Server)، ولا يستطيع المساعد قراءته. صدّر من سپیدار إلى "
              "Excel وأرسل هنا: دليل الحسابات (المجموعة والكل والمعين والتفصيلي، بأرصدتها) والقيود بسطورها (الحساب "
              "والمدين والدائن في كل سطر؛ مثل دفتر اليومية أو تقرير القيود التفصيلي)."},
    ("This is a SQL Server database backup, which the assistant can't read. From the program it came from, "
     "export these to Excel and send them here: the chart of accounts with its balances, and the vouchers "
     "with their lines (account, debit and credit on each line)."): {
        "fa": "این فایل پشتیبان پایگاه‌دادهٔ SQL Server است و دستیار نمی‌تواند آن را بخواند. از نرم‌افزاری که از آن "
              "آمده این‌ها را به اکسل خروجی بگیرید و همین‌جا بفرستید: کدینگ حساب‌ها با مانده‌هایشان، و سندها همراه "
              "ردیف‌هایشان (حساب، بدهکار و بستانکار در هر ردیف).",
        "es": "Es una copia de seguridad de una base de datos SQL Server, que el asistente no puede leer. Desde el "
              "programa del que procede, exporte a Excel y envíe aquí: el plan de cuentas con sus saldos y los "
              "asientos con sus líneas (cuenta, debe y haber en cada línea).",
        "ar": "هذا ملف نسخة احتياطية لقاعدة بيانات SQL Server، ولا يستطيع المساعد قراءته. صدّر من البرنامج الذي جاء "
              "منه إلى Excel وأرسل هنا: دليل الحسابات بأرصدته، والقيود بسطورها (الحساب والمدين والدائن في كل سطر)."},
    "Upload expired or not found. Please re-upload the file.": {
        "fa": "مهلت فایل بارگذاری‌شده تمام شده یا فایل پیدا نشد؛ آن را دوباره بارگذاری کنید.",
        "es": "La subida caducó o no se encontró. Vuelve a subir el archivo.",
        "ar": "انتهت صلاحية الرفع أو لم يُعثر عليه. ارفع الملف مرة أخرى."},
    "bank_id must reference an existing bank entity.": {"fa": "بانک انتخاب‌شده وجود ندارد.", "es": "El banco elegido no existe.",
                                                        "ar": "البنك المحدد غير موجود."},
    "bank_name or bank_id is required.": {"fa": "یک بانک انتخاب کنید.", "es": "Elige un banco.", "ar": "اختر بنكاً."},
    # ── invoices ──
    "Invoice not found": {"fa": "فاکتور پیدا نشد", "es": "Factura no encontrada", "ar": "الفاتورة غير موجودة"},
    "A cheque paid this invoice. Mark it bounced or returned under Installments & cheques first.": {
        "fa": "این فاکتور با چک پرداخت شده است. ابتدا در «اقساط و چک‌ها» چک را برگشتی یا عودت‌شده علامت بزنید.",
        "es": "Un cheque pagó esta factura. Márcalo primero como rechazado o devuelto en Cuotas y cheques.",
        "ar": "دُفعت هذه الفاتورة بشيك. علّمه أولاً كمرتجع أو معاد في الأقساط والشيكات."},
    "This payment is a cheque. Mark the cheque bounced or returned under Installments & cheques "
    "— that reopens the invoice and moves the cheque out of the books.": {
        "fa": "این پرداخت یک چک است. در «اقساط و چک‌ها» چک را برگشتی یا عودت‌شده علامت بزنید؛ فاکتور دوباره باز و چک از دفاتر خارج می‌شود.",
        "es": "Este pago es un cheque. Márcalo como rechazado o devuelto en Cuotas y cheques: la factura se reabre y el cheque sale de los libros.",
        "ar": "هذه الدفعة شيك. علّمه كمرتجع أو معاد في الأقساط والشيكات — فتُعاد فتح الفاتورة ويخرج الشيك من الدفاتر."},
    "Entry has zero amount.": {"fa": "مبلغ سند صفر است.", "es": "El asiento tiene importe cero.", "ar": "مبلغ القيد صفر."},
    "File is empty.": {"fa": "فایل خالی است.", "es": "El archivo está vacío.", "ar": "الملف فارغ."},
    "File too large. Max size is 10 MB.": {"fa": "حجم فایل بیش از حد مجاز است (حداکثر ۱۰ مگابایت).",
                                           "es": "Archivo demasiado grande. El máximo es 10 MB.",
                                           "ar": "الملف كبير جداً. الحد الأقصى 10 ميغابايت."},
    "Invalid invoice status.": {"fa": "وضعیت فاکتور نامعتبر است.", "es": "Estado de factura no válido.", "ar": "حالة الفاتورة غير صالحة."},
    "Invoice amount is too large for current database schema.": {"fa": "مبلغ فاکتور بیش از حد مجاز است.",
                                                                 "es": "El importe de la factura es demasiado grande.",
                                                                 "ar": "مبلغ الفاتورة كبير جداً."},
    "Invoice kind must be 'sales' or 'purchase'.": {"fa": "نوع فاکتور باید فروش یا خرید باشد.",
                                                    "es": "El tipo de factura debe ser venta o compra.",
                                                    "ar": "يجب أن يكون نوع الفاتورة مبيعات أو مشتريات."},
    "Invoice number is empty.": {"fa": "شماره فاکتور خالی است.", "es": "Falta el número de factura.", "ar": "رقم الفاتورة فارغ."},
    "This invoice has line items, so its amount is their total. Change the line items instead.": {
        "fa": "این فاکتور اقلام دارد، پس مبلغ آن جمع اقلام است. به‌جای آن اقلام را تغییر دهید.",
        "es": "Esta factura tiene líneas, así que su importe es el total de las líneas. Cambie las líneas.",
        "ar": "هذه الفاتورة لها بنود، لذا مبلغها هو مجموع البنود. عدّل البنود بدلاً من ذلك."},
    "Payment amount must be greater than zero.": {"fa": "مبلغ پرداخت باید بیشتر از صفر باشد.",
                                                  "es": "El importe del pago debe ser mayor que cero.",
                                                  "ar": "يجب أن يكون مبلغ الدفع أكبر من صفر."},
    "Payment not found on this invoice": {"fa": "این پرداخت در این فاکتور پیدا نشد", "es": "Pago no encontrado en esta factura",
                                          "ar": "الدفعة غير موجودة في هذه الفاتورة"},
    "Selected bank entity not found.": {"fa": "بانک انتخاب‌شده پیدا نشد.", "es": "No se encontró el banco elegido.",
                                        "ar": "لم يُعثر على البنك المحدد."},
    "Unsupported file type. Use JPG, PNG, WEBP, or PDF.": {
        "fa": "نوع فایل پشتیبانی نمی‌شود. از JPG، PNG، WEBP یا PDF استفاده کنید.",
        "es": "Tipo de archivo no admitido. Usa JPG, PNG, WEBP o PDF.",
        "ar": "نوع الملف غير مدعوم. استخدم JPG أو PNG أو WEBP أو PDF."},
    # ── payroll ──
    "Employee entity not found.": {"fa": "کارمند پیدا نشد.", "es": "No se encontró al empleado.", "ar": "الموظف غير موجود."},
    "No active pay profiles to run.": {"fa": "هیچ کارمندی با مشخصات حقوقی فعال برای محاسبهٔ حقوق نیست.",
                                       "es": "No hay perfiles de pago activos para ejecutar.", "ar": "لا توجد ملفات رواتب نشطة للتشغيل."},
    "No employees with anything to pay in this period.": {"fa": "در این دوره کارمندی با مبلغ قابل پرداخت نیست.",
                                                          "es": "Ningún empleado tiene nada que cobrar en este periodo.",
                                                          "ar": "لا يوجد موظف له مستحقات في هذه الفترة."},
    "No payslip for this employee in this run.": {"fa": "در این لیست حقوق، فیشی برای این کارمند نیست.",
                                                  "es": "No hay recibo de nómina de este empleado en esta nómina.",
                                                  "ar": "لا توجد قسيمة راتب لهذا الموظف في هذه الدورة."},
    "No statutory payroll rule set covers today for this locale; ask the platform admin to add one.": {
        "fa": "برای امروز در این کشور هیچ مجموعه مقررات قانونی حقوق و دستمزد تعریف نشده است؛ از مدیر سامانه بخواهید آن را اضافه کند.",
        "es": "Ninguna normativa de nómina cubre hoy en este país; pide al administrador de la plataforma que añada una.",
        "ar": "لا توجد مجموعة قواعد رواتب نظامية تغطي اليوم في هذا البلد؛ اطلب من مدير المنصة إضافة واحدة."},
    "Nothing to pay for this run.": {"fa": "در این لیست حقوق چیزی برای پرداخت نیست.", "es": "No hay nada que pagar en esta nómina.",
                                     "ar": "لا يوجد ما يُدفع في هذه الدورة."},
    "Nothing to post for this run.": {"fa": "در این لیست حقوق چیزی برای ثبت نیست.", "es": "No hay nada que contabilizar en esta nómina.",
                                      "ar": "لا يوجد ما يُرحّل في هذه الدورة."},
    "Pay profiles are only for employee entities.": {"fa": "مشخصات حقوقی فقط برای کارمندان ثبت می‌شود.",
                                                     "es": "Los perfiles de pago son solo para empleados.", "ar": "ملفات الرواتب للموظفين فقط."},
    "Pay run not found.": {"fa": "لیست حقوق پیدا نشد.", "es": "Nómina no encontrada.", "ar": "دورة الرواتب غير موجودة."},
    "Payroll entry must be balanced and non-zero.": {"fa": "سند حقوق باید تراز و غیرصفر باشد.",
                                                     "es": "El asiento de nómina debe cuadrar y no ser cero.",
                                                     "ar": "يجب أن يكون قيد الرواتب متوازناً وغير صفري."},
    "Rule set not found.": {"fa": "مجموعه قواعد پیدا نشد.", "es": "Normativa no encontrada.", "ar": "مجموعة القواعد غير موجودة."},
    "Run is already voided.": {"fa": "این لیست حقوق قبلاً باطل شده است.", "es": "Esta nómina ya está anulada.", "ar": "هذه الدورة ملغاة بالفعل."},
    "Run is paid; reverse the bank settlement first.": {"fa": "این لیست حقوق پرداخت شده است؛ ابتدا تسویه بانکی را برگردانید.",
                                                        "es": "Esta nómina está pagada; revierte primero el pago bancario.",
                                                        "ar": "هذه الدورة مدفوعة؛ اعكس التسوية البنكية أولاً."},
    "effective_to is before effective_from.": {"fa": "پایان اعتبار پیش از شروع آن است.", "es": "La fecha de fin es anterior a la de inicio.",
                                               "ar": "نهاية السريان قبل بدايته."},
    "locale must be 'ir' or 'uk'.": {"fa": "کشور باید ایران یا بریتانیا باشد.", "es": "El país debe ser Irán o Reino Unido.",
                                     "ar": "يجب أن يكون البلد إيران أو المملكة المتحدة."},
    "pay_type must be 'salaried' or 'hourly'.": {"fa": "نوع پرداخت باید «حقوق‌بگیر» یا «ساعتی» باشد.",
                                                 "es": "El tipo de pago debe ser asalariado o por horas.",
                                                 "ar": "يجب أن يكون نوع الأجر شهرياً أو بالساعة."},
    "period_end is before period_start.": {"fa": "پایان دوره پیش از شروع آن است.", "es": "El fin del periodo es anterior a su inicio.",
                                           "ar": "نهاية الفترة قبل بدايتها."},
    "tax_mode must be 'flat' or 'statutory'.": {"fa": "روش مالیات باید نرخ ثابت یا قانونی باشد.",
                                                "es": "El modo de impuesto debe ser tipo fijo o legal.",
                                                "ar": "يجب أن تكون طريقة الضريبة نسبة ثابتة أو نظامية."},
    # ── time ──
    "A project must belong to a client entity.": {"fa": "پروژه باید به یک مشتری تعلق داشته باشد.",
                                                  "es": "Un proyecto debe pertenecer a un cliente.", "ar": "يجب أن يتبع المشروع عميلاً."},
    "Billable rates apply to an employee or contractor (supplier).": {
        "fa": "نرخ ساعتی فاکتور فقط برای کارمند یا پیمانکار (تأمین‌کننده) تعیین می‌شود.",
        "es": "Las tarifas facturables son para un empleado o un contratista (proveedor).",
        "ar": "أسعار الفوترة تخص موظفاً أو متعاقداً (مورّداً)."},
    "Client not found.": {"fa": "مشتری پیدا نشد.", "es": "Cliente no encontrado.", "ar": "العميل غير موجود."},
    "Invoice not found.": {"fa": "فاکتور پیدا نشد.", "es": "Factura no encontrada.", "ar": "الفاتورة غير موجودة."},
    "Invoiced time is locked — void its invoice first.": {"fa": "زمانِ فاکتورشده قفل است؛ ابتدا فاکتور آن را باطل کنید.",
                                                          "es": "El tiempo facturado está bloqueado: anula primero su factura.",
                                                          "ar": "الوقت المفوتر مقفل — ألغِ فاتورته أولاً."},
    "No employee record linked to your account.": {"fa": "هیچ پرونده کارمندی به حساب شما متصل نیست.",
                                                   "es": "Tu cuenta no está vinculada a ningún empleado.",
                                                   "ar": "لا يوجد سجل موظف مرتبط بحسابك."},
    "Pending entry not found.": {"fa": "ثبت زمان در انتظار پیدا نشد.", "es": "Registro pendiente no encontrado.", "ar": "الإدخال المعلق غير موجود."},
    "Project not found.": {"fa": "پروژه پیدا نشد.", "es": "Proyecto no encontrado.", "ar": "المشروع غير موجود."},
    "Resolve to an employee or contractor (supplier).": {"fa": "یک کارمند یا پیمانکار (تأمین‌کننده) انتخاب کنید.",
                                                         "es": "Elige un empleado o un contratista (proveedor).",
                                                         "ar": "اختر موظفاً أو متعاقداً (مورّداً)."},
    "This time entry is in a pay run and locked. Void the pay run to edit it.": {
        "fa": "این ثبت زمان در یک لیست حقوق است و قفل شده است. برای ویرایش، لیست حقوق را باطل کنید.",
        "es": "Este registro de tiempo está en una nómina y bloqueado. Anula la nómina para editarlo.",
        "ar": "إدخال الوقت هذا ضمن دورة رواتب ومقفل. ألغِ الدورة لتعديله."},
    "This time entry is in a pay run — void the pay run first.": {
        "fa": "این ثبت زمان در یک لیست حقوق است؛ ابتدا لیست حقوق را باطل کنید.",
        "es": "Este registro de tiempo está en una nómina: anula primero la nómina.",
        "ar": "إدخال الوقت هذا ضمن دورة رواتب — ألغِ الدورة أولاً."},
    "This time entry is invoiced and locked. Void its invoice to edit it.": {
        "fa": "این ثبت زمان فاکتورشده و قفل است. برای ویرایش، فاکتور آن را باطل کنید.",
        "es": "Este registro de tiempo está facturado y bloqueado. Anula su factura para editarlo.",
        "ar": "إدخال الوقت هذا مفوتر ومقفل. ألغِ فاتورته لتعديله."},
    "Time entry not found.": {"fa": "ثبت زمان پیدا نشد.", "es": "Registro de tiempo no encontrado.", "ar": "إدخال الوقت غير موجود."},
    "Time is logged for an employee or contractor (supplier).": {
        "fa": "زمان برای کارمند یا پیمانکار (تأمین‌کننده) ثبت می‌شود.",
        "es": "El tiempo se registra para un empleado o un contratista (proveedor).",
        "ar": "يُسجّل الوقت لموظف أو متعاقد (مورّد)."},
    "You can only log your own time.": {"fa": "فقط می‌توانید زمانِ خودتان را ثبت کنید.", "es": "Solo puedes registrar tu propio tiempo.",
                                        "ar": "يمكنك تسجيل وقتك فقط."},
    # ── users, companies, settings ──
    "API key not found": {"fa": "کلید API پیدا نشد", "es": "Clave API no encontrada", "ar": "مفتاح API غير موجود"},
    "Can only link to an employee entity": {"fa": "فقط می‌توان به یک کارمند متصل کرد", "es": "Solo se puede vincular a un empleado",
                                            "ar": "يمكن الربط بموظف فقط"},
    "Company not found": {"fa": "شرکت پیدا نشد", "es": "Empresa no encontrada", "ar": "الشركة غير موجودة"},
    "Default admin user cannot be deleted": {"fa": "کاربر مدیر پیش‌فرض را نمی‌توان حذف کرد",
                                             "es": "No se puede eliminar al administrador predeterminado", "ar": "لا يمكن حذف المسؤول الافتراضي"},
    "Entity not found in this company": {"fa": "این طرف حساب در این شرکت نیست", "es": "Tercero no encontrado en esta empresa",
                                         "ar": "الطرف غير موجود في هذه الشركة"},
    "No company in context.": {"fa": "شرکتی انتخاب نشده است.", "es": "No hay ninguna empresa seleccionada.", "ar": "لا توجد شركة محددة."},
    "No company in this session": {"fa": "در این نشست شرکتی انتخاب نشده است", "es": "No hay ninguna empresa en esta sesión",
                                   "ar": "لا توجد شركة في هذه الجلسة"},
    "The company must keep at least one active owner": {"fa": "شرکت باید دست‌کم یک مالک فعال داشته باشد",
                                                        "es": "La empresa debe conservar al menos un propietario activo",
                                                        "ar": "يجب أن تحتفظ الشركة بمالك نشط واحد على الأقل"},
    "The company must keep at least one owner": {"fa": "شرکت باید دست‌کم یک مالک داشته باشد",
                                                 "es": "La empresa debe conservar al menos un propietario",
                                                 "ar": "يجب أن تحتفظ الشركة بمالك واحد على الأقل"},
    "Turn off your own two-factor sign-in under Settings → Security.": {
        "fa": "ورود دومرحله‌ای خودتان را از تنظیمات ← امنیت غیرفعال کنید.",
        "es": "Desactiva tu propia verificación en dos pasos en Ajustes → Seguridad.",
        "ar": "أوقف التحقق بخطوتين الخاص بك من الإعدادات ← الأمان."},
    "Two-factor sign-in is not on for this user.": {"fa": "ورود دومرحله‌ای برای این کاربر فعال نیست.",
                                                    "es": "La verificación en dos pasos no está activada para este usuario.",
                                                    "ar": "التحقق بخطوتين غير مفعّل لهذا المستخدم."},
    "Username already exists": {"fa": "این نام کاربری قبلاً ثبت شده است", "es": "Ese nombre de usuario ya existe",
                                "ar": "اسم المستخدم موجود بالفعل"},
    "Username is required": {"fa": "نام کاربری را وارد کنید", "es": "Se necesita un nombre de usuario", "ar": "اسم المستخدم مطلوب"},
    "You cannot change your own role": {"fa": "نمی‌توانید نقش خودتان را تغییر دهید", "es": "No puedes cambiar tu propio rol",
                                        "ar": "لا يمكنك تغيير دورك"},
    "You cannot deactivate yourself": {"fa": "نمی‌توانید خودتان را غیرفعال کنید", "es": "No puedes desactivarte a ti mismo",
                                       "ar": "لا يمكنك تعطيل حسابك"},
    "You cannot delete yourself": {"fa": "نمی‌توانید خودتان را حذف کنید", "es": "No puedes eliminarte a ti mismo", "ar": "لا يمكنك حذف حسابك"},
    # the platform super-admin is not a company's to manage (review 2026-11-16)
    "Only a super-admin can change a super-admin account.": {
        "fa": "فقط مدیر کل سامانه می‌تواند حساب مدیر کل را تغییر دهد.",
        "es": "Solo un superadministrador puede cambiar una cuenta de superadministrador.",
        "ar": "لا يغيّر حساب المشرف العام إلا مشرف عام."},
    "closed_period must be an ISO date (YYYY-MM-DD) or empty.": {
        "fa": "تاریخ بستن دوره باید به شکل \u2066YYYY-MM-DD\u2069 یا خالی باشد.",
        "es": "La fecha de cierre debe tener el formato AAAA-MM-DD o estar vacía.",
        "ar": "يجب أن يكون تاريخ إقفال الفترة بصيغة \u2066YYYY-MM-DD\u2069 أو فارغاً."},
    "shares must be >= 0": {"fa": "تعداد سهام نمی‌تواند منفی باشد", "es": "Las acciones no pueden ser negativas",
                            "ar": "لا يمكن أن يكون عدد الأسهم سالباً"},
    # ── quotes ──
    "A converted quote is part of the invoice's history; it can't be deleted.": {
        "fa": "پیش‌فاکتورِ تبدیل‌شده بخشی از سابقه فاکتور است و حذف نمی‌شود.",
        "es": "Un presupuesto convertido forma parte del historial de la factura; no se puede eliminar.",
        "ar": "عرض السعر المحوّل جزء من سجل الفاتورة؛ لا يمكن حذفه."},
    "A declined quote can't be invoiced; set it back to draft first.": {
        "fa": "پیش‌فاکتورِ ردشده را نمی‌توان به فاکتور تبدیل کرد؛ ابتدا آن را به پیش‌نویس برگردانید.",
        "es": "Un presupuesto rechazado no se puede facturar; vuelve a ponerlo en borrador primero.",
        "ar": "لا يمكن فوترة عرض سعر مرفوض؛ أعده إلى مسودة أولاً."},
    "A new quote is 'draft' or 'sent'.": {"fa": "وضعیت پیش‌فاکتور جدید باید «پیش‌نویس» یا «ارسال‌شده» باشد.",
                                          "es": "Un presupuesto nuevo está en borrador o enviado.", "ar": "عرض السعر الجديد إما مسودة أو مُرسل."},
    "A quote needs a positive amount or at least one priced line.": {
        "fa": "پیش‌فاکتور باید مبلغی بیشتر از صفر یا دست‌کم یک ردیف قیمت‌دار داشته باشد.",
        "es": "Un presupuesto necesita un importe positivo o al menos una línea con precio.",
        "ar": "يحتاج عرض السعر إلى مبلغ موجب أو بند مسعّر واحد على الأقل."},
    "Customer entity not found.": {"fa": "مشتری پیدا نشد.", "es": "Cliente no encontrado.", "ar": "العميل غير موجود."},
    "Invoice amount is too large.": {"fa": "مبلغ فاکتور بیش از حد مجاز است.", "es": "El importe de la factura es demasiado grande.",
                                     "ar": "مبلغ الفاتورة كبير جداً."},
    "Quote amount is too large.": {"fa": "مبلغ پیش‌فاکتور بیش از حد مجاز است.", "es": "El importe del presupuesto es demasiado grande.",
                                   "ar": "مبلغ عرض السعر كبير جداً."},
    "Quote not found.": {"fa": "پیش‌فاکتور پیدا نشد.", "es": "Presupuesto no encontrado.", "ar": "عرض السعر غير موجود."},
    "Quote number is empty.": {"fa": "شماره پیش‌فاکتور خالی است.", "es": "Falta el número del presupuesto.", "ar": "رقم عرض السعر فارغ."},
    "The invoice status must be 'issued' or 'draft'.": {"fa": "وضعیت فاکتور باید صادرشده یا پیش‌نویس باشد.",
                                                        "es": "El estado de la factura debe ser emitida o borrador.",
                                                        "ar": "يجب أن تكون حالة الفاتورة صادرة أو مسودة."},
    "This quote was already converted.": {"fa": "این پیش‌فاکتور قبلاً تبدیل شده است.", "es": "Este presupuesto ya se convirtió.",
                                          "ar": "تم تحويل عرض السعر هذا بالفعل."},
    "This quote was converted to an invoice and is locked.": {"fa": "این پیش‌فاکتور به فاکتور تبدیل شده و قفل است.",
                                                              "es": "Este presupuesto se convirtió en factura y está bloqueado.",
                                                              "ar": "تحوّل عرض السعر هذا إلى فاتورة وأصبح مقفلاً."},
    "due_date is before the invoice's issue date.": {"fa": "سررسید پیش از تاریخ صدور فاکتور است.",
                                                     "es": "El vencimiento es anterior a la fecha de emisión de la factura.",
                                                     "ar": "تاريخ الاستحقاق قبل تاريخ إصدار الفاتورة."},
    "valid_until is before the issue date.": {"fa": "تاریخ اعتبار پیش از تاریخ صدور است.",
                                              "es": "La validez termina antes de la fecha de emisión.",
                                              "ar": "تاريخ انتهاء الصلاحية قبل تاريخ الإصدار."},
    # ── phase 3: accounts, AI accountant, statements, cheques, entities, equity, expenses, assets, FX,
    #    integrations, inventory, migration, notifications, petty cash, purchase orders, recurring ──
    'Account not found': {"fa": 'حساب پیدا نشد', "es": 'Cuenta no encontrada', "ar": 'الحساب غير موجود'},
    'Adjustment entry must be balanced and non-zero.': {"fa": 'سند اصلاحی باید تراز و غیرصفر باشد.', "es": 'El asiento de ajuste debe cuadrar y no ser cero.', "ar": 'يجب أن يكون قيد التسوية متوازناً وغير صفري.'},
    'Adjustment not found': {"fa": 'سند اصلاحی پیدا نشد', "es": 'Ajuste no encontrado', "ar": 'التسوية غير موجودة'},
    'Only prepayment/depreciation schedules can be released.': {"fa": 'ثبت سهم دوره فقط برای جدول پیش\u200cپرداخت یا استهلاک است.', "es": 'Solo se pueden liberar los calendarios de prepago o amortización.', "ar": 'لا يمكن الإفراج إلا عن جداول المدفوعات المقدمة أو الإهلاك.'},
    'Residual must be less than cost.': {"fa": 'ارزش اسقاط باید از بهای تمام\u200cشده کمتر باشد.', "es": 'El valor residual debe ser menor que el coste.', "ar": 'يجب أن تكون القيمة المتبقية أقل من التكلفة.'},
    'Schedule already fully released.': {"fa": 'سهم همهٔ دوره‌های این جدول قبلاً ثبت شده است.', "es": 'El calendario ya se liberó por completo.', "ar": 'تم الإفراج عن الجدول بالكامل.'},
    "A detail (تفصیلی) account can't have children.": {"fa": 'حساب تفصیلی نمی\u200cتواند زیرحساب داشته باشد.', "es": 'Una cuenta de detalle no puede tener subcuentas.', "ar": 'لا يمكن أن يكون لحساب تفصيلي حسابات فرعية.'},
    'A top-level group needs a code.': {"fa": 'برای گروه سطح اول یک کد وارد کنید.', "es": 'Un grupo de primer nivel necesita un código.', "ar": 'تحتاج المجموعة العليا إلى رمز.'},
    'An account code is digits only, at most 16.': {"fa": 'کد حساب باید فقط رقم باشد و حداکثر ۱۶ رقم داشته باشد.', "es": 'Un código de cuenta solo tiene dígitos, como máximo 16.', "ar": 'رمز الحساب أرقام فقط، 16 رقماً على الأكثر.'},
    'An account needs a name.': {"fa": 'نام حساب را وارد کنید.', "es": 'Una cuenta necesita un nombre.', "ar": 'يحتاج الحساب إلى اسم.'},
    'It has entries in the books — deactivate it instead.': {"fa": 'این حساب در دفاتر سند دارد؛ به\u200cجای حذف، آن را غیرفعال کنید.', "es": 'Tiene asientos en los libros: desactívala en su lugar.', "ar": 'له قيود في الدفاتر — عطّله بدلاً من ذلك.'},
    'It has sub-accounts — delete or move them first.': {"fa": 'این حساب زیرحساب دارد؛ ابتدا آن\u200cها را حذف یا جابه\u200cجا کنید.', "es": 'Tiene subcuentas: elimínalas o muévelas primero.', "ar": 'له حسابات فرعية — احذفها أو انقلها أولاً.'},
    'Reactivate the parent account first.': {"fa": 'ابتدا حساب والد را فعال کنید.', "es": 'Reactiva primero la cuenta superior.', "ar": 'أعد تفعيل الحساب الأصل أولاً.'},
    "The opening date can't be in the future.": {"fa": 'تاریخ افتتاحیه نمی\u200cتواند در آینده باشد.', "es": 'La fecha de apertura no puede ser futura.', "ar": 'لا يمكن أن يكون تاريخ الافتتاح في المستقبل.'},
    'The parent account is inactive.': {"fa": 'حساب والد غیرفعال است.', "es": 'La cuenta superior está inactiva.', "ar": 'الحساب الأصل غير نشط.'},
    'Entity not found.': {"fa": 'طرف حساب پیدا نشد.', "es": 'Tercero no encontrado.', "ar": 'الطرف غير موجود.'},
    'Give an account or a party, and wording that is more than numbers and common words.': {"fa": 'یک حساب یا طرف حساب مشخص کنید و عبارتی بنویسید که فقط عدد و کلمات رایج نباشد.', "es": 'Indica una cuenta o un tercero, con un texto que no sea solo números y palabras comunes.', "ar": 'حدّد حساباً أو طرفاً، بعبارة ليست أرقاماً وكلمات شائعة فقط.'},
    'Not found': {"fa": 'پیدا نشد', "es": 'No encontrado', "ar": 'غير موجود'},
    'Nothing to change': {"fa": 'چیزی برای تغییر نیست', "es": 'No hay nada que cambiar', "ar": 'لا يوجد ما يُغيَّر'},
    'Proposal not found': {"fa": 'پیشنهاد پیدا نشد', "es": 'Propuesta no encontrada', "ar": 'الاقتراح غير موجود'},
    'Review sample not found.': {"fa": 'نمونه بازبینی پیدا نشد.', "es": 'Muestra de revisión no encontrada.', "ar": 'عينة المراجعة غير موجودة.'},
    'Session belongs to a different user': {"fa": 'این گفتگو متعلق به کاربر دیگری است', "es": 'Esta conversación pertenece a otro usuario', "ar": 'هذه المحادثة تخص مستخدماً آخر'},
    'Still working on this message. It will be answered shortly.': {"fa": 'هنوز در حال بررسی این پیام هستم؛ به\u200cزودی پاسخ می\u200cدهم.', "es": 'Todavía estoy con este mensaje. Lo responderé en breve.', "ar": 'ما زلت أعمل على هذه الرسالة. سيُرد عليها قريباً.'},
    'Message not found': {"fa": 'پیام پیدا نشد', "es": 'Mensaje no encontrado', "ar": 'الرسالة غير موجودة'},
    'since must be an ISO date and time': {"fa": 'since باید تاریخ و ساعت به قالب ISO باشد', "es": 'since debe ser una fecha y hora ISO', "ar": 'يجب أن تكون since تاريخاً ووقتاً بصيغة ISO'},
    "This card can't be changed here. Tell the accountant what to change.": {"fa": 'این کارت را اینجا نمی\u200cتوان تغییر داد. به دستیار بگویید چه چیزی را تغییر دهد.', "es": 'Esta tarjeta no se puede cambiar aquí. Dile al contador qué cambiar.', "ar": 'لا يمكن تعديل هذه البطاقة هنا. أخبر المحاسب بما يجب تغييره.'},
    "That date couldn't be read. Write it like 1405/07/18 or 2026-10-10.": {"fa": 'این تاریخ خوانده نشد. آن را به شکل ۱۴۰۵/۰۷/۱۸ یا 2026-10-10 بنویسید.', "es": 'No se pudo leer esa fecha. Escríbela como 2026-10-10.', "ar": 'تعذّرت قراءة هذا التاريخ. اكتبه مثل 2026-10-10.'},
    "The description can't be empty.": {"fa": 'شرح نمی\u200cتواند خالی باشد.', "es": 'La descripción no puede estar vacía.', "ar": 'لا يمكن أن يكون الوصف فارغاً.'},
    'This voucher has several lines. Tell the accountant the new amounts.': {"fa": 'این سند چند ردیف دارد. مبلغ\u200cهای جدید را به دستیار بگویید.', "es": 'Este asiento tiene varias líneas. Dile al contador los nuevos importes.', "ar": 'لهذا القيد عدة أسطر. أخبر المحاسب بالمبالغ الجديدة.'},
    'Nothing was changed.': {"fa": 'چیزی تغییر نکرد.', "es": 'No se cambió nada.', "ar": 'لم يتغير شيء.'},
    'This proposal was already confirmed or cancelled.': {"fa": 'این پیشنهاد قبلاً تأیید یا لغو شده است.', "es": 'Esta propuesta ya se confirmó o se canceló.', "ar": 'تم تأكيد هذا الاقتراح أو إلغاؤه بالفعل.'},
    'This proposal is not waiting for approval.': {"fa": 'این پیشنهاد منتظر تأیید نیست.', "es": 'Esta propuesta no está esperando aprobación.', "ar": 'هذا الاقتراح لا ينتظر الموافقة.'},
    'You asked for this one — someone else has to approve it.': {"fa": 'این درخواست را خودتان ثبت کرده‌اید؛ تأیید آن با شخص دیگری است.', "es": 'Lo pediste tú: otra persona tiene que aprobarlo.', "ar": 'أنت من طلبه؛ يجب أن يوافق عليه شخص آخر.'},
    'You asked for this one — someone else decides on it.': {"fa": 'این درخواست را خودتان ثبت کرده‌اید؛ تصمیم درباره آن با شخص دیگری است.', "es": 'Lo pediste tú: otra persona decide.', "ar": 'أنت من طلبه؛ القرار لشخص آخر.'},
    'The approval request expired; ask the assistant to draft it again.': {"fa": 'مهلت درخواست تأیید تمام شده است؛ از دستیار بخواهید دوباره آن را آماده کند.', "es": 'La solicitud de aprobación caducó; pide al asistente que lo redacte de nuevo.', "ar": 'انتهت صلاحية طلب الموافقة؛ اطلب من المساعد صياغته من جديد.'},
    'Only the user who initiated the write can reverse it.': {"fa": 'فقط کاربری که این ثبت را انجام داده می\u200cتواند آن را برگرداند.', "es": 'Solo quien hizo el registro puede revertirlo.', "ar": 'فقط المستخدم الذي أجرى القيد يمكنه عكسه.'},
    'This proposal belongs to a different user.': {"fa": 'این پیشنهاد متعلق به کاربر دیگری است.', "es": 'Esta propuesta pertenece a otro usuario.', "ar": 'هذا الاقتراح يخص مستخدماً آخر.'},
    'This proposal belongs to a different user. Only the user who created the proposal can execute it.': {"fa": 'این پیشنهاد متعلق به کاربر دیگری است. فقط کسی که آن را ساخته می\u200cتواند ثبتش کند.', "es": 'Esta propuesta pertenece a otro usuario. Solo quien la creó puede ejecutarla.', "ar": 'هذا الاقتراح يخص مستخدماً آخر. فقط من أنشأه يمكنه تنفيذه.'},
    'This proposal was cancelled — cannot execute.': {"fa": 'این پیشنهاد لغو شده و ثبت نمی\u200cشود.', "es": 'Esta propuesta se canceló: no se puede ejecutar.', "ar": 'أُلغي هذا الاقتراح ولا يمكن تنفيذه.'},
    'This proposal was cancelled — cannot execute. It was rejected by an approver.': {"fa": 'این پیشنهاد لغو شده و ثبت نمی\u200cشود؛ تأییدکننده آن را رد کرد.', "es": 'Esta propuesta se canceló: no se puede ejecutar. La rechazó un aprobador.', "ar": 'أُلغي هذا الاقتراح ولا يمكن تنفيذه؛ رفضه أحد المعتمدين.'},
    'A later card in this conversation already recorded this entry; confirming this one too would record it twice.': {"fa": 'کارتِ بعدیِ همین گفتگو این را قبلاً ثبت کرده است؛ تأیید این کارت آن را دو بار ثبت می\u200cکند.', "es": 'Una tarjeta posterior de esta conversación ya registró este asiento; confirmar también esta lo registraría dos veces.', "ar": 'سجّلت بطاقة لاحقة في هذه المحادثة هذا القيد بالفعل؛ تأكيد هذه أيضًا سيسجله مرتين.'},
    'This proposal was already confirmed — undo or reverse it instead.': {"fa": 'این پیشنهاد قبلاً ثبت شده است؛ به\u200cجای آن، ثبت را واگرد کنید یا سند آن را برگردانید.', "es": 'Esta propuesta ya se confirmó: deshazla o revírtela.', "ar": 'تم تأكيد هذا الاقتراح بالفعل؛ تراجع عنه أو اعكسه بدلاً من ذلك.'},
    'Session not found': {"fa": 'گفتگو پیدا نشد', "es": 'Conversación no encontrada', "ar": 'المحادثة غير موجودة'},
    'This proposal belongs to a different user': {"fa": 'این پیشنهاد متعلق به کاربر دیگری است', "es": 'Esta propuesta pertenece a otro usuario', "ar": 'هذا الاقتراح يخص مستخدماً آخر'},
    'Type a message or attach a file.': {"fa": 'یک پیام بنویسید یا فایلی پیوست کنید.', "es": 'Escribe un mensaje o adjunta un archivo.', "ar": 'اكتب رسالة أو أرفق ملفاً.'},
    'Entity no longer exists.': {"fa": 'این طرف حساب دیگر وجود ندارد.', "es": 'Este tercero ya no existe.', "ar": 'لم يعد هذا الطرف موجوداً.'},
    'This bank statement row has already been posted to the books.': {"fa": 'این ردیف صورت‌حساب بانکی قبلاً در دفاتر ثبت شده است.', "es": 'Esta fila del extracto ya se registró en los libros.', "ar": 'رُحّل هذا السطر من كشف الحساب إلى الدفاتر بالفعل.'},
    'This bank statement row was imported earlier and must not be posted again.': {"fa": 'این ردیف صورت\u200cحساب بانکی پیش\u200cتر وارد شده و نباید دوباره ثبت شود.', "es": 'Esta fila del extracto se importó antes y no debe registrarse de nuevo.', "ar": 'استُورد هذا السطر من كشف الحساب سابقاً ولا يجب ترحيله مرة أخرى.'},
    'Only the owner can lock the books.': {"fa": 'فقط مالک می\u200cتواند دفاتر را قفل کند.', "es": 'Solo el propietario puede bloquear los libros.', "ar": 'يمكن للمالك وحده قفل الدفاتر.'},
    'Set up the mailbox first.': {"fa": 'ابتدا صندوق ایمیل را تنظیم کنید.', "es": 'Configura primero el buzón.', "ar": 'اضبط صندوق البريد أولاً.'},
    'Statement file too large (max 20 MB).': {"fa": 'حجم فایل صورت‌حساب بیش از حد مجاز است (حداکثر ۲۰ مگابایت).', "es": 'El archivo del extracto es demasiado grande (máx. 20 MB).', "ar": 'ملف الكشف كبير جداً (الحد 20 ميغابايت).'},
    'Statement not found': {"fa": 'صورت‌حساب پیدا نشد', "es": 'Extracto no encontrado', "ar": 'الكشف غير موجود'},
    "That isn't one of your bank accounts.": {"fa": 'این یکی از حساب\u200cهای بانکی شما نیست.', "es": 'No es una de tus cuentas bancarias.', "ar": 'ليس هذا أحد حساباتك البنكية.'},
    "Couldn't read this statement automatically. Try exporting it as CSV or Excel, or check that an AI model is configured for OCR.": {"fa": 'این صورت\u200cحساب به\u200cطور خودکار خوانده نشد. آن را به\u200cصورت CSV یا اکسل خروجی بگیرید، یا بررسی کنید که مدل هوش مصنوعی برای خواندن تصویر تنظیم شده باشد.', "es": 'No se pudo leer este extracto automáticamente. Expórtalo como CSV o Excel, o comprueba que haya un modelo de IA configurado para OCR.', "ar": 'تعذّرت قراءة هذا الكشف تلقائياً. صدّره بصيغة CSV أو Excel، أو تحقّق من ضبط نموذج ذكاء اصطناعي لقراءة الصور.'},
    'Invalid column_map: expected a JSON object of role → column index.': {"fa": 'تطبیق ستون\u200cها نامعتبر است.', "es": 'La asignación de columnas no es válida.', "ar": 'مطابقة الأعمدة غير صالحة.'},
    'Budget not found': {"fa": 'بودجه پیدا نشد', "es": 'Presupuesto no encontrado', "ar": 'الميزانية غير موجودة'},
    'Commitment not found': {"fa": 'قسط یا چک پیدا نشد', "es": 'Cuota o cheque no encontrado', "ar": 'القسط أو الشيك غير موجود'},
    'Only a cheque can bounce': {"fa": 'فقط چک برگشت می\u200cخورد', "es": 'Solo un cheque puede ser rechazado', "ar": 'الشيك وحده يمكن أن يرتد'},
    'Only a cheque we issue is printed; a received one is written by its drawer.': {"fa": 'فقط چکی که صادر می\u200cکنیم چاپ می\u200cشود؛ چک دریافتی را صادرکننده\u200cاش می\u200cنویسد.', "es": 'Solo se imprime un cheque que emitimos; uno recibido lo escribe su librador.', "ar": 'لا يُطبع إلا الشيك الذي نصدره؛ أما المستلم فيكتبه ساحبه.'},
    'Only a pending commitment can be deleted': {"fa": 'فقط قسط یا چکِ در انتظار حذف می\u200cشود', "es": 'Solo se puede eliminar una cuota o cheque pendiente', "ar": 'لا يُحذف إلا القسط أو الشيك المعلّق'},
    'Plan not found': {"fa": 'طرح اقساط پیدا نشد', "es": 'Plan no encontrado', "ar": 'الخطة غير موجودة'},
    'This cheque is in the books. Mark it returned instead — that reverses its entry.': {"fa": 'این چک در دفاتر ثبت شده است. به\u200cجای حذف، آن را عودت\u200cشده علامت بزنید تا سندش برگردد.', "es": 'Este cheque está en los libros. Márcalo como devuelto: eso revierte su asiento.', "ar": 'هذا الشيك في الدفاتر. علّمه كمعاد بدلاً من ذلك — فيُعكس قيده.'},
    # the cheque steps (app/services/cheques.py)
    'A received cheque pays a sales invoice, an issued one pays a bill.': {"fa": 'چک دریافتی بابت فاکتور فروش است و چک صادرشده بابت فاکتور خرید.', "es": 'Un cheque recibido paga una factura de venta; uno emitido paga una factura de compra.', "ar": 'الشيك المستلم يسدد فاتورة مبيعات، والشيك الصادر يسدد فاتورة مشتريات.'},
    'An issued cheque pays a bill, a received one a sales invoice.': {"fa": 'چک صادرشده بابت فاکتور خرید است و چک دریافتی بابت فاکتور فروش.', "es": 'Un cheque emitido paga una factura de compra; uno recibido, una factura de venta.', "ar": 'الشيك الصادر يسدد فاتورة مشتريات، والمستلم يسدد فاتورة مبيعات.'},
    'This cheque has no account to post against.': {"fa": 'این چک حسابی برای ثبت سند ندارد.', "es": 'Este cheque no tiene una cuenta contra la que contabilizar.', "ar": 'لا يوجد لهذا الشيك حساب يُرحَّل إليه.'},
    'A Sayad id is the 16 digits printed on the cheque.': {"fa": 'شناسه صیادی همان ۱۶ رقم چاپ‌شده روی چک است.', "es": 'El identificador Sayad son los 16 dígitos impresos en el cheque.', "ar": 'معرّف صياد هو الأرقام الستة عشر المطبوعة على الشيك.'},
    'Enter the cheque\'s 16-digit Sayad id.': {"fa": 'شناسه صیادی ۱۶ رقمی چک را وارد کنید.', "es": 'Introduce el identificador Sayad de 16 dígitos del cheque.', "ar": 'أدخل معرّف صياد المكوّن من 16 رقماً للشيك.'},
    'Cheque amount must be positive': {"fa": 'مبلغ چک باید بیشتر از صفر باشد', "es": 'El importe del cheque debe ser positivo', "ar": 'يجب أن يكون مبلغ الشيك موجباً'},
    'direction must be pay or receive': {"fa": 'چک باید «پرداختی» یا «دریافتی» باشد', "es": 'El cheque debe ser «emitido» o «recibido»', "ar": 'يجب أن يكون الشيك «صادراً» أو «مستلماً»'},
    'Only a cheque has this step.': {"fa": 'این مرحله فقط برای چک است.', "es": 'Solo un cheque tiene este paso.', "ar": 'هذه الخطوة للشيك فقط.'},
    'Only a received cheque is deposited; an issued one clears or bounces.': {"fa": 'فقط چک دریافتی به بانک واگذار می‌شود؛ چک صادرشده پاس می‌شود یا برگشت می‌خورد.', "es": 'Solo se deposita un cheque recibido; uno emitido se cobra o es rechazado.', "ar": 'لا يُودَع إلا الشيك المستلم؛ أما الصادر فيُصرف أو يرتد.'},
    'Only a received cheque still in hand can be passed on.': {"fa": 'فقط چک دریافتی‌ای را که هنوز نزد صندوق است می‌توان خرج کرد.', "es": 'Solo se puede endosar un cheque recibido que siga en cartera.', "ar": 'لا يُظهَّر إلا شيك مستلم ما زال في الحوزة.'},
    'Say who the cheque was passed to.': {"fa": 'مشخص کنید چک به چه کسی خرج شد.', "es": 'Indica a quién se endosó el cheque.', "ar": 'اذكر لمن ظُهِّر الشيك.'},
    'Choose the account of the one it was passed to (e.g. the supplier).': {"fa": 'حساب کسی را که چک به او خرج شد انتخاب کنید (مثلاً تأمین‌کننده).', "es": 'Elige la cuenta de quien lo recibió (p. ej., el proveedor).', "ar": 'اختر حساب من ظُهِّر له الشيك (مثل المورّد).'},
    'This cheque is for an invoice and is not in the books yet; clear it instead.': {"fa": 'این چک بابت یک فاکتور است و هنوز در دفاتر ثبت نشده؛ به‌جای خرج کردن، وصول آن را ثبت کنید.', "es": 'Este cheque es de una factura y aún no está en los libros; márcalo como cobrado.', "ar": 'هذا الشيك لفاتورة ولم يُقيَّد في الدفاتر بعد؛ سجّل تحصيله بدلاً من ذلك.'},
    'Paying a bill with a received cheque needs the cheque in the books (Iranian books).': {"fa": 'پرداخت فاکتور خرید با چک دریافتی فقط وقتی ممکن است که چک در دفاتر ثبت شده باشد (روش دفترداری ایرانی).', "es": 'Pagar una factura de compra con un cheque recibido requiere que el cheque esté en los libros (contabilidad iraní).', "ar": 'سداد فاتورة مشتريات بشيك مستلم يتطلب أن يكون الشيك مقيّداً في الدفاتر (الدفاتر الإيرانية).'},
    # a bank statement row's problem (app/api/brain.py, "Row {n}: …")
    'not in this statement.': {"fa": 'در این صورت‌حساب نیست.', "es": 'no está en este extracto.', "ar": 'ليس في هذا الكشف.'},
    'already posted to the books — not posted again.': {"fa": 'پیش‌تر در دفاتر ثبت شده است؛ دوباره ثبت نشد.', "es": 'ya está contabilizado; no se contabiliza de nuevo.', "ar": 'رُحِّل إلى الدفاتر من قبل؛ لم يُرحَّل مرة أخرى.'},
    'already imported previously — not posted again.': {"fa": 'پیش‌تر وارد شده است؛ دوباره ثبت نشد.', "es": 'ya se importó antes; no se contabiliza de nuevo.', "ar": 'استُورد من قبل؛ لم يُرحَّل مرة أخرى.'},
    "that's this statement's own bank account — choose what the money was for.": {"fa": 'این حساب همان حساب بانکیِ خود این صورت‌حساب است؛ مشخص کنید این مبلغ بابت چه بوده است.', "es": 'esa es la propia cuenta bancaria del extracto; elige a qué corresponde el dinero.', "ar": 'هذا هو الحساب المصرفي للكشف نفسه؛ اختر الغرض من المبلغ.'},
    # a credit note's credit: paying it back, using it (app/api/invoices.py)
    'There is no credit to refund on this invoice.': {"fa": 'این فاکتور بستانکاری قابل استردادی ندارد.', "es": 'Esta factura no tiene saldo a favor que reembolsar.', "ar": 'لا يوجد رصيد دائن لاسترداده على هذه الفاتورة.'},
    'There is no credit to use for this invoice.': {"fa": 'بستانکاری‌ای برای تسویه این فاکتور وجود ندارد.', "es": 'No hay saldo a favor que usar en esta factura.', "ar": 'لا يوجد رصيد دائن لاستخدامه في هذه الفاتورة.'},
    'Nothing is still owed on this invoice.': {"fa": 'مبلغی از این فاکتور باقی نمانده است.', "es": 'No queda nada pendiente en esta factura.', "ar": 'لم يتبقَّ شيء مستحق على هذه الفاتورة.'},
    # the password rules (app/core/auth.py)
    'Password cannot be empty': {"fa": 'رمز عبور نمی‌تواند خالی باشد', "es": 'La contraseña no puede estar vacía', "ar": 'لا يمكن أن تكون كلمة المرور فارغة'},
    'Password cannot be all digits': {"fa": 'رمز عبور نمی‌تواند فقط عدد باشد', "es": 'La contraseña no puede tener solo números', "ar": 'لا يمكن أن تتكون كلمة المرور من أرقام فقط'},
    'Password must contain at least one digit or special character': {"fa": 'رمز عبور باید دست‌کم یک عدد یا نماد داشته باشد', "es": 'La contraseña debe tener al menos un número o un símbolo', "ar": 'يجب أن تحتوي كلمة المرور على رقم أو رمز واحد على الأقل'},
    'Already settled': {"fa": 'قبلاً تسویه شده است', "es": 'Ya está liquidado', "ar": 'تمت التسوية بالفعل'},
    'Installment count must be at least 1': {"fa": 'تعداد اقساط باید دست\u200cکم ۱ باشد', "es": 'El número de cuotas debe ser al menos 1', "ar": 'يجب أن يكون عدد الأقساط 1 على الأقل'},
    'Total amount must be positive': {"fa": 'مبلغ کل باید مثبت باشد', "es": 'El importe total debe ser positivo', "ar": 'يجب أن يكون المبلغ الإجمالي موجباً'},
    'Company has no login': {"fa": 'این شرکت کاربری برای ورود ندارد', "es": 'La empresa no tiene acceso', "ar": 'لا يوجد دخول لهذه الشركة'},
    'No logo': {"fa": 'لوگویی ثبت نشده است', "es": 'No hay logotipo', "ar": 'لا يوجد شعار'},
    'status must be active or suspended': {"fa": 'وضعیت باید فعال یا معلق باشد', "es": 'El estado debe ser activa o suspendida', "ar": 'يجب أن تكون الحالة نشطة أو معلّقة'},
    'Image too large (max 2 MB)': {"fa": 'حجم تصویر بیش از حد مجاز است (حداکثر ۲ مگابایت)', "es": 'Imagen demasiado grande (máx. 2 MB)', "ar": 'الصورة كبيرة جداً (الحد 2 ميغابايت)'},
    'Logo must be PNG, JPG, GIF or WEBP': {"fa": 'لوگو باید PNG، JPG، GIF یا WEBP باشد', "es": 'El logotipo debe ser PNG, JPG, GIF o WEBP', "ar": 'يجب أن يكون الشعار PNG أو JPG أو GIF أو WEBP'},
    'No company context': {"fa": 'شرکتی انتخاب نشده است', "es": 'No hay ninguna empresa seleccionada', "ar": 'لا توجد شركة محددة'},
    'Cannot delete this entity because it is linked to transactions.': {"fa": 'این طرف حساب به سندهایی متصل است و حذف نمی\u200cشود.', "es": 'No se puede eliminar este tercero porque está vinculado a asientos.', "ar": 'لا يمكن حذف هذا الطرف لأنه مرتبط بقيود.'},
    'Entity name is empty': {"fa": 'نام طرف حساب خالی است', "es": 'Falta el nombre del tercero', "ar": 'اسم الطرف فارغ'},
    'Entity not found': {"fa": 'طرف حساب پیدا نشد', "es": 'Tercero no encontrado', "ar": 'الطرف غير موجود'},
    'Invalid entity type': {"fa": 'نوع طرف حساب نامعتبر است', "es": 'Tipo de tercero no válido', "ar": 'نوع الطرف غير صالح'},
    'Shareholder entity not found': {"fa": 'سهامدار پیدا نشد', "es": 'Accionista no encontrado', "ar": 'المساهم غير موجود'},
    'Shareholding not found': {"fa": 'سهام پیدا نشد', "es": 'Participación no encontrada', "ar": 'الحصة غير موجودة'},
    'An employee name (or entity) is required.': {"fa": 'کارمند را انتخاب کنید یا نام او را وارد کنید.', "es": 'Se necesita el nombre del empleado.', "ar": 'اسم الموظف مطلوب.'},
    'Claim already reimbursed.': {"fa": 'این درخواست قبلاً بازپرداخت شده است.', "es": 'La solicitud ya se reembolsó.', "ar": 'تم سداد المطالبة بالفعل.'},
    'Claim not found.': {"fa": 'درخواست پیدا نشد.', "es": 'Solicitud no encontrada.', "ar": 'المطالبة غير موجودة.'},
    'Expense entry must be balanced and non-zero.': {"fa": 'سند هزینه باید تراز و غیرصفر باشد.', "es": 'El asiento de gasto debe cuadrar y no ser cero.', "ar": 'يجب أن يكون قيد المصروف متوازناً وغير صفري.'},
    'Mileage is reimbursed to an employee entity.': {"fa": 'هزینه ایاب و ذهاب فقط به کارمند پرداخت می\u200cشود.', "es": 'El kilometraje se reembolsa a un empleado.', "ar": 'تُسدّد مسافة التنقل لموظف.'},
    'No mileage rate set — configure one in expense settings.': {"fa": 'نرخ ایاب و ذهاب تعیین نشده است؛ در تنظیمات هزینه یکی تعریف کنید.', "es": 'No hay tarifa de kilometraje: configura una en los ajustes de gastos.', "ar": 'لم يُحدد سعر للمسافة — اضبطه في إعدادات المصروفات.'},
    'Only an approved, posted claim can be reimbursed.': {"fa": 'فقط درخواستِ تأییدشده و ثبت\u200cشده بازپرداخت می\u200cشود.', "es": 'Solo se reembolsa una solicitud aprobada y contabilizada.', "ar": 'لا تُسدّد إلا المطالبة المعتمدة والمرحّلة.'},
    'You can only claim your own mileage.': {"fa": 'فقط می\u200cتوانید ایاب و ذهاب خودتان را درخواست کنید.', "es": 'Solo puedes reclamar tu propio kilometraje.', "ar": 'يمكنك المطالبة بمسافتك فقط.'},
    'The mileage unit is mile or km.': {"fa": 'واحد مسافت باید مایل یا کیلومتر باشد.', "es": 'La unidad de distancia es milla o km.', "ar": 'وحدة المسافة هي الميل أو الكيلومتر.'},
    "Your account isn't linked to an employee record — ask the owner to link it before claiming.": {"fa": 'حساب شما به پرونده کارمندی متصل نیست؛ از مالک بخواهید پیش از درخواست، آن را متصل کند.', "es": 'Tu cuenta no está vinculada a un empleado: pide al propietario que la vincule antes de reclamar.', "ar": 'حسابك غير مرتبط بسجل موظف — اطلب من المالك ربطه قبل المطالبة.'},
    "Mileage is claimed at the company rate — you can't set the rate, unit or currency.": {"fa": 'ایاب و ذهاب با نرخ شرکت درخواست می\u200cشود؛ نمی\u200cتوانید نرخ، واحد یا ارز را تعیین کنید.', "es": 'El kilometraje se reclama a la tarifa de la empresa: no puedes fijar la tarifa, la unidad ni la moneda.', "ar": 'تُطلب المسافة بسعر الشركة — لا يمكنك تحديد السعر أو الوحدة أو العملة.'},
    'Snapshot not found': {"fa": 'نسخه پیدا نشد', "es": 'Instantánea no encontrada', "ar": 'اللقطة غير موجودة'},
    'An asset needs a name.': {"fa": 'نام دارایی را وارد کنید.', "es": 'Un activo necesita un nombre.', "ar": 'يحتاج الأصل إلى اسم.'},
    'Asset not found': {"fa": 'دارایی پیدا نشد', "es": 'Activo no encontrado', "ar": 'الأصل غير موجود'},
    "Depreciation has been posted for this asset — its terms can't change. Dispose of it and register it again instead.": {"fa": 'برای این دارایی استهلاک ثبت شده و مشخصات آن قابل تغییر نیست. به\u200cجای آن، دارایی را واگذار کنید و دوباره ثبت کنید.', "es": 'Ya se contabilizó amortización de este activo: sus condiciones no pueden cambiar. Dalo de baja y regístralo de nuevo.', "ar": 'رُحّل إهلاك لهذا الأصل — لا يمكن تغيير شروطه. استبعده وسجّله من جديد.'},
    'This asset has entries in the books — dispose of it instead.': {"fa": 'این دارایی در دفاتر سند دارد؛ به\u200cجای حذف آن را واگذار کنید.', "es": 'Este activo tiene asientos en los libros: dalo de baja en su lugar.', "ar": 'لهذا الأصل قيود في الدفاتر — استبعده بدلاً من ذلك.'},
    'A declining-balance asset needs a yearly rate above 0 and up to 100%.': {"fa": 'برای دارایی با روش نزولی، نرخ سالانه باید بیشتر از صفر و حداکثر ۱۰۰٪ باشد.', "es": 'Un activo de saldo decreciente necesita una tasa anual mayor que 0 y de hasta el 100 %.', "ar": 'يحتاج أصل الرصيد المتناقص إلى نسبة سنوية أكبر من 0 وحتى 100٪.'},
    "A disposal can't be before the asset was acquired.": {"fa": 'تاریخ واگذاری نمی\u200cتواند پیش از تاریخ خرید باشد.', "es": 'La baja no puede ser anterior a la adquisición.', "ar": 'لا يمكن أن يسبق الاستبعاد تاريخ الاقتناء.'},
    "A disposal can't be dated in the future.": {"fa": 'تاریخ واگذاری نمی\u200cتواند در آینده باشد.', "es": 'La baja no puede tener fecha futura.', "ar": 'لا يمكن أن يكون تاريخ الاستبعاد في المستقبل.'},
    'A straight-line asset needs a life of 1–1200 months.': {"fa": 'برای دارایی با روش خط مستقیم، عمر مفید باید بین ۱ تا ۱۲۰۰ ماه باشد.', "es": 'Un activo lineal necesita una vida de 1 a 1200 meses.', "ar": 'يحتاج أصل القسط الثابت إلى عمر من 1 إلى 1200 شهر.'},
    "An asset can't come into use before it was acquired.": {"fa": 'دارایی نمی\u200cتواند پیش از خرید به بهره\u200cبرداری برسد.', "es": 'Un activo no puede entrar en uso antes de adquirirse.', "ar": 'لا يمكن استخدام الأصل قبل اقتنائه.'},
    'Cost must be positive and the residual value below it.': {"fa": 'بهای تمام\u200cشده باید مثبت و ارزش اسقاط کمتر از آن باشد.', "es": 'El coste debe ser positivo y el valor residual menor.', "ar": 'يجب أن تكون التكلفة موجبة والقيمة المتبقية أقل منها.'},
    "Depreciation brought over can't exceed cost less residual value.": {"fa": 'استهلاک انتقالی نمی\u200cتواند از بهای تمام\u200cشده منهای ارزش اسقاط بیشتر باشد.', "es": 'La amortización traspasada no puede superar el coste menos el valor residual.', "ar": 'لا يمكن أن يتجاوز الإهلاك المنقول التكلفة ناقص القيمة المتبقية.'},
    "Proceeds can't be negative.": {"fa": 'مبلغ فروش نمی\u200cتواند منفی باشد.', "es": 'El importe de venta no puede ser negativo.', "ar": 'لا يمكن أن تكون العائدات سالبة.'},
    'Say up to which date the brought-over depreciation runs.': {"fa": 'مشخص کنید استهلاک انتقالی تا چه تاریخی محاسبه شده است.', "es": 'Indica hasta qué fecha llega la amortización traspasada.', "ar": 'حدّد حتى أي تاريخ يمتد الإهلاك المنقول.'},
    'The books are closed through today; nothing can be posted.': {"fa": 'دفاتر تا امروز بسته شده\u200cاند؛ امکان ثبت سند وجود ندارد.', "es": 'Los libros están cerrados hasta hoy; no se puede registrar nada.', "ar": 'الدفاتر مغلقة حتى اليوم؛ لا يمكن ترحيل شيء.'},
    'This asset has already been disposed of.': {"fa": 'این دارایی قبلاً واگذار شده است.', "es": 'Este activo ya se dio de baja.', "ar": 'تم استبعاد هذا الأصل بالفعل.'},
    'A shared rate — only the platform admin can delete it. Add your own rate for this pair instead; it takes precedence in your company.': {"fa": 'این نرخ مشترک است و فقط مدیر سامانه می\u200cتواند حذفش کند. به\u200cجای آن نرخ خودتان را برای این جفت ارز اضافه کنید؛ در شرکت شما اولویت دارد.', "es": 'Es una tasa compartida: solo el administrador de la plataforma puede eliminarla. Añade tu propia tasa para este par; tiene prioridad en tu empresa.', "ar": 'هذا سعر مشترك — يحذفه مدير المنصة فقط. أضف سعرك الخاص لهذا الزوج؛ فهو المقدَّم في شركتك.'},
    'Gain or loss account not found': {"fa": 'حساب سود یا زیان پیدا نشد', "es": 'Cuenta de ganancia o pérdida no encontrada', "ar": 'حساب الربح أو الخسارة غير موجود'},
    'No accounts matched the provided codes': {"fa": 'هیچ حسابی با کدهای داده\u200cشده پیدا نشد', "es": 'Ninguna cuenta coincide con los códigos indicados', "ar": 'لا توجد حسابات تطابق الرموز المحددة'},
    'Only the platform admin sets rates for every company.': {"fa": 'فقط مدیر سامانه برای همه شرکت\u200cها نرخ تعیین می\u200cکند.', "es": 'Solo el administrador de la plataforma fija tasas para todas las empresas.', "ar": 'يحدد مدير المنصة وحده الأسعار لكل الشركات.'},
    'Pick a company first.': {"fa": 'ابتدا یک شرکت انتخاب کنید.', "es": 'Elige primero una empresa.', "ar": 'اختر شركة أولاً.'},
    'Pick two different currencies.': {"fa": 'دو ارز متفاوت انتخاب کنید.', "es": 'Elige dos monedas distintas.', "ar": 'اختر عملتين مختلفتين.'},
    'Rate not found': {"fa": 'نرخ پیدا نشد', "es": 'Tasa no encontrada', "ar": 'السعر غير موجود'},
    'from_currency and to_currency must differ': {"fa": 'ارز مبدأ و مقصد باید متفاوت باشند', "es": 'Las monedas de origen y destino deben ser distintas', "ar": 'يجب أن تختلف عملة المصدر عن عملة الهدف'},
    'gain_account_code and loss_account_code are required when dry_run=false': {"fa": 'برای ثبت، حساب سود و حساب زیان لازم است', "es": 'Para registrar, se necesitan las cuentas de ganancia y de pérdida', "ar": 'للترحيل، يلزم حسابا الربح والخسارة'},
    'A valid API key is required.': {"fa": 'یک کلید API معتبر لازم است.', "es": 'Se necesita una clave API válida.', "ar": 'يلزم مفتاح API صالح.'},
    'Entry is invoiced; void the invoice first.': {"fa": 'برای این ثبت زمان فاکتور صادر شده است؛ ابتدا فاکتور را باطل کنید.', "es": 'El registro está facturado; anula primero la factura.', "ar": 'الإدخال مفوتر؛ ألغِ الفاتورة أولاً.'},
    'Entry is settled in a pay run; void the run first.': {"fa": 'این ثبت زمان در یک لیست حقوق تسویه شده است؛ ابتدا آن لیست حقوق را باطل کنید.', "es": 'El registro está liquidado en una nómina; anula primero la nómina.', "ar": 'الإدخال مسوّى في دورة رواتب؛ ألغِ الدورة أولاً.'},
    'No entry with that source/external_id.': {"fa": 'ثبت زمانی با این منبع و شناسه پیدا نشد.', "es": 'No hay ningún registro con ese origen e identificador.', "ar": 'لا يوجد إدخال بهذا المصدر والمعرّف.'},
    "Send the SMS as 'text' or a list in 'messages'.": {"fa": 'پیامک را به\u200cصورت متن یا فهرستی از پیام\u200cها بفرستید.', "es": 'Envía el SMS como texto o como una lista de mensajes.', "ar": 'أرسل الرسالة نصاً أو قائمة رسائل.'},
    'Item not found': {"fa": 'کالا پیدا نشد', "es": 'Artículo no encontrado', "ar": 'الصنف غير موجود'},
    'No item has this barcode': {"fa": 'کالایی با این بارکد پیدا نشد', "es": 'Ningún artículo tiene este código de barras', "ar": 'لا يوجد صنف بهذا الرمز الشريطي'},
    'format must be json or csv': {"fa": 'قالب باید JSON یا CSV باشد', "es": 'El formato debe ser JSON o CSV', "ar": 'يجب أن تكون الصيغة JSON أو CSV'},
    'Turn on stock in the books (Inventory) to take goods back on a credit note.': {
        "fa": 'برای برگرداندن کالا با برگشت از فروش یا خرید، «موجودی کالا در دفاتر» را در صفحهٔ انبار روشن کنید.',
        "es": 'Active «Existencias en la contabilidad» (Inventario) para devolver mercancía con una nota de crédito.',
        "ar": 'فعّل «المخزون في الدفاتر» (المخزون) لإرجاع البضاعة بإشعار دائن.'},
    "Only a person's own books choose their currency here.": {
        "fa": 'انتخاب ارز در اینجا فقط برای دفاتر شخصی است.',
        "es": 'Solo los libros personales eligen aquí su moneda.',
        "ar": 'الدفاتر الشخصية وحدها تختار عملتها هنا.'},
    'Inventory item not found': {"fa": 'کالا پیدا نشد', "es": 'Artículo de inventario no encontrado', "ar": 'صنف المخزون غير موجود'},
    'movement_type must be IN, OUT, or ADJUSTMENT': {"fa": 'نوع گردش باید ورود، خروج یا تعدیل باشد', "es": 'El tipo de movimiento debe ser entrada, salida o ajuste', "ar": 'يجب أن يكون نوع الحركة إدخالاً أو إخراجاً أو تسوية'},
    "A component can't itself be made from this item.": {"fa": 'یک جزء نمی\u200cتواند خودش از این کالا ساخته شود.', "es": 'Un componente no puede fabricarse a partir de este artículo.', "ar": 'لا يمكن أن يُصنع المكوّن من هذا الصنف نفسه.'},
    "A production run can't be dated in the future.": {"fa": 'تاریخ دستور تولید نمی\u200cتواند در آینده باشد.', "es": 'Una orden de producción no puede tener fecha futura.', "ar": 'لا يمكن أن يكون تاريخ تشغيلة الإنتاج في المستقبل.'},
    "An item can't be a component of itself.": {"fa": 'کالا نمی\u200cتواند جزء خودش باشد.', "es": 'Un artículo no puede ser componente de sí mismo.', "ar": 'لا يمكن أن يكون الصنف مكوّناً لنفسه.'},
    'Component quantities must be above zero.': {"fa": 'مقدار اجزا باید بیشتر از صفر باشد.', "es": 'Las cantidades de los componentes deben ser mayores que cero.', "ar": 'يجب أن تكون كميات المكوّنات أكبر من صفر.'},
    'Each component can appear once.': {"fa": 'هر جزء فقط یک بار می\u200cتواند در فهرست بیاید.', "es": 'Cada componente puede aparecer una sola vez.', "ar": 'يظهر كل مكوّن مرة واحدة.'},
    'Produce a quantity above zero.': {"fa": 'مقدار تولید باید بیشتر از صفر باشد.', "es": 'Produce una cantidad mayor que cero.', "ar": 'أنتج كمية أكبر من صفر.'},
    'This item has no bill of materials.': {"fa": 'این کالا فهرست مواد ندارد.', "es": 'Este artículo no tiene lista de materiales.', "ar": 'لا توجد قائمة مواد لهذا الصنف.'},
    'File too large (20 MB at most).': {"fa": 'حجم فایل بیش از حد مجاز است (حداکثر ۲۰ مگابایت).', "es": 'Archivo demasiado grande (20 MB como máximo).', "ar": 'الملف كبير جداً (20 ميغابايت على الأكثر).'},
    'No files uploaded': {"fa": 'فایلی بارگذاری نشده است', "es": 'No se subió ningún archivo', "ar": 'لم يُرفع أي ملف'},
    'Opening date cannot be in the future': {"fa": 'تاریخ افتتاحیه نمی\u200cتواند در آینده باشد', "es": 'La fecha de apertura no puede ser futura', "ar": 'لا يمكن أن يكون تاريخ الافتتاح في المستقبل'},
    'Pending record not found': {"fa": 'مورد در انتظار پیدا نشد', "es": 'Registro pendiente no encontrado', "ar": 'السجل المعلق غير موجود'},
    'The file is empty.': {"fa": 'فایل خالی است.', "es": 'El archivo está vacío.', "ar": 'الملف فارغ.'},
    'The upload has expired — choose the file again.': {"fa": 'مهلت بارگذاری تمام شده است؛ فایل را دوباره انتخاب کنید.', "es": 'La subida ha caducado: vuelve a elegir el archivo.', "ar": 'انتهت صلاحية الرفع — اختر الملف مرة أخرى.'},
    'Unknown or expired import token — run preview again': {"fa": 'بارگذاری منقضی شده یا ناشناخته است؛ پیش\u200cنمایش را دوباره اجرا کنید', "es": 'Importación desconocida o caducada: vuelve a previsualizar', "ar": 'استيراد غير معروف أو منتهٍ — أعد المعاينة'},
    'Unknown upload.': {"fa": 'بارگذاری ناشناخته است.', "es": 'Subida desconocida.', "ar": 'رفع غير معروف.'},
    'Upload an Excel or CSV export.': {"fa": 'یک خروجی اکسل یا CSV بارگذاری کنید.', "es": 'Sube una exportación de Excel o CSV.', "ar": 'ارفع ملف تصدير Excel أو CSV.'},
    'Upload at most 4 files (گروه / کل / معین / تفصیلی)': {"fa": 'حداکثر ۴ فایل بارگذاری کنید (گروه / کل / معین / تفصیلی)', "es": 'Sube como máximo 4 archivos (grupo / mayor / auxiliar / detalle)', "ar": 'ارفع 4 ملفات على الأكثر (المجموعة / العام / المساعد / التفصيلي)'},
    'The file has no rows.': {"fa": 'فایل هیچ ردیفی ندارد.', "es": 'El archivo no tiene filas.', "ar": 'لا توجد صفوف في الملف.'},
    'Export the invoice first; it has no tax number yet.': {"fa": 'ابتدا فاکتور را خروجی بگیرید؛ هنوز شماره مالیاتی ندارد.', "es": 'Exporta primero la factura; aún no tiene número fiscal.', "ar": 'صدّر الفاتورة أولاً؛ ليس لها رقم ضريبي بعد.'},
    'status must be confirmed, rejected or pending.': {"fa": 'وضعیت باید تأییدشده، ردشده یا در انتظار باشد.', "es": 'El estado debe ser confirmada, rechazada o pendiente.', "ar": 'يجب أن تكون الحالة مؤكدة أو مرفوضة أو معلّقة.'},
    'Not your reminder': {"fa": 'این یادآوری متعلق به شما نیست', "es": 'Este recordatorio no es tuyo', "ar": 'هذا التذكير ليس لك'},
    'Notification not found': {"fa": 'اعلان پیدا نشد', "es": 'Notificación no encontrada', "ar": 'الإشعار غير موجود'},
    'Reminder not found': {"fa": 'یادآوری پیدا نشد', "es": 'Recordatorio no encontrado', "ar": 'التذكير غير موجود'},
    "That push service isn't supported.": {"fa": 'این سرویس اعلان پشتیبانی نمی\u200cشود.', "es": 'Ese servicio de notificaciones no es compatible.', "ar": 'خدمة الإشعارات هذه غير مدعومة.'},
    'The subscription keys are not valid.': {"fa": 'کلیدهای اشتراک معتبر نیستند.', "es": 'Las claves de suscripción no son válidas.', "ar": 'مفاتيح الاشتراك غير صالحة.'},
    'Authentication required': {"fa": 'ابتدا وارد شوید', "es": 'Inicia sesión primero', "ar": 'سجّل الدخول أولاً'},
    'Goal not found.': {"fa": 'هدف پیدا نشد.', "es": 'Objetivo no encontrado.', "ar": 'الهدف غير موجود.'},
    'Holding not found': {"fa": 'دارایی پیدا نشد', "es": 'Posesión no encontrada', "ar": 'الحيازة غير موجودة'},
    'Admin access required': {"fa": 'دسترسی مدیر لازم است', "es": 'Se necesita acceso de administrador', "ar": 'يلزم وصول المسؤول'},
    'Super-admin access required': {"fa": 'دسترسی مدیر سامانه لازم است', "es": 'Se necesita acceso de superadministrador', "ar": 'يلزم وصول المسؤول الأعلى'},
    "You don't have permission to perform this action": {"fa": 'اجازه انجام این کار را ندارید', "es": 'No tienes permiso para realizar esta acción', "ar": 'ليست لديك صلاحية لهذا الإجراء'},
    'Amount too large': {"fa": 'مبلغ بیش از حد مجاز است', "es": 'Importe demasiado grande', "ar": 'المبلغ كبير جداً'},
    'Give username or user_id for the holder': {"fa": 'کاربر تنخواه\u200cدار را مشخص کنید', "es": 'Indica el usuario responsable', "ar": 'حدّد المستخدم المسؤول'},
    'Not your petty cash account': {"fa": 'این حساب تنخواه متعلق به شما نیست', "es": 'Esta caja chica no es tuya', "ar": 'العهدة النقدية هذه ليست لك'},
    'Petty cash account not found': {"fa": 'حساب تنخواه پیدا نشد', "es": 'Caja chica no encontrada', "ar": 'حساب العهدة النقدية غير موجود'},
    'Petty cash expense not found': {"fa": 'هزینه تنخواه پیدا نشد', "es": 'Gasto de caja chica no encontrado', "ar": 'مصروف العهدة النقدية غير موجود'},
    'This user already has an active petty cash account': {"fa": 'این کاربر از قبل حساب تنخواه فعال دارد', "es": 'Este usuario ya tiene una caja chica activa', "ar": 'لدى هذا المستخدم عهدة نقدية نشطة بالفعل'},
    'signed_amount must be non-zero': {"fa": 'مبلغ نمی\u200cتواند صفر باشد', "es": 'El importe no puede ser cero', "ar": 'لا يمكن أن يكون المبلغ صفراً'},
    '3-way match applies to purchase invoices (bills).': {"fa": 'تطبیق سه\u200cطرفه فقط برای فاکتور خرید است.', "es": 'La conciliación a tres bandas se aplica a facturas de compra.', "ar": 'المطابقة الثلاثية تخص فواتير الشراء.'},
    'A purchase order needs at least one line.': {"fa": 'سفارش خرید باید دست\u200cکم یک ردیف داشته باشد.', "es": 'Una orden de compra necesita al menos una línea.', "ar": 'يحتاج أمر الشراء إلى بند واحد على الأقل.'},
    'A receipt needs at least one line.': {"fa": 'رسید باید دست\u200cکم یک ردیف داشته باشد.', "es": 'Una recepción necesita al menos una línea.', "ar": 'يحتاج الاستلام إلى بند واحد على الأقل.'},
    'Purchase order not found.': {"fa": 'سفارش خرید پیدا نشد.', "es": 'Orden de compra no encontrada.', "ar": 'أمر الشراء غير موجود.'},
    'Supplier entity not found.': {"fa": 'تأمین\u200cکننده پیدا نشد.', "es": 'Proveedor no encontrado.', "ar": 'المورّد غير موجود.'},
    'Recurring rule not found': {"fa": 'قاعده تکرار پیدا نشد', "es": 'Regla recurrente no encontrada', "ar": 'القاعدة المتكررة غير موجودة'},
    'Text is empty': {"fa": 'متن خالی است', "es": 'El texto está vacío', "ar": 'النص فارغ'},
    'Give a positive amount or at least one priced line.': {"fa": 'مبلغی بیشتر از صفر یا دست\u200cکم یک ردیف قیمت\u200cدار وارد کنید.', "es": 'Indica un importe positivo o al menos una línea con precio.', "ar": 'حدّد مبلغاً موجباً أو بنداً مسعّراً واحداً على الأقل.'},
    'Recurring invoice not found.': {"fa": 'فاکتور دوره\u200cای پیدا نشد.', "es": 'Factura recurrente no encontrada.', "ar": 'الفاتورة المتكررة غير موجودة.'},
    "The schedule already issued invoices; its frequency, calendar and start can't change. Create a new one.": {"fa": 'این برنامه قبلاً فاکتور صادر کرده و تناوب، تقویم و تاریخ شروع آن قابل تغییر نیست. یک برنامه جدید بسازید.', "es": 'La programación ya emitió facturas; su frecuencia, calendario e inicio no pueden cambiar. Crea una nueva.', "ar": 'أصدرت الجدولة فواتير بالفعل؛ لا يمكن تغيير تكرارها وتقويمها وبدايتها. أنشئ جدولة جديدة.'},
    'The template bills nothing; check the lines.': {"fa": 'مبلغ این الگو صفر است؛ ردیف\u200cها را بررسی کنید.', "es": 'La plantilla no factura nada; revisa las líneas.', "ar": 'القالب لا يفوتر شيئاً؛ راجع البنود.'},
    # a template line saved before its VAT treatment was checked (#1)
    'A line of this recurring invoice is no longer valid; edit its lines.': {"fa": 'یکی از ردیف\u200cهای این فاکتور تکرارشونده دیگر معتبر نیست؛ ردیف\u200cها را ویرایش کنید.', "es": 'Una línea de esta factura recurrente ya no es válida; edita sus líneas.', "ar": 'أحد بنود هذه الفاتورة المتكررة لم يعد صالحاً؛ عدّل البنود.'},
    'This schedule has ended; create a new one.': {"fa": 'این برنامه پایان یافته است؛ یک برنامه جدید بسازید.', "es": 'Esta programación ha terminado; crea una nueva.', "ar": 'انتهت هذه الجدولة؛ أنشئ واحدة جديدة.'},
    'end_date is before start_date.': {"fa": 'تاریخ پایان پیش از تاریخ شروع است.', "es": 'La fecha de fin es anterior a la de inicio.', "ar": 'تاريخ النهاية قبل تاريخ البداية.'},
    'role must be client, supplier, payee, bank, or shareholder': {"fa": 'نقش باید مشتری، تأمین\u200cکننده، دریافت\u200cکننده، بانک یا سهامدار باشد', "es": 'El rol debe ser cliente, proveedor, beneficiario, banco o accionista', "ar": 'يجب أن يكون الدور عميلاً أو مورّداً أو مستفيداً أو بنكاً أو مساهماً'},
    'Choose the income source (self-employment or UK property) in the Making Tax Digital settings first.': {"fa": 'ابتدا منبع درآمد (خوداشتغالی یا ملک در بریتانیا) را در تنظیمات MTD انتخاب کنید.', "es": 'Elige primero la fuente de ingresos (autónomo o inmueble en Reino Unido) en los ajustes de MTD.', "ar": 'اختر مصدر الدخل أولاً (عمل حر أو عقار في المملكة المتحدة) في إعدادات MTD.'},
    'File content does not match declared type (possible MIME spoofing)': {"fa": 'محتوای فایل با نوع اعلام\u200cشده همخوانی ندارد', "es": 'El contenido del archivo no coincide con su tipo', "ar": 'محتوى الملف لا يطابق نوعه المعلن'},
    'File too small to validate signature': {"fa": 'فایل برای بررسی بیش از حد کوچک است', "es": 'El archivo es demasiado pequeño para comprobarlo', "ar": 'الملف أصغر من أن يُتحقق منه'},
    'Transaction must have non-zero amounts': {"fa": 'سند باید مبلغ غیرصفر داشته باشد', "es": 'El asiento debe tener importes distintos de cero', "ar": 'يجب أن يحتوي القيد على مبالغ غير صفرية'},
    'Required accounts not found. Seed chart of accounts first.': {"fa": 'حساب\u200cهای لازم پیدا نشد. ابتدا کدینگ حساب\u200cها را بسازید.', "es": 'Faltan cuentas necesarias. Crea primero el plan de cuentas.', "ar": 'الحسابات المطلوبة غير موجودة. أنشئ دليل الحسابات أولاً.'},
    # payroll's reasons, said after the employee's name ("<name>: <reason>")
    'Hours cannot be negative.': {"fa": 'ساعت نمی‌تواند منفی باشد.', "es": 'Las horas no pueden ser negativas.', "ar": 'لا يمكن أن تكون الساعات سالبة.'},
    'period_end is before period_start.': {"fa": 'پایان دوره پیش از شروع آن است.', "es": 'El fin del periodo es anterior a su inicio.', "ar": 'نهاية الفترة قبل بدايتها.'},
    'Gross cannot be negative.': {"fa": 'حقوق ناخالص نمی‌تواند منفی باشد.', "es": 'El bruto no puede ser negativo.', "ar": 'لا يمكن أن يكون الإجمالي سالباً.'},
    'Hourly employees need an hours value.': {"fa": 'برای کارمند ساعتی باید ساعت کار وارد شود.', "es": 'Los empleados por horas necesitan un número de horas.', "ar": 'يحتاج الموظفون بالساعة إلى عدد ساعات.'},
    'Hours must be greater than zero.': {"fa": 'ساعت باید بیشتر از صفر باشد.', "es": 'Las horas deben ser mayores que cero.', "ar": 'يجب أن تكون الساعات أكبر من الصفر.'},
    'Proration cannot be negative.': {"fa": 'ضریب تناسب نمی‌تواند منفی باشد.', "es": 'El prorrateo no puede ser negativo.', "ar": 'لا يمكن أن تكون نسبة التناسب سالبة.'},
    'Withholdings exceed gross pay — check the tax/deduction rates.': {"fa": 'کسورات از حقوق ناخالص بیشتر است؛ نرخ‌های مالیات و کسور را بررسی کنید.', "es": 'Las retenciones superan el bruto: revisa los tipos de impuestos y deducciones.', "ar": 'الاستقطاعات تتجاوز الأجر الإجمالي — راجع معدلات الضريبة والاستقطاع.'},
    'Every feed needs a name.': {"fa": 'برای هر منبع نرخ یک نام وارد کنید.', "es": 'Cada fuente necesita un nombre.', "ar": 'يحتاج كل مصدر إلى اسم.'},
    'The hour is 0–23.': {"fa": 'ساعت باید بین ۰ تا ۲۳ باشد.', "es": 'La hora va de 0 a 23.', "ar": 'الساعة من 0 إلى 23.'},
    # lists a page shows as they come (retest 2, 2026-10-02, #53): an invoice's
    # Moadian problems, a bank SMS it couldn't read, a statement's analysis,
    # an import's errors
    'No transaction rows could be read from this statement.': {"fa": 'هیچ ردیف تراکنشی از این صورت‌حساب خوانده نشد.', "es": 'No se pudo leer ninguna fila de movimientos de este extracto.', "ar": 'تعذّرت قراءة أي صف معاملات من هذا الكشف.'},
    "The PDF password isn't right.": {"fa": 'رمز PDF درست نیست.', "es": 'La contraseña del PDF no es correcta.', "ar": 'كلمة مرور ملف PDF غير صحيحة.'},
    'This PDF is password-protected.': {"fa": 'این فایل PDF رمزگذاری شده است.', "es": 'Este PDF está protegido con contraseña.', "ar": 'ملف PDF هذا محمي بكلمة مرور.'},
    'File is empty': {"fa": 'فایل خالی است', "es": 'El archivo está vacío', "ar": 'الملف فارغ'},
    'No active sheet found': {"fa": 'هیچ برگهٔ فعالی در فایل نیست', "es": 'No se encontró ninguna hoja activa', "ar": 'لم يُعثر على ورقة نشطة'},
    'Import has blocking errors': {"fa": 'فایل خطاهایی دارد که مانع ورود اطلاعات است', "es": 'La importación tiene errores que la bloquean', "ar": 'في الاستيراد أخطاء تمنعه'},
    # integrity of money movements (security review, 2026-10-06)
    'This entry has already been reversed.': {"fa": 'این سند قبلاً برگردانده شده است.', "es": 'Este asiento ya se ha revertido.', "ar": 'سبق عكس هذا القيد.'},
    'The extra this cheque paid was refunded or used on another invoice. Reverse that first.': {"fa": 'مازاد این چک مسترد شده یا در فاکتور دیگری به کار رفته است. ابتدا آن را برگردانید.', "es": 'El excedente que pagó este cheque se reembolsó o se usó en otra factura. Revierte eso primero.', "ar": 'الفائض الذي دفعه هذا الشيك استُرد أو استُخدم في فاتورة أخرى. اعكس ذلك أولًا.'},
    "This invoice's credit was refunded or used on another invoice. Reverse those first, then void it.": {"fa": 'بستانکاری این فاکتور مسترد شده یا در فاکتور دیگری به کار رفته است. ابتدا آن‌ها را برگردانید، سپس فاکتور را باطل کنید.', "es": 'El saldo a favor de esta factura se reembolsó o se usó en otra factura. Revierte eso primero y luego anúlala.', "ar": 'رصيد هذه الفاتورة استُرد أو استُخدم في فاتورة أخرى. اعكس ذلك أولًا، ثم ألغِها.'},
    'Invoice not found.': {"fa": 'فاکتور پیدا نشد.', "es": 'Factura no encontrada.', "ar": 'الفاتورة غير موجودة.'},
    'Already confirmed by سامانه مؤدیان; send a corrective invoice instead.': {"fa": 'سامانه مؤدیان این فاکتور را تأیید کرده است؛ به‌جای آن صورتحساب اصلاحی بفرستید.', "es": 'Ya confirmada por el sistema Moadian (سامانه مؤدیان); envía una factura rectificativa.', "ar": 'أكّدها نظام مؤديان (سامانه مؤدیان) بالفعل؛ أرسل فاتورة تصحيحية بدلًا منها.'},
    'Only sales invoices go to سامانه مؤدیان.': {"fa": 'فقط فاکتورهای فروش به سامانه مؤدیان ارسال می‌شوند.', "es": 'Solo las facturas de venta se envían al sistema Moadian (سامانه مؤدیان).', "ar": 'تُرسل فواتير المبيعات فقط إلى نظام مؤديان (سامانه مؤدیان).'},
    "Enter the company's tax memory id (شناسه یکتای حافظه مالیاتی) in the مؤدیان settings.": {"fa": 'شناسه یکتای حافظه مالیاتی شرکت را در تنظیمات مؤدیان وارد کنید.', "es": 'Introduce el identificador de memoria fiscal de la empresa (شناسه یکتای حافظه مالیاتی) en los ajustes de Moadian.', "ar": 'أدخل معرّف الذاكرة الضريبية للشركة (شناسه یکتای حافظه مالیاتی) في إعدادات مؤديان.'},
    "Add the company's economic code (شماره اقتصادی) or national id to the company profile.": {"fa": 'کد اقتصادی یا شناسه ملی شرکت را در مشخصات شرکت وارد کنید.', "es": 'Añade el código económico (شماره اقتصادی) o el identificador nacional en el perfil de la empresa.', "ar": 'أضف الرمز الاقتصادي للشركة (شماره اقتصادی) أو معرّفها الوطني إلى ملف الشركة.'},
    'The customer has no national id or economic code, so this goes as نوع دوم (type 2).': {"fa": 'مشتری کد ملی، شناسه ملی یا کد اقتصادی ندارد؛ این فاکتور از نوع دوم ارسال می‌شود.', "es": 'El cliente no tiene identificador nacional ni código económico, así que se envía como tipo 2 (نوع دوم).', "ar": 'ليس للعميل معرّف وطني ولا رمز اقتصادي، لذا تُرسل هذه الفاتورة من النوع الثاني (نوع دوم).'},
    "The customer's national id must be 10 digits (person) or 11 digits (company).": {"fa": 'کد ملی مشتری حقیقی باید ۱۰ رقم و شناسه ملی مشتری حقوقی ۱۱ رقم باشد.', "es": 'El identificador nacional del cliente debe tener 10 dígitos (persona) u 11 (empresa).', "ar": 'يجب أن يتكون المعرّف الوطني للعميل من 10 أرقام (فرد) أو 11 رقمًا (شركة).'},
    "The customer's national id fails its check digit; re-check the number.": {"fa": 'رقم کنترل کد/شناسه ملی مشتری درست نیست؛ شماره را دوباره بررسی کنید.', "es": 'El dígito de control del identificador nacional del cliente no coincide; revise el número.', "ar": 'رقم التحقق في المعرّف الوطني للعميل غير صحيح؛ راجع الرقم.'},
    "The customer's economic code is not valid; re-check the number.": {"fa": 'کد اقتصادی مشتری معتبر نیست؛ شماره را دوباره بررسی کنید.', "es": 'El código económico del cliente no es válido; revise el número.', "ar": 'الرمز الاقتصادي للعميل غير صالح؛ راجع الرقم.'},
    # a party's Iranian ids are checked when saved (issue #3)
    ("The national id is not valid: a person's national code has 10 digits and a company's national id 11, "
     "with a matching check digit."): {
        "fa": 'کد/شناسه ملی معتبر نیست: کد ملی شخص حقیقی ۱۰ رقم و شناسه ملی شخص حقوقی ۱۱ رقم است و رقم آخر باید با رقم کنترل بخواند.',
        "es": 'El identificador nacional no es válido: el de una persona tiene 10 dígitos y el de una empresa 11, con el dígito de control correcto.',
        "ar": 'المعرّف الوطني غير صالح: الرمز الوطني للفرد من 10 أرقام والمعرّف الوطني للشركة من 11 رقمًا، مع رقم تحقق صحيح.'},
    ("The economic code is not valid: a company's is its 11-digit national id, a person's a 10-digit "
     "national code or a 12- or 14-digit code."): {
        "fa": 'کد اقتصادی معتبر نیست: کد اقتصادی شخص حقوقی همان شناسه ملی ۱۱ رقمی است و کد اقتصادی شخص حقیقی کد ملی ۱۰ رقمی یا کدی ۱۲ یا ۱۴ رقمی.',
        "es": 'El código económico no es válido: el de una empresa es su identificador nacional de 11 dígitos; el de una persona, su código nacional de 10 dígitos o un código de 12 o 14 dígitos.',
        "ar": 'الرمز الاقتصادي غير صالح: رمز الشركة هو معرّفها الوطني من 11 رقمًا، ورمز الفرد رمزه الوطني من 10 أرقام أو رمز من 12 أو 14 رقمًا.'},
    "The customer's postal code must be 10 digits.": {"fa": 'کد پستی مشتری باید ۱۰ رقم باشد.', "es": 'El código postal del cliente debe tener 10 dígitos.', "ar": 'يجب أن يتكون الرمز البريدي للعميل من 10 أرقام.'},
    'The customer has no postal code.': {"fa": 'مشتری کد پستی ندارد.', "es": 'El cliente no tiene código postal.', "ar": 'ليس للعميل رمز بريدي.'},
    'This invoice has credit notes; send them as return invoices (برگشت از فروش) separately.': {"fa": 'این فاکتور برگ بستانکار دارد؛ آن‌ها را جداگانه به‌صورت صورتحساب برگشت از فروش ارسال کنید.', "es": 'Esta factura tiene notas de crédito; envíalas por separado como facturas de devolución (برگشت از فروش).', "ar": 'لهذه الفاتورة إشعارات دائنة؛ أرسلها منفصلة كفواتير مرتجعات مبيعات (برگشت از فروش).'},
    'empty message': {"fa": 'پیام خالی است', "es": 'mensaje vacío', "ar": 'رسالة فارغة'},
    'no amount found': {"fa": 'مبلغی پیدا نشد', "es": 'no se encontró ningún importe', "ar": 'لم يُعثر على مبلغ'},
    'could not tell money in from money out': {"fa": 'معلوم نشد واریز است یا برداشت', "es": 'no se pudo saber si es un ingreso o un cargo', "ar": 'تعذّر معرفة ما إذا كان إيداعًا أم سحبًا'},
    'no date found': {"fa": 'تاریخی پیدا نشد', "es": 'no se encontró ninguna fecha', "ar": 'لم يُعثر على تاريخ'},
    'Could not detect required columns (date and amount)': {"fa": 'ستون‌های لازم (تاریخ و مبلغ) پیدا نشد', "es": 'No se encontraron las columnas necesarias (fecha e importe)', "ar": 'تعذّر العثور على الأعمدة المطلوبة (التاريخ والمبلغ)'},
    'openpyxl not installed — cannot parse Excel files': {"fa": 'خواندن فایل اکسل روی این سرور ممکن نیست (openpyxl نصب نیست)', "es": 'No se pueden leer archivos de Excel en este servidor (openpyxl no está instalado)', "ar": 'لا يمكن قراءة ملفات Excel على هذا الخادم (openpyxl غير مثبّت)'},
    'No recognizable chart files uploaded': {"fa": 'هیچ فایل قابل‌تشخیصی از کدینگ حساب‌ها بارگذاری نشد', "es": 'No se subió ningún archivo de plan de cuentas reconocible', "ar": 'لم يُرفع أي ملف دليل حسابات يمكن التعرّف عليه'},
    'These exact files were already imported — confirming again re-applies as an update (no duplicates).': {"fa": 'همین فایل‌ها قبلاً وارد شده‌اند؛ تأیید دوباره آن‌ها را به‌روز می‌کند و چیزی تکراری نمی‌شود.', "es": 'Estos mismos archivos ya se importaron; confirmar de nuevo los aplica como actualización (sin duplicados).', "ar": 'سبق استيراد هذه الملفات نفسها؛ التأكيد مرة أخرى يطبّقها كتحديث (دون تكرار).'},
    'Negative operating cash flow — the business is consuming cash from operations.': {"fa": 'جریان نقد عملیاتی منفی است؛ کسب‌وکار از محل عملیات نقد مصرف می‌کند.', "es": 'Flujo de caja operativo negativo: el negocio consume efectivo en sus operaciones.', "ar": 'التدفق النقدي التشغيلي سالب؛ النشاط يستهلك النقد من عملياته.'},
}

# an invoice's status / kind as a reader says it
_INVOICE_STATUS = {
    "fa": {"draft": "پیش‌نویس", "issued": "صادرشده", "partially_paid": "بخشی پرداخت‌شده", "paid": "پرداخت‌شده", "void": "باطل",
           "voided": "باطل‌شده", "canceled": "لغوشده", "credited": "برگشت‌شده"},
    "es": {"draft": "borrador", "issued": "emitida", "partially_paid": "pagada en parte", "paid": "pagada", "void": "anulada",
           "voided": "anulada", "canceled": "cancelada", "credited": "abonada"},
    "ar": {"draft": "مسودة", "issued": "صادرة", "partially_paid": "مدفوعة جزئياً", "paid": "مدفوعة", "void": "ملغاة",
           "voided": "ملغاة", "canceled": "ملغاة", "credited": "مُرتجعة"},
}
_CHART_TIER = {"fa": {"group": "گروه", "kol": "کل", "moein": "معین", "tafsili": "تفصیلی"},
               "es": {"group": "grupo", "kol": "mayor (کل)", "moein": "subcuenta (معین)", "tafsili": "detalle (تفصیلی)"},
               "ar": {"group": "مجموعة", "kol": "الأستاذ (کل)", "moein": "المساعد (معین)", "tafsili": "التفصيلي (تفصیلی)"}}
_INVOICE_KIND = {"fa": {"Sales": "فروش", "Purchase": "خرید"}, "es": {"Sales": "venta", "Purchase": "compra"},
                 "ar": {"Sales": "مبيعات", "Purchase": "مشتريات"}}

_PAY_RUN_STATUS = {
    "fa": {"draft": "پیش‌نویس", "posted": "ثبت‌شده", "paid": "پرداخت‌شده", "voided": "باطل‌شده"},
    "es": {"draft": "en borrador", "posted": "contabilizada", "paid": "pagada", "voided": "anulada"},
    "ar": {"draft": "مسودة", "posted": "مرحّلة", "paid": "مدفوعة", "voided": "ملغاة"},
}
_QUOTE_STATUS = {
    "fa": {"draft": "پیش‌نویس", "sent": "ارسال‌شده", "accepted": "پذیرفته‌شده", "declined": "ردشده", "converted": "تبدیل‌شده"},
    "es": {"draft": "en borrador", "sent": "enviado", "accepted": "aceptado", "declined": "rechazado", "converted": "convertido"},
    "ar": {"draft": "مسودة", "sent": "مُرسل", "accepted": "مقبول", "declined": "مرفوض", "converted": "محوّل"},
}
_LOCALE = {"fa": {"ir": "ایران", "uk": "بریتانیا"}, "es": {"ir": "Irán", "uk": "Reino Unido"},
           "ar": {"ir": "إيران", "uk": "المملكة المتحدة"}}


_CHEQUE_STATUS = {
    "fa": {"pending": "در انتظار", "deposited": "در جریان وصول", "settled": "وصول‌شده", "bounced": "برگشتی", "returned": "عودت‌شده",
           "endorsed": "خرج‌شده", "cancelled": "لغوشده"},
    "es": {"pending": "pendiente", "deposited": "en cobro", "settled": "cobrado", "bounced": "rechazado", "returned": "devuelto",
           "endorsed": "endosado", "cancelled": "cancelado"},
    "ar": {"pending": "معلّق", "deposited": "قيد التحصيل", "settled": "محصّل", "bounced": "مرتجع", "returned": "معاد",
           "endorsed": "مظهّر", "cancelled": "ملغى"},
}
_PO_STATUS = {
    "fa": {"draft": "پیش‌نویس", "issued": "صادرشده", "partially_received": "دریافت جزئی", "received": "دریافت‌شده",
           "closed": "بسته‌شده", "cancelled": "لغوشده"},
    "es": {"draft": "en borrador", "issued": "emitida", "partially_received": "recibida en parte", "received": "recibida",
           "closed": "cerrada", "cancelled": "cancelada"},
    "ar": {"draft": "مسودة", "issued": "صادر", "partially_received": "مستلم جزئياً", "received": "مستلم", "closed": "مغلق",
           "cancelled": "ملغى"},
}
_CLAIM_STATUS = {
    "fa": {"pending": "در انتظار", "submitted": "ارسال‌شده", "approved": "تأییدشده", "rejected": "ردشده", "reimbursed": "بازپرداخت‌شده"},
    "es": {"pending": "pendiente", "submitted": "enviada", "approved": "aprobada", "rejected": "rechazada", "reimbursed": "reembolsada"},
    "ar": {"pending": "معلّقة", "submitted": "مُرسلة", "approved": "معتمدة", "rejected": "مرفوضة", "reimbursed": "مسدّدة"},
}
_ENTITY_TYPE = {
    "fa": {"client": "مشتری", "supplier": "تأمین‌کننده", "bank": "بانک", "employee": "کارمند", "shareholder": "سهامدار", "payee": "دریافت‌کننده"},
    "es": {"client": "cliente", "supplier": "proveedor", "bank": "banco", "employee": "empleado", "shareholder": "accionista", "payee": "beneficiario"},
    "ar": {"client": "عميل", "supplier": "مورّد", "bank": "بنك", "employee": "موظف", "shareholder": "مساهم", "payee": "مستفيد"},
}

_CHEQUE_SETTING = {
    "fa": {"The width": "عرض", "The height": "ارتفاع", "The horizontal offset": "جابه‌جایی افقی",
           "The vertical offset": "جابه‌جایی عمودی", "The font size": "اندازه قلم"},
    "es": {"The width": "El ancho", "The height": "El alto", "The horizontal offset": "El desplazamiento horizontal",
           "The vertical offset": "El desplazamiento vertical", "The font size": "El tamaño de letra"},
    "ar": {"The width": "العرض", "The height": "الارتفاع", "The horizontal offset": "الإزاحة الأفقية",
           "The vertical offset": "الإزاحة العمودية", "The font size": "حجم الخط"},
}
_CHEQUE_PART = {
    "fa": {"width": "عرض کادر", "left edge": "لبه چپ کادر", "top": "لبه بالای کادر"},
    "es": {"width": "El ancho del campo", "left edge": "El borde izquierdo del campo", "top": "El borde superior del campo"},
    "ar": {"width": "عرض حقل", "left edge": "الحافة اليسرى لحقل", "top": "الحافة العليا لحقل"},
}
_CHEQUE_BOX = {
    "fa": {"date": "تاریخ", "date_words": "تاریخ به حروف", "payee": "در وجه", "national_id": "کد ملی",
           "amount_words": "مبلغ به حروف", "amount": "مبلغ"},
    "es": {"date": "fecha", "date_words": "fecha en letras", "payee": "beneficiario", "national_id": "documento de identidad",
           "amount_words": "importe en letras", "amount": "importe"},
    "ar": {"date": "التاريخ", "date_words": "التاريخ كتابةً", "payee": "المستفيد", "national_id": "الرقم الوطني",
           "amount_words": "المبلغ كتابةً", "amount": "المبلغ"},
}


class _Pattern:
    def __init__(self, regex: str, text: dict[str, str], *, values: Mapping[str, dict] | None = None,
                 nested: tuple[str, ...] = (), example: str | None = None):
        self.regex = re.compile(regex, re.S)
        self.text = text
        self.values = values or {}      # group → {lang: {raw: said}}
        self.nested = nested            # groups that are messages themselves
        # a message the code really builds, when its run-time parts are a fixed
        # set (tests/test_api_messages.py checks it fits the raising f-string)
        self.example = example

    def render(self, m: re.Match, lang: str) -> str:
        parts = {}
        for name, raw in m.groupdict().items():
            if name in self.nested:
                said = _translated(raw, lang) or raw
                if said == raw and "; " in raw:      # several messages, joined
                    said = "; ".join(_translated(part, lang) or part for part in raw.split("; "))
            else:
                said = self.values.get(name, {}).get(lang, {}).get(raw, raw)
                if said == raw and name in _ACCOUNT_CODES:
                    said = _code(raw, lang)
                elif said == raw and name not in _AS_TYPED:
                    said = _figure(raw, lang)
            parts[name] = _iso(said, lang)
        return self.text[lang].format(**parts)


# A count or an amount inside a Persian sentence reads in Persian digits: «هر بار
# حداکثر 50 پیامک», «هزینه 2,500,000 از موجودی تنخواه» (Persian copy review,
# 2026-10-31). An identifier keeps the digits it was typed in (docs/FA_GLOSSARY.md);
# an account code is written in Persian digits, nothing else changed, as the web and
# the phone show it (the owner's call, 2026-10-31, scenario BJ2).
_FIGURE = re.compile(r"^[-−+]?[0-9][0-9,]*(?:\.[0-9]+)?%?$")
_AS_TYPED = frozenset({"id", "t", "number", "v", "sayad", "line", "value", "barcode"})
_ACCOUNT_CODES = frozenset({"code", "codes"})
_FA_CODE_DIGITS = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")


def _code(value: str, lang: str) -> str:
    """«1110» → «۱۱۱۰» in Persian: the digits only, so «11.10» never reads as a decimal."""
    return value.translate(_FA_CODE_DIGITS) if lang == "fa" and isinstance(value, str) else value


def _figure(value: str, lang: str) -> str:
    if lang != "fa" or not isinstance(value, str) or not _FIGURE.match(value):
        return value
    from app.core.money import persian_figures
    return persian_figures(value).replace("%", "٪")


def _currency_names() -> dict:
    """«Iranian rial» → «ریال ایران», for a message that names a currency (app/core/currencies.py)."""
    from app.core.currencies import NAMES
    return {lang: {row[0]: row[i] for row in NAMES.values()} for i, lang in ((1, "fa"), (2, "es"), (3, "ar"))}


_CURRENCY_NAMES = _currency_names()

# the company's country and VAT treatments in a tax message (#1)
_VAT_COUNTRY = {"fa": {"the UK": "بریتانیا", "Iran": "ایران", "Oman": "عمان", "the UAE": "امارات متحده عربی"},
                "es": {"the UK": "el Reino Unido", "Iran": "Irán", "Oman": "Omán", "the UAE": "los Emiratos Árabes Unidos"},
                "ar": {"the UK": "المملكة المتحدة", "Iran": "إيران", "Oman": "عُمان", "the UAE": "الإمارات العربية المتحدة"}}
_VAT_TREATMENT = {
    "fa": {"The standard rate": "نرخ استاندارد", "Zero rating": "نرخ صفر", "Exemption": "معافیت",
           "Reverse charge": "معکوس (reverse charge)"},
    "es": {"The standard rate": "tipo general", "Zero rating": "tipo cero", "Exemption": "exención",
           "Reverse charge": "inversión del sujeto pasivo"},
    "ar": {"The standard rate": "النسبة الأساسية", "Zero rating": "نسبة الصفر", "Exemption": "الإعفاء",
           "Reverse charge": "الاحتساب العكسي"},
}


PATTERNS: list[_Pattern] = [
    _Pattern(r"^You've sent (?P<n>\d+) messages to support today\. The desk has them all; write again tomorrow\.$",
             {"fa": "امروز {n} پیام به پشتیبانی فرستاده‌اید. همه به دستش رسیده؛ فردا دوباره بنویسید.",
              "es": "Hoy has enviado {n} mensajes a soporte. Los tiene todos; vuelve a escribir mañana.",
              "ar": "أرسلت اليوم {n} رسالة إلى الدعم. وصلت كلها؛ اكتب مجدداً غداً."},
             example="You've sent 30 messages to support today. The desk has them all; write again tomorrow."),
    _Pattern(r"^Invalid confirmation_token format: (?P<t>.+)$",
             {"fa": "شناسهٔ تأیید نامعتبر است: {t}", "es": "Token de confirmación no válido: {t}", "ar": "رمز التأكيد غير صالح: {t}"}),
    _Pattern(r"^No proposal found for token (?P<t>\S+)$",
             {"fa": "پیشنهادی با این شناسه پیدا نشد: {t}", "es": "No hay ninguna propuesta con el token {t}", "ar": "لا يوجد اقتراح بالرمز {t}"}),
    _Pattern(r"^No executor for tool (?P<tool>.+) — this tool's execute path has not been implemented yet\.$",
             {"fa": "اجرای ابزار {tool} هنوز پیاده‌سازی نشده است.", "es": "La herramienta {tool} aún no se puede ejecutar.",
              "ar": "لم يُنفَّذ تشغيل الأداة {tool} بعد."}),
    _Pattern(r"^Proposal expired \(created [^,]+, TTL \d+s\)\. Ask the assistant to draft a new one\.$",
             {"fa": "مهلت این پیشنهاد تمام شده است. از دستیار بخواهید پیشنهاد تازه\u200cای آماده کند.",
              "es": "La propuesta caducó. Pide al asistente que redacte una nueva.",
              "ar": "انتهت صلاحية الاقتراح. اطلب من المساعد صياغة اقتراح جديد."}),
    _Pattern(r"^Transaction not found: (?P<id>\S+)$",
             {"fa": "سند پیدا نشد: {id}", "es": "Asiento no encontrado: {id}", "ar": "القيد غير موجود: {id}"}),
    _Pattern(r"^Unknown posting category: (?P<c>.+)$",
             {"fa": "نوع ثبت ناشناخته: {c}", "es": "Tipo de asiento desconocido: {c}", "ar": "نوع قيد غير معروف: {c}"}),
    _Pattern(r"^Account not found: (?P<code>.+)$",
             {"fa": "حساب پیدا نشد: {code}", "es": "Cuenta no encontrada: {code}", "ar": "الحساب غير موجود: {code}"}),
    _Pattern(r"^Entity not found: (?P<id>\S+)$",
             {"fa": "طرف حساب پیدا نشد: {id}", "es": "Tercero no encontrado: {id}", "ar": "الطرف غير موجود: {id}"}),
    # a count's card confirmed after the place changed the other way (scenario CT1)
    _Pattern(r"^(?P<place>.+) holds (?P<n>\S+) (?P<cur>.+?) now, "
             r"(?P<what>what was counted|less than was counted|more than was counted): "
             r"nothing of this card is left to record\. Cancel it, and count again if needed\.$",
             {"fa": "{place} اکنون {n} {cur} دارد، {what}: از این کارت چیزی برای ثبت نمانده است. لغوش کنید و اگر لازم است دوباره بشمارید.",
              "es": "{place} tiene ahora {n} {cur}, {what}: no queda nada de esta tarjeta por registrar. Cancélala y vuelve a contar si hace falta.",
              "ar": "{place} فيه الآن {n} {cur}، {what}: لم يبقَ من هذه البطاقة شيء يُسجَّل. ألغِها وأعد العدّ إن لزم."},
             values={"cur": _CURRENCY_NAMES,
                     "what": {"fa": {"what was counted": "همان قدر که شمرده شد",
                                     "less than was counted": "کمتر از آنچه شمرده شد",
                                     "more than was counted": "بیشتر از آنچه شمرده شد"},
                              "es": {"what was counted": "lo que se contó", "less than was counted": "menos de lo que se contó",
                                     "more than was counted": "más de lo que se contó"},
                              "ar": {"what was counted": "ما عُدّ تمامًا", "less than was counted": "أقل مما عُدّ",
                                     "more than was counted": "أكثر مما عُدّ"}}},
             example="کیف پول قشنگم holds 5 Omani rial now, less than was counted: nothing of this card is left to record. "
                     "Cancel it, and count again if needed."),
    _Pattern(r"^At most (?P<n>\d+) messages at a time$",
             {"fa": "هر بار حداکثر {n} پیامک پذیرفته می‌شود.", "es": "Como máximo {n} mensajes a la vez.",
              "ar": "{n} رسالة على الأكثر في كل مرة."}),
    _Pattern(r"^These books already have entries in (?P<cur>.+), so they keep counting in it\. "
             r"A person's books choose their currency before the first entry\.$",
             {"fa": "در این دفاتر از قبل ثبت‌هایی به {cur} هست، پس ارز آن‌ها تغییر نمی‌کند. ارز دفاتر شخصی باید پیش از اولین ثبت انتخاب شود.",
              "es": "Estos libros ya tienen asientos en {cur}, así que siguen en esa moneda. Los libros personales eligen su moneda antes del primer asiento.",
              "ar": "في هذه الدفاتر قيود بعملة {cur} بالفعل، فتبقى بها. الدفاتر الشخصية تختار عملتها قبل أول قيد."},
             values={"cur": _CURRENCY_NAMES},
             example="These books already have entries in Iranian rial, so they keep counting in it. "
                     "A person's books choose their currency before the first entry."),
    _Pattern(r"^Choose one of the listed currencies: (?P<list>.+)\.$",
             {"fa": "یکی از ارزهای فهرست را انتخاب کنید: {list}.", "es": "Elija una de las monedas de la lista: {list}.",
              "ar": "اختر إحدى العملات المدرجة: {list}."}),
    _Pattern(r"^Attachment already linked: (?P<id>\S+)$",
             {"fa": "پیوست قبلاً متصل شده است: {id}", "es": "El adjunto ya está vinculado: {id}", "ar": "المرفق مرتبط بالفعل: {id}"}),
    _Pattern(r"^Payment method not found: (?P<name>.+)$",
             {"fa": "روش پرداخت پیدا نشد: {name}", "es": "Método de pago no encontrado: {name}", "ar": "طريقة الدفع غير موجودة: {name}"}),
    _Pattern(r"^No fee rule mapped for (?P<method>.+) via (?P<bank>.+)\.$",
             {"fa": "برای {method} از طریق {bank} قاعده کارمزدی تعریف نشده است.",
              "es": "No hay regla de comisión para {method} con {bank}.",
              "ar": "لا توجد قاعدة رسوم لـ {method} عبر {bank}."}),
    _Pattern(r"^Add the exchange rate for (?P<cur>[A-Z]{3}) on (?P<d>[0-9-]+) first: stock is kept in the base currency\.$",
             {"fa": "ابتدا نرخ ارز {cur} در تاریخ {d} را وارد کنید؛ موجودی کالا به ارز پایه نگهداری می‌شود.",
              "es": "Añada primero el tipo de cambio de {cur} del {d}: las existencias se llevan en la moneda base.",
              "ar": "أضف أولًا سعر صرف {cur} بتاريخ {d}: يُحفظ المخزون بالعملة الأساسية."},
             example="Add the exchange rate for USD on 2026-10-13 first: stock is kept in the base currency."),
    _Pattern(r"^(?P<number>.+) moved no stock: record goods coming back on the Inventory page\.$",
             {"fa": "فاکتور {number} موجودی کالا را جابه‌جا نکرده است؛ کالای برگشتی را در صفحهٔ انبار ثبت کنید.",
              "es": "{number} no movió existencias: registre la mercancía devuelta en la página de Inventario.",
              "ar": "لم تحرّك {number} أي مخزون: سجّل البضاعة المرتجعة في صفحة المخزون."}),
    _Pattern(r"^(?P<name>.+) wasn't on (?P<number>.+), so it can't come back on its credit note\.$",
             {"fa": "کالای «{name}» در فاکتور {number} نبوده است، پس نمی‌توان آن را با برگ بستانکار این فاکتور برگرداند.",
              "es": "{name} no estaba en {number}, así que no puede volver con su nota de crédito.",
              "ar": "لم يكن {name} في {number}، فلا يمكن إرجاعه بإشعاره الدائن."}),
    _Pattern(r"^Only (?P<n>[0-9.]+) (?P<name>.+) can come back on (?P<number>.+)\.$",
             {"fa": "از «{name}» فقط {n} را می‌توان با برگ بستانکار فاکتور {number} برگرداند.",
              "es": "Solo pueden volver {n} {name} con {number}.",
              "ar": "لا يمكن أن يعود من {name} إلا {n} على {number}."}),
    _Pattern(r"^Stock has posted from (?P<d>[0-9-]+); that date can't move\. Switch it back on from the same date\.$",
             {"fa": "موجودی کالا از {d} در دفاتر ثبت شده و این تاریخ قابل تغییر نیست. «موجودی کالا در دفاتر» را از همان تاریخ دوباره روشن کنید.",
              "es": "Las existencias se contabilizan desde {d}; esa fecha no puede cambiar. Vuelva a activarlo desde la misma fecha.",
              "ar": "رُحِّل المخزون منذ {d}، ولا يمكن تغيير هذا التاريخ. أعد تشغيله من التاريخ نفسه."},
             example="Stock has posted from 2026-10-01; that date can't move. Switch it back on from the same date."),
    _Pattern(r"^The amount can have at most (?P<n>\d+) decimal places in (?P<cur>.+)\.$",
             {"fa": "مبلغ به {cur} حداکثر می‌تواند {n} رقم اعشار داشته باشد.",
              "es": "El importe puede tener como máximo {n} decimales en {cur}.",
              "ar": "يمكن أن يحتوي المبلغ بـ {cur} على {n} منازل عشرية كحد أقصى."},
             example="The amount can have at most 2 decimal places in GBP."),
    _Pattern(r"^The card said (?P<was>[0-9][0-9,.]*) (?P<cur>.+); (?P<now>[0-9][0-9,.]*) is far from it\. "
             r"If it's right, tell the assistant the amount in the chat\.$",
             {"fa": "کارت {was} {cur} بود و {now} خیلی با آن فرق دارد؛ اگر درست است، مبلغ را در گفتگو بنویسید.",
              "es": "La tarjeta decía {was} {cur}; {now} se aleja mucho. Si es correcto, dile el importe al asistente en el chat.",
              "ar": "كانت البطاقة {was} {cur}، و{now} بعيد عنه كثيرًا. إن كان صحيحًا فاكتب المبلغ للمساعد في المحادثة."},
             values={"cur": _CURRENCY_NAMES},
             example="The card said 1,258.09 US dollar; 125.10 is far from it. If it's right, tell the assistant "
                     "the amount in the chat."),
    _Pattern(r"^The amount can't have decimals in (?P<cur>.+)\.$",
             {"fa": "مبلغ به {cur} نمی‌تواند اعشار داشته باشد.", "es": "El importe no puede tener decimales en {cur}.",
              "ar": "لا يمكن أن يحتوي المبلغ بـ {cur} على كسور عشرية."}),
    _Pattern(r"^Debits \((?P<d>[^)]*)\) must equal credits \((?P<c>[^)]*)\)$",
             {"fa": "جمع بدهکار ({d}) باید با جمع بستانکار ({c}) برابر باشد",
              "es": "El debe ({d}) debe ser igual al haber ({c})", "ar": "يجب أن يساوي المدين ({d}) الدائن ({c})"}),
    _Pattern(r"^Transaction dated (?P<date>\S+): debits \((?P<d>[^)]*)\) must equal credits \((?P<c>[^)]*)\)$",
             {"fa": "سند {date}: جمع بدهکار ({d}) باید با جمع بستانکار ({c}) برابر باشد",
              "es": "Asiento del {date}: el debe ({d}) debe ser igual al haber ({c})",
              "ar": "القيد المؤرخ {date}: يجب أن يساوي المدين ({d}) الدائن ({c})"}),
    _Pattern(r"^Account codes not found in chart: (?P<codes>.+?)\. Please create them first or adjust the mapping\.$",
             {"fa": "این کدهای حساب در کدینگ حساب‌ها نیستند: {codes}. ابتدا آن‌ها را بسازید یا معادل‌سازی را اصلاح کنید.",
              "es": "Estos códigos no están en el plan de cuentas: {codes}. Créalos primero o ajusta la asignación.",
              "ar": "رموز الحسابات هذه ليست في الدليل: {codes}. أنشئها أولاً أو عدّل المطابقة."}),
    _Pattern(r"^Cannot pay a (?P<status>\w+) invoice\.$",
             {"fa": "فاکتور {status} را نمی‌توان پرداخت کرد.", "es": "No se puede pagar una factura {status}.",
              "ar": "لا يمكن دفع فاتورة {status}."}, values={"status": _INVOICE_STATUS}),
    _Pattern(r"^Only draft invoices can be deleted; this one is (?P<status>\w+)\. Void it instead\.$",
             {"fa": "فقط فاکتور پیش‌نویس حذف می‌شود؛ این فاکتور {status} است. به‌جای حذف، آن را باطل کنید.",
              "es": "Solo se pueden eliminar facturas en borrador; esta está {status}. Anúlala en su lugar.",
              "ar": "لا تُحذف إلا الفواتير المسودة؛ هذه {status}. ألغها بدلاً من ذلك."}, values={"status": _INVOICE_STATUS}),
    _Pattern(r"^Payment currency must match the invoice \((?P<cur>[^)]*)\)\.$",
             {"fa": "ارز پرداخت باید با ارز فاکتور ({cur}) یکی باشد.", "es": "La moneda del pago debe coincidir con la factura ({cur}).",
              "ar": "يجب أن تطابق عملة الدفع عملة الفاتورة ({cur})."}),
    _Pattern(r"^Credit note currency must match the invoice \((?P<cur>[^)]*)\)\.$",
             {"fa": "ارز برگ بستانکار باید با ارز فاکتور ({cur}) یکی باشد.",
              "es": "La moneda de la nota de crédito debe coincidir con la factura ({cur}).",
              "ar": "يجب أن تطابق عملة الإشعار الدائن عملة الفاتورة ({cur})."}),
    _Pattern(r"^Credit note \((?P<amount>[^)]*)\) exceeds what is left to credit \((?P<left>[^)]*)\)\.$",
             {"fa": "مبلغ برگ بستانکار ({amount}) از مانده قابل برگشت این فاکتور ({left}) بیشتر است.",
              "es": "La nota de crédito ({amount}) supera lo que queda por abonar ({left}).",
              "ar": "الإشعار الدائن ({amount}) يتجاوز ما تبقّى قابلاً للإرجاع ({left})."}),
    _Pattern(r"^Cannot credit a (?P<status>\w+) invoice\.$",
             {"fa": "برای فاکتور {status} نمی‌توان برگ بستانکار صادر کرد.", "es": "No se puede abonar una factura {status}.",
              "ar": "لا يمكن إصدار إشعار دائن لفاتورة {status}."}, values={"status": _INVOICE_STATUS}),
    _Pattern(r"^Refund \((?P<amount>[^)]*)\) exceeds the credit left \((?P<left>[^)]*)\)\.$",
             {"fa": "مبلغ استرداد ({amount}) از بستانکاری باقی‌مانده ({left}) بیشتر است.",
              "es": "El reembolso ({amount}) supera el saldo a favor que queda ({left}).",
              "ar": "الاسترداد ({amount}) يتجاوز الرصيد الدائن المتبقي ({left})."}),
    _Pattern(r"^Could not post the refund — (?P<reason>.+)$",
             {"fa": "استرداد ثبت نشد — {reason}", "es": "No se pudo registrar el reembolso — {reason}",
              "ar": "تعذّر ترحيل الاسترداد — {reason}"}, nested=("reason",)),
    _Pattern(r"^Entry not balanced: DR (?P<d>\S+) != CR (?P<c>\S+)\.$",
             {"fa": "سند تراز نیست: بدهکار {d} ≠ بستانکار {c}.", "es": "El asiento no cuadra: debe {d} ≠ haber {c}.",
              "ar": "القيد غير متوازن: مدين {d} ≠ دائن {c}."}),
    _Pattern(r"^(?P<kind>Sales|Purchase) invoice number '(?P<number>[^']*)' already exists \(id (?P<id>[^)]*)\)\.$",
             {"fa": "شماره فاکتور {kind} «{number}» قبلاً ثبت شده است (شناسه {id}).",
              "es": "Ya existe una factura de {kind} con el número «{number}» (id {id}).",
              "ar": "رقم فاتورة {kind} «{number}» موجود بالفعل (المعرّف {id})."}, values={"kind": _INVOICE_KIND}),
    # the same, when two requests raced and the database's unique index answered (scenario CV4)
    _Pattern(r"^(?P<kind>Sales|Purchase) invoice number '(?P<number>[^']*)' already exists\.$",
             {"fa": "شماره فاکتور {kind} «{number}» قبلاً ثبت شده است.",
              "es": "Ya existe una factura de {kind} con el número «{number}».",
              "ar": "رقم فاتورة {kind} «{number}» موجود بالفعل."}, values={"kind": _INVOICE_KIND}),
    _Pattern(r"^Could not post the payment — (?P<reason>.+)$",
             {"fa": "پرداخت ثبت نشد — {reason}", "es": "No se pudo registrar el pago — {reason}", "ar": "تعذّر ترحيل الدفعة — {reason}"},
             nested=("reason",)),
    _Pattern(r"^Could not post the credit note — (?P<reason>.+)$",
             {"fa": "برگ بستانکار ثبت نشد — {reason}", "es": "No se pudo registrar la nota de crédito — {reason}",
              "ar": "تعذّر ترحيل الإشعار الدائن — {reason}"}, nested=("reason",)),
    _Pattern(r"^OCR failed: (?P<reason>.+)$",
             {"fa": "خواندن تصویر انجام نشد: {reason}", "es": "Falló el reconocimiento del texto: {reason}",
              "ar": "فشلت قراءة الصورة: {reason}"}, nested=("reason",)),
    # payroll, time, users, quotes
    _Pattern(r"^Run already (?P<status>\w+); cannot post again\.$",
             {"fa": "این لیست حقوق قبلاً {status} است؛ دوباره ثبت نمی‌شود.", "es": "La nómina ya está {status}; no se puede volver a contabilizar.",
              "ar": "الدورة {status} بالفعل؛ لا يمكن ترحيلها مرة أخرى."}, values={"status": _PAY_RUN_STATUS}),
    _Pattern(r"^Run is (?P<status>\w+); post it before paying\.$",
             {"fa": "این لیست حقوق {status} است؛ پیش از پرداخت آن را ثبت کنید.", "es": "La nómina está {status}; contabilízala antes de pagarla.",
              "ar": "الدورة {status}؛ رحّلها قبل الدفع."}, values={"status": _PAY_RUN_STATUS}),
    _Pattern(r"^A (?P<locale>\w+) rule set for (?P<year>\d+) already exists\.$",
             {"fa": "مجموعه قواعد {locale} برای سال {year} قبلاً وجود دارد.", "es": "Ya existe una normativa de {locale} para {year}.",
              "ar": "توجد بالفعل مجموعة قواعد {locale} لسنة {year}."}, values={"locale": _LOCALE}),
    _Pattern(r"^No pay profile for: (?P<who>.+)$",
             {"fa": "برای این افراد مشخصات حقوقی ثبت نشده است: {who}", "es": "Sin perfil de pago para: {who}", "ar": "لا يوجد ملف راتب لـ: {who}"}),
    _Pattern(r"^Already in a pay run for an overlapping period: (?P<runs>.+)\. Void that run, or set allow_overlap for a deliberate off-cycle run\.$",
             {"fa": "این کارمندان از قبل در لیست حقوقی با دوره هم‌پوشان هستند: {runs}. آن لیست حقوق را باطل کنید یا برای پرداخت خارج از نوبت، هم‌پوشانی را مجاز کنید.",
              "es": "Ya está en una nómina de un periodo que se solapa: {runs}. Anula esa nómina o permite el solapamiento para un pago extraordinario.",
              "ar": "مدرج بالفعل في دورة رواتب لفترة متداخلة: {runs}. ألغِ تلك الدورة أو اسمح بالتداخل لدفعة استثنائية."}),
    _Pattern(r"^No statutory payroll rule set covers (?P<date>\S+) for this locale; add one under Payroll → Statutory rules\.$",
             {"fa": "برای تاریخ {date} در این کشور هیچ مجموعه مقررات قانونی حقوق و دستمزد تعریف نشده است؛ از «حقوق و دستمزد ← مقررات قانونی حقوق» یکی اضافه کنید.",
              "es": "Ninguna normativa de nómina cubre el {date} en este país; añade una en Nómina → Normativa legal.",
              "ar": "لا توجد مجموعة قواعد رواتب نظامية تغطي {date} في هذا البلد؛ أضف واحدة من الرواتب ← القواعد النظامية."}),
    _Pattern(r"^(?P<name>.+): no payable tracked hours in the period\.$",
             {"fa": "{name}: در این دوره ساعت قابل پرداختی ثبت نشده است.", "es": "{name}: no hay horas pagables registradas en el periodo.",
              "ar": "{name}: لا ساعات مسجلة قابلة للدفع في هذه الفترة."}),
    _Pattern(r"^That would be (?P<total>[\d.]+) hours on (?P<date>\S+) \((?P<already>[\d.]+) already logged\); a day has 24\.$",
             {"fa": "با این ثبت، ساعت‌های کار روز {date} به {total} می‌رسد ({already} ساعت از قبل ثبت شده است)؛ یک روز ۲۴ ساعت است.",
              "es": "Serían {total} horas el {date} ({already} ya registradas); un día tiene 24.",
              "ar": "سيصبح المجموع {total} ساعة في {date} ({already} مسجلة بالفعل)؛ اليوم 24 ساعة."}),
    _Pattern(r"^A (?P<status>\w+) quote can't be edited; set it back to draft first\.$",
             {"fa": "پیش‌فاکتور {status} قابل ویرایش نیست؛ ابتدا آن را به پیش‌نویس برگردانید.",
              "es": "Un presupuesto {status} no se puede editar; vuelve a ponerlo en borrador primero.",
              "ar": "لا يمكن تعديل عرض سعر {status}؛ أعده إلى مسودة أولاً."}, values={"status": _QUOTE_STATUS}),
    _Pattern(r"^Quote number '(?P<number>[^']*)' already exists\.$",
             {"fa": "شماره پیش‌فاکتور «{number}» قبلاً ثبت شده است.", "es": "Ya existe un presupuesto con el número «{number}».",
              "ar": "رقم عرض السعر «{number}» موجود بالفعل."}),
    _Pattern(r"^Invalid role: (?P<role>.+)$",
             {"fa": "نقش نامعتبر: {role}", "es": "Rol no válido: {role}", "ar": "دور غير صالح: {role}"}),
    _Pattern(r"^Reset failed: (?P<reason>.+)$",
             {"fa": "بازنشانی انجام نشد: {reason}", "es": "No se pudo restablecer: {reason}", "ar": "فشلت إعادة التعيين: {reason}"},
             nested=("reason",)),
    # phase 3: chart, posting, periods, purchase orders, cheques, equity, expenses, migration…
    _Pattern(r"^Period is closed through (?P<closed>\S+); cannot post or back-date an entry dated (?P<date>\S+)\. Reopen the period or use a later date\.$",
             {"fa": "دوره تا {closed} بسته است؛ سندی با تاریخ {date} ثبت نمی‌شود. دوره را باز کنید یا تاریخی بعد از {closed} انتخاب کنید.",
              "es": "El periodo está cerrado hasta el {closed}; no se puede registrar un asiento con fecha {date}. Reabre el periodo o usa una fecha posterior.",
              "ar": "الفترة مغلقة حتى {closed}؛ لا يمكن ترحيل قيد بتاريخ {date}. أعد فتح الفترة أو استخدم تاريخاً لاحقاً."}),
    _Pattern(r"^Transaction date (?P<date>\S+) is in the future\. Use today's date or a past date\.$",
             {"fa": "تاریخ سند {date} در آینده است. تاریخ امروز یا تاریخی در گذشته را انتخاب کنید.",
              "es": "La fecha del asiento {date} es futura. Usa la de hoy o una anterior.",
              "ar": "تاريخ القيد {date} في المستقبل. استخدم تاريخ اليوم أو تاريخاً سابقاً."}),
    _Pattern(r"^Account (?P<code>\S+) \((?P<name>.+)\) is inactive — reactivate it or pick another\.$",
             {"fa": "حساب {code} ({name}) غیرفعال است؛ آن را فعال کنید یا حساب دیگری انتخاب کنید.",
              "es": "La cuenta {code} ({name}) está inactiva: reactívala o elige otra.",
              "ar": "الحساب {code} ({name}) غير نشط — أعد تفعيله أو اختر غيره."}),
    _Pattern(r"^Attachment not found: (?P<id>.+)$",
             {"fa": "پیوست پیدا نشد: {id}", "es": "Adjunto no encontrado: {id}", "ar": "المرفق غير موجود: {id}"}),
    _Pattern(r"^Account (?P<code>\S+) is not a postable account\.$",
             {"fa": "حساب {code} قابل ثبت سند نیست.", "es": "La cuenta {code} no admite asientos.", "ar": "الحساب {code} لا يقبل الترحيل."}),
    _Pattern(r"^A child of (?P<code>\S+) needs a code that starts with it\.$",
             {"fa": "زیرحسابِ {code} باید کدی داشته باشد که با آن شروع شود.", "es": "Una subcuenta de {code} necesita un código que empiece por él.",
              "ar": "يحتاج الحساب الفرعي لـ {code} إلى رمز يبدأ به."}),
    _Pattern(r"^Code (?P<code>\S+) is given to more than one account\.$",
             {"fa": "کد {code} به بیش از یک حساب داده شده است.", "es": "El código {code} se da a más de una cuenta.",
              "ar": "الرمز {code} مُعطى لأكثر من حساب."}),
    _Pattern(r"^Account (?P<code>\S+) already exists\.$",
             {"fa": "حساب {code} قبلاً وجود دارد.", "es": "La cuenta {code} ya existe.", "ar": "الحساب {code} موجود بالفعل."}),
    _Pattern(r"^Account (?P<code>\S+) is inactive\.$",
             {"fa": "حساب {code} غیرفعال است.", "es": "La cuenta {code} está inactiva.", "ar": "الحساب {code} غير نشط."}),
    _Pattern(r"^No free class left under (?P<code>\S+)\.$",
             {"fa": "زیر ماهیت {code} جایی برای حساب تازه نمانده است.", "es": "No queda clase libre bajo {code}.",
              "ar": "لم تبقَ فئة متاحة تحت {code}."}),
    _Pattern(r"^No free code left under (?P<code>\S+)\.$",
             {"fa": "زیر {code} کد آزادی نمانده است.", "es": "No quedan códigos libres bajo {code}.", "ar": "لم يبقَ رمز متاح تحت {code}."}),
    _Pattern(r"^Parent account not found: (?P<code>.+)$",
             {"fa": "حساب والد پیدا نشد: {code}", "es": "Cuenta superior no encontrada: {code}", "ar": "الحساب الأصل غير موجود: {code}"}),
    _Pattern(r"^(?P<code>\S+) is a group — enter balances on its accounts\.$",
             {"fa": "{code} یک گروه است؛ مانده‌ها را روی حساب‌های آن وارد کنید.", "es": "{code} es un grupo: introduce los saldos en sus cuentas.",
              "ar": "{code} مجموعة — أدخل الأرصدة على حساباتها."}),
    _Pattern(r"^(?P<code>\S+) is used by automatic postings and must stay active\.$",
             {"fa": "{code} در ثبت‌های خودکار به کار می‌رود و باید فعال بماند.", "es": "{code} se usa en asientos automáticos y debe seguir activa.",
              "ar": "{code} مستخدم في الترحيلات التلقائية ويجب أن يبقى نشطاً."}),
    _Pattern(r"^(?P<code>\S+) is used by automatic postings\.$",
             {"fa": "{code} در ثبت‌های خودکار به کار می‌رود.", "es": "{code} se usa en asientos automáticos.", "ar": "{code} مستخدم في الترحيلات التلقائية."}),
    _Pattern(r"^(?P<code>\S+) still has a balance of (?P<balance>\S+) — clear it first\.$",
             {"fa": "{code} هنوز {balance} مانده دارد؛ ابتدا آن را صفر کنید.", "es": "{code} todavía tiene un saldo de {balance}: déjalo a cero primero.",
              "ar": "لا يزال لدى {code} رصيد {balance} — صفّره أولاً."}),
    _Pattern(r"^(?P<code>\S+): enter a debit or a credit, not both\.$",
             {"fa": "{code}: یا بدهکار وارد کنید یا بستانکار، نه هر دو.", "es": "{code}: introduce debe o haber, no ambos.",
              "ar": "{code}: أدخل مديناً أو دائناً، لا كليهما."}),
    _Pattern(r"^(?P<n>\d+) of its rows are already on the books against the account it had — undo them first\.$",
             {"fa": "{n} ردیف آن قبلاً با حساب قبلی در دفاتر ثبت شده است؛ ابتدا آن‌ها را برگردانید.",
              "es": "{n} de sus filas ya están en los libros contra la cuenta que tenía: deshazlas primero.",
              "ar": "{n} من صفوفه مرحّلة بالفعل على الحساب السابق — تراجع عنها أولاً."}),
    _Pattern(r"^(?P<who>.+) already has a budget for (?P<month>\S+)\.$",
             {"fa": "{who} برای {month} از قبل بودجه دارد.", "es": "{who} ya tiene un presupuesto para {month}.", "ar": "لدى {who} ميزانية لـ {month} بالفعل."}),
    _Pattern(r"^No account (?P<code>\S+) in the chart\.$",
             {"fa": "حساب {code} در کدینگ حساب‌ها نیست.", "es": "No hay ninguna cuenta {code} en el plan contable.",
              "ar": "لا يوجد حساب {code} في دليل الحسابات."}),
    _Pattern(r"^A cheque is in (?P<base>\S+); this invoice is in (?P<cur>\S*)\.$",
             {"fa": "چک به {base} است و این فاکتور به {cur}.", "es": "El cheque está en {base}; esta factura, en {cur}.",
              "ar": "الشيك بعملة {base}، وهذه الفاتورة بعملة {cur}."}),
    _Pattern(r"^A cheque with Sayad id (?P<sayad>\S+) is already recorded\.$",
             {"fa": "چکی با شناسه صیادی {sayad} قبلاً ثبت شده است.", "es": "Ya hay un cheque registrado con el identificador Sayad {sayad}.",
              "ar": "يوجد شيك مسجّل بالفعل بمعرّف صياد {sayad}."}),
    _Pattern(r"^A (?P<status>\w+) cheque cannot be deposited\.$",
             {"fa": "چک {status} را نمی‌توان به بانک واگذار کرد.", "es": "Un cheque {status} no se puede depositar.",
              "ar": "لا يمكن إيداع شيك {status}."}, values={"status": _CHEQUE_STATUS}),
    _Pattern(r"^A (?P<status>\w+) cheque cannot clear\.$",
             {"fa": "چک {status} پاس نمی‌شود.", "es": "Un cheque {status} no se puede cobrar.",
              "ar": "لا يمكن صرف شيك {status}."}, values={"status": _CHEQUE_STATUS}),
    _Pattern(r"^A (?P<status>\w+) cheque cannot bounce\.$",
             {"fa": "چک {status} برگشت نمی‌خورد.", "es": "Un cheque {status} no puede ser rechazado.",
              "ar": "لا يمكن أن يرتد شيك {status}."}, values={"status": _CHEQUE_STATUS}),
    _Pattern(r"^A (?P<status>\w+) cheque cannot be returned\.$",
             {"fa": "چک {status} را نمی‌توان عودت داد.", "es": "Un cheque {status} no se puede devolver.",
              "ar": "لا يمكن إعادة شيك {status}."}, values={"status": _CHEQUE_STATUS}),
    _Pattern(r"^A (?P<status>\w+) cheque cannot be returned\. It is at the bank: it clears or bounces\.$",
             {"fa": "چک {status} را نمی‌توان عودت داد. چک نزد بانک است؛ یا پاس می‌شود یا برگشت می‌خورد.",
              "es": "Un cheque {status} no se puede devolver. Está en el banco: se cobrará o será rechazado.",
              "ar": "لا يمكن إعادة شيك {status}. إنه لدى البنك: إما أن يُصرف أو يرتد."}, values={"status": _CHEQUE_STATUS}),
    _Pattern(r"^Expense (?P<amount>[\d,.]+) exceeds the petty cash available \((?P<available>[\d,.-]+)\)\. Top up the float first\.$",
             {"fa": "هزینه {amount} از موجودی تنخواه ({available}) بیشتر است. ابتدا تنخواه را شارژ کنید.",
              "es": "El gasto de {amount} supera el saldo de la caja chica ({available}). Repón el fondo primero.",
              "ar": "المصروف {amount} يتجاوز رصيد العهدة النقدية ({available}). اشحن العهدة أولاً."}),
    _Pattern(r"^Expense (?P<amount>[\d,.]+) exceeds the petty cash available \((?P<available>[\d,.-]+) after (?P<pending>[\d,.]+) pending\)\. Top up the float first\.$",
             {"fa": "هزینه {amount} از موجودی تنخواه ({available} پس از {pending} هزینه در انتظار) بیشتر است. ابتدا تنخواه را شارژ کنید.",
              "es": "El gasto de {amount} supera el saldo de la caja chica ({available} tras {pending} pendientes). Repón el fondo primero.",
              "ar": "المصروف {amount} يتجاوز رصيد العهدة النقدية ({available} بعد {pending} معلّقة). اشحن العهدة أولاً."}),
    _Pattern(r"^Row (?P<row>[^:\s]+): (?P<reason>.+)$",
             {"fa": "ردیف {row}: {reason}", "es": "Fila {row}: {reason}", "ar": "الصف {row}: {reason}"}, nested=("reason",)),
    _Pattern(r"^There is no account (?P<code>\S+)\. Leave the code empty to open a bank account for this bank\.$",
             {"fa": "حسابی با کد {code} وجود ندارد. کد را خالی بگذارید تا برای این بانک حساب بانکی باز شود.",
              "es": "No hay ninguna cuenta {code}. Deja el código vacío para abrir una cuenta bancaria para este banco.",
              "ar": "لا يوجد حساب {code}. اترك الرمز فارغاً لفتح حساب مصرفي لهذا البنك."}),
    _Pattern(r"^Account (?P<code>\S+) isn't a bank or cash account\. Leave the code empty to open one for this bank\.$",
             {"fa": "حساب {code} حساب بانک یا صندوق نیست. کد را خالی بگذارید تا برای این بانک حساب باز شود.",
              "es": "La cuenta {code} no es de banco ni de caja. Deja el código vacío para abrir una para este banco.",
              "ar": "الحساب {code} ليس حساب بنك أو صندوق. اترك الرمز فارغاً لفتح حساب لهذا البنك."}),
    _Pattern(r"^Password must be at least (?P<n>\d+) characters$",
             {"fa": "رمز عبور باید دست‌کم {n} نویسه باشد", "es": "La contraseña debe tener al menos {n} caracteres",
              "ar": "يجب ألا تقل كلمة المرور عن {n} أحرف"}),
    _Pattern(r"^This cheque is (?P<status>\w+)\.$",
             {"fa": "این چک {status} است.", "es": "Este cheque está {status}.", "ar": "هذا الشيك {status}."}, values={"status": _CHEQUE_STATUS}),
    _Pattern(r"^Unsupported locale '(?P<locale>[^']*)'(?:\. Supported: .+)?$",
             {"fa": "این کشور پشتیبانی نمی‌شود: {locale}", "es": "País no admitido: {locale}", "ar": "بلد غير مدعوم: {locale}"}),
    _Pattern(r"^A (?P<type>\w+) named '(?P<name>[^']*)' already exists \(id [^)]*\)\. Use it, or send allow_duplicate=true to create another one on purpose\.$",
             {"fa": "یک {type} با نام «{name}» قبلاً وجود دارد. همان را به کار ببرید.",
              "es": "Ya existe un {type} llamado «{name}». Úsalo.", "ar": "يوجد {type} باسم «{name}» بالفعل. استخدمه."},
             values={"type": _ENTITY_TYPE}),
    _Pattern(r"^'(?P<name>[^']*)' is type '(?P<type>[^']*)', not a shareholder\. Register them as a shareholder first\.$",
             {"fa": "«{name}» از نوع {type} است، نه سهامدار. ابتدا او را به‌عنوان سهامدار ثبت کنید.",
              "es": "«{name}» es de tipo {type}, no accionista. Regístralo primero como accionista.",
              "ar": "«{name}» من نوع {type} وليس مساهماً. سجّله كمساهم أولاً."}, values={"type": _ENTITY_TYPE}),
    _Pattern(r"^Total ownership would exceed 100% \((?P<pct>[^)]*)%\)\.$",
             {"fa": "مجموع مالکیت از ۱۰۰٪ بیشتر می‌شود ({pct}٪).", "es": "La propiedad total superaría el 100 % ({pct} %).",
              "ar": "ستتجاوز الملكية الإجمالية 100٪ ({pct}٪)."}),
    _Pattern(r"^(?P<name>.+) is already on the cap table\.$",
             {"fa": "{name} از قبل در جدول سهامداران است.", "es": "{name} ya está en la tabla de accionistas.", "ar": "{name} موجود بالفعل في جدول الملكية."}),
    _Pattern(r"^(?P<name>.+) is still owed (?P<amount>\S+) in declared dividends; pay them before removing the holding\.$",
             {"fa": "هنوز {amount} از سود سهام مصوب {name} پرداخت نشده است؛ پیش از حذف سهام، آن را پرداخت کنید.",
              "es": "A {name} todavía se le deben {amount} de dividendos declarados; págalos antes de quitar la participación.",
              "ar": "لا يزال {name} يستحق {amount} من الأرباح المعلنة؛ ادفعها قبل إزالة الحصة."}),
    _Pattern(r"^Claim is (?P<status>\w+); nothing to approve\.$",
             {"fa": "این درخواست {status} است؛ چیزی برای تأیید نیست.", "es": "La solicitud está {status}; no hay nada que aprobar.",
              "ar": "المطالبة {status}؛ لا يوجد ما يُعتمد."}, values={"status": _CLAIM_STATUS}),
    _Pattern(r"^Claim is (?P<status>\w+); nothing to reject\.$",
             {"fa": "این درخواست {status} است؛ چیزی برای رد نیست.", "es": "La solicitud está {status}; no hay nada que rechazar.",
              "ar": "المطالبة {status}؛ لا يوجد ما يُرفض."}, values={"status": _CLAIM_STATUS}),
    _Pattern(r"^Expense is already (?P<status>\w+)$",
             {"fa": "این هزینه قبلاً {status} است", "es": "El gasto ya está {status}", "ar": "المصروف {status} بالفعل"}, values={"status": _CLAIM_STATUS}),
    _Pattern(r"^User not found: (?P<who>.+)$",
             {"fa": "کاربر پیدا نشد: {who}", "es": "Usuario no encontrado: {who}", "ar": "المستخدم غير موجود: {who}"}),
    _Pattern(r"^Revaluation is into the base currency, (?P<cur>\w+)\.$",
             {"fa": "تسعیر به ارز پایه ({cur}) انجام می‌شود.", "es": "La revaluación es a la moneda base, {cur}.", "ar": "إعادة التقييم إلى العملة الأساسية، {cur}."}),
    _Pattern(r"^This API key lacks the '(?P<scope>[^']*)' scope\.$",
             {"fa": "این کلید API دسترسی «{scope}» را ندارد.", "es": "Esta clave API no tiene el permiso «{scope}».",
              "ar": "مفتاح API هذا لا يملك صلاحية «{scope}»."}),
    _Pattern(r"^The mail server did not accept the message: (?P<reason>.+)$",
             {"fa": "سرور ایمیل پیام را نپذیرفت: {reason}", "es": "El servidor de correo no aceptó el mensaje: {reason}",
              "ar": "لم يقبل خادم البريد الرسالة: {reason}"}),
    _Pattern(r"^File too large: (?P<name>.+)$",
             {"fa": "حجم فایل بیش از حد مجاز است: {name}", "es": "Archivo demasiado grande: {name}", "ar": "الملف كبير جداً: {name}"}),
    _Pattern(r"^No data rows found in (?P<name>.+)$",
             {"fa": "در {name} ردیف داده‌ای پیدا نشد", "es": "No hay filas de datos en {name}", "ar": "لا توجد صفوف بيانات في {name}"}),
    _Pattern(r"^Unsupported file type: (?P<name>.+)$",
             {"fa": "نوع فایل پشتیبانی نمی‌شود: {name}", "es": "Tipo de archivo no admitido: {name}", "ar": "نوع الملف غير مدعوم: {name}"}),
    _Pattern(r"^'(?P<value>[^']*)' isn't a month \(YYYY-MM\)\.$",
             {"fa": "«{value}» یک ماه نیست (\u2066YYYY-MM\u2069).", "es": "«{value}» no es un mes (AAAA-MM).",
              "ar": "«{value}» ليس شهراً (\u2066YYYY-MM\u2069)."}),
    _Pattern(r"^Account code '(?P<code>[^']*)' not found$",
             {"fa": "کد حساب «{code}» پیدا نشد", "es": "No se encontró el código de cuenta «{code}»", "ar": "رمز الحساب «{code}» غير موجود"}),
    _Pattern(r"^Invalid status '(?P<status>[^']*)'\.$",
             {"fa": "وضعیت نامعتبر: {status}", "es": "Estado no válido: {status}", "ar": "حالة غير صالحة: {status}"}),
    _Pattern(r"^Only a draft can be deleted; cancel or close a (?P<status>\w+) order\.$",
             {"fa": "فقط پیش‌نویس حذف می‌شود؛ سفارشِ {status} را لغو کنید یا ببندید.",
              "es": "Solo se puede eliminar un borrador; cancela o cierra una orden {status}.",
              "ar": "لا تُحذف إلا المسودة؛ ألغِ أو أغلق أمراً {status}."}, values={"status": _PO_STATUS}),
    _Pattern(r"^PO is (?P<status>\w+); cannot receive against it\.$",
             {"fa": "سفارش خرید {status} است؛ دریافت کالا برای آن ممکن نیست.", "es": "La orden está {status}; no se puede recibir contra ella.",
              "ar": "أمر الشراء {status}؛ لا يمكن الاستلام عليه."}, values={"status": _PO_STATUS}),
    _Pattern(r"^PO line (?P<line>\S+) not on this order\.$",
             {"fa": "ردیف {line} در این سفارش نیست.", "es": "La línea {line} no está en esta orden.", "ar": "البند {line} ليس في هذا الأمر."}),
    _Pattern(r"^Receiving (?P<qty>\S+) exceeds the outstanding ordered qty for '(?P<item>[^']*)'\.$",
             {"fa": "دریافت {qty} از مقدار باقی‌مانده سفارش برای «{item}» بیشتر است.",
              "es": "Recibir {qty} supera la cantidad pendiente pedida de «{item}».",
              "ar": "استلام {qty} يتجاوز الكمية المطلوبة المتبقية لـ «{item}»."}),
    _Pattern(r"^The books are already locked through (?P<date>\S+)\.$",
             {"fa": "دفاتر از قبل تا {date} قفل است.", "es": "Los libros ya están bloqueados hasta el {date}.", "ar": "الدفاتر مقفلة بالفعل حتى {date}."}),
    _Pattern(r"^Component not found: (?P<id>.+)$",
             {"fa": "جزء پیدا نشد: {id}", "es": "Componente no encontrado: {id}", "ar": "المكوّن غير موجود: {id}"}),
    _Pattern(r"^Another item already has barcode (?P<barcode>.+)\.$",
             {"fa": "کالای دیگری از قبل بارکد {barcode} را دارد.", "es": "Otro artículo ya tiene el código de barras {barcode}.",
              "ar": "لصنف آخر الرمز الشريطي {barcode} بالفعل."}),
    _Pattern(r"^No sheet named «(?P<name>.*)» in the file\.$",
             {"fa": "برگه‌ای به نام «{name}» در فایل نیست.", "es": "No hay ninguna hoja llamada «{name}» en el archivo.",
              "ar": "لا توجد ورقة باسم «{name}» في الملف."}),
    _Pattern(r"^Could not read the file: (?P<reason>.+)$",
             {"fa": "فایل خوانده نشد: {reason}", "es": "No se pudo leer el archivo: {reason}", "ar": "تعذّرت قراءة الملف: {reason}"},
             nested=("reason",)),
    _Pattern(r"^More than (?P<n>[\d,]+) rows — split the export by year\.$",
             {"fa": "بیش از {n} ردیف است؛ خروجی را به تفکیک سال جدا کنید.", "es": "Más de {n} filas: divide la exportación por años.",
              "ar": "أكثر من {n} صف — قسّم التصدير حسب السنة."}),
    _Pattern(r"^More than (?P<n>[\d,]+) vouchers — split the export\.$",
             {"fa": "بیش از {n} سند است؛ خروجی را تقسیم کنید.", "es": "Más de {n} asientos: divide la exportación.",
              "ar": "أكثر من {n} قيد — قسّم التصدير."}),
    _Pattern(r"^(?P<name>[^:]+): paste the full URL again \(with its key\)\.$",
             {"fa": "{name}: نشانی کامل را دوباره، همراه کلیدش، وارد کنید.", "es": "{name}: vuelve a pegar la URL completa (con su clave).",
              "ar": "{name}: الصق العنوان الكامل مرة أخرى (مع مفتاحه)."}),
    _Pattern(r"^(?P<name>[^:]+): a unit and the currency it's priced in, in capitals \(e\.g\. GOLDG → IRR\)\.$",
             {"fa": "{name}: واحد و ارزی را که قیمت به آن اعلام می‌شود با حروف بزرگ بنویسید (مثلاً GOLDG → IRR).",
              "es": "{name}: indica una unidad y la moneda en que se cotiza, en mayúsculas (p. ej. GOLDG → IRR).",
              "ar": "{name}: اكتب وحدة والعملة التي تُسعَّر بها، بأحرف كبيرة (مثلاً GOLDG → IRR)."}),
    _Pattern(r"^(?P<name>[^:]+): say where the number is \(a JSON path\)\.$",
             {"fa": "{name}: مسیر عدد در پاسخ را مشخص کنید (یک مسیر JSON).", "es": "{name}: indica dónde está el número (una ruta JSON).",
              "ar": "{name}: حدّد مكان الرقم (مسار JSON)."}),
    _Pattern(r"^(?P<name>[^:]+): the multiplier must be above zero\.$",
             {"fa": "{name}: ضریب باید بیشتر از صفر باشد.", "es": "{name}: el multiplicador debe ser mayor que cero.",
              "ar": "{name}: يجب أن يكون المُضاعِف أكبر من الصفر."}),
    # the cheque layout's checks (app/services/cheque_print.py): which setting, which box
    _Pattern(r"^(?P<what>The width|The height|The horizontal offset|The vertical offset|The font size) must be a number\.$",
             {"fa": "{what} باید عدد باشد.", "es": "{what} debe ser un número.", "ar": "يجب أن يكون {what} رقماً."},
             values={"what": _CHEQUE_SETTING}, example="The font size must be a number."),
    _Pattern(r"^(?P<what>The width|The height|The horizontal offset|The vertical offset|The font size) must be between (?P<lo>-?[\d.]+) and (?P<hi>-?[\d.]+)\.$",
             {"fa": "{what} باید بین {lo} و {hi} باشد.", "es": "{what} debe estar entre {lo} y {hi}.", "ar": "يجب أن يكون {what} بين {lo} و{hi}."},
             values={"what": _CHEQUE_SETTING}, example="The width must be between 100 and 250."),
    _Pattern(r"^The (?P<part>width|left edge|top) of (?P<box>date_words|date|payee|national_id|amount_words|amount) must be a number\.$",
             {"fa": "{part} «{box}» باید عدد باشد.", "es": "{part} «{box}» debe ser un número.", "ar": "يجب أن يكون {part} «{box}» رقماً."},
             values={"part": _CHEQUE_PART, "box": _CHEQUE_BOX}, example="The width of payee must be a number."),
    _Pattern(r"^The (?P<part>width|left edge|top) of (?P<box>date_words|date|payee|national_id|amount_words|amount) must be between (?P<lo>-?[\d.]+) and (?P<hi>-?[\d.]+)\.$",
             {"fa": "{part} «{box}» باید بین {lo} و {hi} باشد.", "es": "{part} «{box}» debe estar entre {lo} y {hi}.",
              "ar": "يجب أن يكون {part} «{box}» بين {lo} و{hi}."},
             values={"part": _CHEQUE_PART, "box": _CHEQUE_BOX}, example="The left edge of amount must be between 0 and 140."),
    _Pattern(r"^Bad model name (?P<model>.+)$",
             {"fa": "نام مدل نامعتبر است: {model}", "es": "Nombre de modelo no válido: {model}", "ar": "اسم النموذج غير صالح: {model}"}),
    _Pattern(r"^Price for (?P<name>.+) must be \[input, output\] or \[input, output, cached\], each 0–10000 USD per million tokens$",
             {"fa": "قیمت {name} باید [ورودی، خروجی] یا [ورودی، خروجی، کش‌شده] باشد، هر کدام از ۰ تا ۱۰۰۰۰ دلار برای هر میلیون توکن.",
              "es": "El precio de {name} debe ser [entrada, salida] o [entrada, salida, en caché], cada uno de 0 a 10000 USD por millón de tokens.",
              "ar": "يجب أن يكون سعر {name} [إدخال، إخراج] أو [إدخال، إخراج، مخزَّن]، كلٌّ من 0 إلى 10000 دولار لكل مليون رمز."}),
    _Pattern(r"^Reset wiped the data but re-seeding failed: (?P<reason>.+)$",
             {"fa": "داده‌ها پاک شد اما داده‌های پایه دوباره ساخته نشد: {reason}",
              "es": "Se borraron los datos, pero no se pudieron volver a crear los datos base: {reason}",
              "ar": "مُسحت البيانات لكن تعذّرت إعادة إنشاء البيانات الأساسية: {reason}"}),
    _Pattern(r"^Invalid entity name: (?P<name>.+)$",
             {"fa": "نام طرف حساب نامعتبر است: {name}", "es": "Nombre de tercero no válido: {name}", "ar": "اسم الطرف غير صالح: {name}"}),
    # payroll: "<employee>: <reason>", the reason one of the whole messages above
    _Pattern(r"^(?P<name>[^:]+): (?P<reason>(?:Hours|Gross|Hourly employees|Proration|period_end|Withholdings) .+)$",
             {"fa": "{name}: {reason}", "es": "{name}: {reason}", "ar": "{name}: {reason}"}, nested=("reason",),
             example="Sara Ahmadi: Hours cannot be negative."),
    _Pattern(r"^(?P<name>[^:]+): the feed URL must be https\.$",
             {"fa": "{name}: نشانی منبع باید https باشد.", "es": "{name}: la URL de la fuente debe ser https.",
              "ar": "{name}: يجب أن يكون عنوان المصدر https."}),
    _Pattern(r"^No transaction rows could be read from this statement\. (?P<why>.+)$",
             {"fa": "هیچ ردیف تراکنشی از این صورت‌حساب خوانده نشد. {why}", "es": "No se pudo leer ninguna fila de movimientos de este extracto. {why}",
              "ar": "تعذّرت قراءة أي صف معاملات من هذا الكشف. {why}"}, nested=("why",)),
    _Pattern(r"^This file was already imported on (?P<on>\S+) as '(?P<name>.*)'\.$",
             {"fa": "این فایل قبلاً در {on} با نام «{name}» وارد شده است.", "es": "Este archivo ya se importó el {on} como «{name}».",
              "ar": "سبق استيراد هذا الملف في {on} باسم «{name}»."}),
    _Pattern(r"^Account (?P<code>\S+) isn't a bank, cash or cheque account\.$",
             {"fa": "حساب {code} حساب بانک، صندوق یا اسناد نیست.", "es": "La cuenta {code} no es una cuenta de banco, de caja ni de cheques.",
              "ar": "الحساب {code} ليس حساب بنك أو صندوق أو شيكات."}),
    # lists a page shows as they come (retest 2, 2026-10-02, #53)
    _Pattern(r"^A (?P<status>\w+) invoice can't be sent; issue it first\.$",
             {"fa": "فاکتور {status} قابل ارسال نیست؛ ابتدا آن را صادر کنید.", "es": "Una factura {status} no se puede enviar; emítela primero.",
              "ar": "لا يمكن إرسال فاتورة {status}؛ أصدِرها أولًا."}, values={"status": _INVOICE_STATUS}),
    _Pattern(r"^A (?P<status>\w+) invoice can't be sent\.$",
             {"fa": "فاکتور {status} قابل ارسال نیست.", "es": "Una factura {status} no se puede enviar.", "ar": "لا يمكن إرسال فاتورة {status}."},
             values={"status": _INVOICE_STATUS}),
    _Pattern(r"^Only rial invoices are supported in this export \(this one is (?P<cur>[^)]*)\)\.$",
             {"fa": "در این خروجی فقط فاکتورهای ریالی پشتیبانی می‌شوند (این فاکتور {cur} است).",
              "es": "Esta exportación solo admite facturas en riales (esta es en {cur}).", "ar": "يدعم هذا التصدير الفواتير بالريال فقط (هذه بعملة {cur})."}),
    _Pattern(r"^Line (?P<n>\d+) \((?P<title>.*)\): no 13-digit goods/service id \(شناسه کالا/خدمت\) and no default set\.$",
             {"fa": "ردیف {n} ({title}): شناسه ۱۳ رقمی کالا/خدمت ندارد و پیش‌فرضی هم تعیین نشده است.",
              "es": "Línea {n} ({title}): sin identificador de bien/servicio de 13 dígitos (شناسه کالا/خدمت) ni uno predeterminado.",
              "ar": "السطر {n} ({title}): لا يوجد معرّف سلعة/خدمة من 13 رقمًا (شناسه کالا/خدمت) ولا قيمة افتراضية."}),
    _Pattern(r"^Line (?P<n>\d+) \((?P<title>.*)\): no measurement-unit code and no default set\.$",
             {"fa": "ردیف {n} ({title}): کد واحد اندازه‌گیری ندارد و پیش‌فرضی هم تعیین نشده است.",
              "es": "Línea {n} ({title}): sin código de unidad de medida ni uno predeterminado.",
              "ar": "السطر {n} ({title}): لا يوجد رمز لوحدة القياس ولا قيمة افتراضية."}),
    _Pattern(r"^Line (?P<n>\d+) \((?P<title>.*)\): quantity × unit price \((?P<a>[^)]*)\) differs from the line total \((?P<b>[^)]*)\)\.$",
             {"fa": "ردیف {n} ({title}): مقدار × قیمت واحد ({a}) با جمع ردیف ({b}) برابر نیست.",
              "es": "Línea {n} ({title}): cantidad × precio unitario ({a}) no coincide con el total de la línea ({b}).",
              "ar": "السطر {n} ({title}): الكمية × سعر الوحدة ({a}) لا تساوي مجموع السطر ({b})."}),
    _Pattern(r"^Line totals \((?P<a>[^)]*)\) do not add up to the invoice amount \((?P<b>[^)]*)\)\.$",
             {"fa": "جمع ردیف‌ها ({a}) با مبلغ فاکتور ({b}) برابر نیست.", "es": "La suma de las líneas ({a}) no coincide con el importe de la factura ({b}).",
              "ar": "مجموع السطور ({a}) لا يساوي مبلغ الفاتورة ({b})."}),
    _Pattern(r"^Duplicate tier '(?P<kind>[^']*)': (?P<file>.+)$",
             {"fa": "سطح تکراری «{kind}»: {file}", "es": "Nivel repetido «{kind}»: {file}", "ar": "مستوى مكرر «{kind}»: {file}"},
             values={"kind": _CHART_TIER}),
    _Pattern(r"^Duplicate code (?P<code>\S+) in (?P<kind>\w+) file$",
             {"fa": "کد تکراری {code} در فایل {kind}", "es": "Código repetido {code} en el archivo de {kind}", "ar": "رمز مكرر {code} في ملف {kind}"},
             values={"kind": _CHART_TIER}),
    _Pattern(r"^(?P<n>\d+) counterparties have no معین link — defaulting to client, flagged for review$",
             {"fa": "{n} طرف حساب به معین وصل نیست؛ به‌عنوان مشتری در نظر گرفته و برای بررسی علامت‌گذاری شد",
              "es": "{n} contrapartes no tienen vínculo con un معین: se toman como clientes y quedan marcadas para revisión",
              "ar": "{n} من الأطراف بلا ربط بحساب معين (معین)؛ اعتُبرت عملاء ووُضعت عليها علامة للمراجعة"}),
    _Pattern(r"^Opening balances are out of balance by (?P<d>\S+) — the difference will post to the suspense account (?P<code>\S+) \((?P<name>.*)\)$",
             {"fa": "مانده‌های افتتاحیه به اندازه {d} ناتراز است؛ اختلاف به حساب معلق {code} ({name}) ثبت می‌شود",
              "es": "Los saldos de apertura están descuadrados en {d}; la diferencia irá a la cuenta transitoria {code} ({name})",
              "ar": "الأرصدة الافتتاحية غير متوازنة بمقدار {d}؛ سيُرحّل الفرق إلى الحساب المعلّق {code} ({name})"}),
    _Pattern(r"^Code (?P<code>\S+) is the account of the bank «(?P<bank>.*)» — the file's «(?P<title>.*)» is left out of the chart, and the accounts under it go under the level above$",
             {"fa": "کد {code} حساب بانک «{bank}» است؛ سرفصل «{title}» در فایل وارد کدینگ نمی‌شود و حساب‌های زیر آن به سطح بالاتر منتقل می‌شوند",
              "es": "El código {code} es la cuenta del banco «{bank}»: «{title}» del archivo queda fuera del plan de cuentas y las cuentas que cuelgan de ella pasan al nivel superior",
              "ar": "الرمز {code} هو حساب البنك «{bank}»؛ لا يدخل «{title}» من الملف في دليل الحسابات، وتنتقل الحسابات التي تحته إلى المستوى الأعلى"}),
    _Pattern(r"^The books already hold opening balances of (?P<old>\S+) dated (?P<date>\S+); this file's are (?P<new>\S+)\. Unless you choose to replace them, they stay as they are and only the chart and contacts are imported$",
             {"fa": "در دفاتر از قبل مانده‌های افتتاحیه‌ای به جمع {old} با تاریخ {date} ثبت شده است؛ جمع این فایل {new} است. اگر جایگزینی را انتخاب نکنید، همین مانده‌ها دست‌نخورده می‌مانند و فقط کدینگ و اشخاص وارد می‌شوند",
              "es": "Los libros ya tienen saldos de apertura de {old} con fecha {date}; los de este archivo suman {new}. Si no eliges reemplazarlos, se quedan como están y solo se importan el plan de cuentas y los contactos",
              "ar": "في الدفاتر أرصدة افتتاحية مجموعها {old} بتاريخ {date}؛ ومجموع هذا الملف {new}. ما لم تختر استبدالها تبقى كما هي، ولا يُستورد إلا دليل الحسابات وجهات الاتصال"}),
    _Pattern(r"^Voucher (?P<v>\S+): could not determine date \(day code: (?P<c>[^)]*)\)$",
             {"fa": "سند {v}: تاریخ مشخص نشد (کد روز: {c})", "es": "Asiento {v}: no se pudo determinar la fecha (código de día: {c})",
              "ar": "القيد {v}: تعذّر تحديد التاريخ (رمز اليوم: {c})"}),
    _Pattern(r"^Voucher (?P<v>\S+): unbalanced \(debit=(?P<d>[^,]*), credit=(?P<c>[^)]*)\)$",
             {"fa": "سند {v}: تراز نیست (بدهکار {d}، بستانکار {c})", "es": "Asiento {v}: descuadrado (debe {d}, haber {c})",
              "ar": "القيد {v}: غير متوازن (مدين {d}، دائن {c})"}),
    _Pattern(r"^Voucher (?P<v>\S+): unbalanced once each line is rounded to (?P<cur>\S+) \(debit=(?P<d>[^,]*), credit=(?P<c>[^)]*)\)$",
             {"fa": "سند {v}: با گرد کردن هر ردیف به {cur} تراز نیست (بدهکار {d}، بستانکار {c})",
              "es": "Asiento {v}: descuadrado al redondear cada línea a {cur} (debe {d}, haber {c})",
              "ar": "القيد {v}: غير متوازن بعد تقريب كل سطر إلى {cur} (مدين {d}، دائن {c})"}),
    # a recognised invoice: what its entry was made from stays (review 2026-11-16)
    _Pattern(r"^This invoice is already in the books, so its (?P<f>.+) can't change here\. Record a payment or a "
             r"credit note, or void it and issue a new one\.$",
             {"fa": "این فاکتور در دفاتر ثبت شده است، پس {f} آن اینجا تغییر نمی‌کند. پرداخت یا برگ بستانکار ثبت کنید، "
                    "یا آن را باطل کنید و فاکتور تازه‌ای صادر کنید.",
              "es": "Esta factura ya está en los libros, así que su {f} no puede cambiar aquí. Registra un pago o una nota "
                    "de crédito, o anúlala y emite una nueva.",
              "ar": "هذه الفاتورة مسجّلة في الدفاتر، فلا يتغيّر {f} هنا. سجّل دفعة أو إشعارًا دائنًا، أو ألغِها وأصدر فاتورة جديدة."}),
    _Pattern(r"^Voucher (?P<v>[^,]+), row (?P<r>\S+): no account mapping for \[(?P<path>.*)\]$",
             {"fa": "سند {v}، ردیف {r}: برای [{path}] حسابی معادل‌سازی نشده است", "es": "Asiento {v}, fila {r}: sin cuenta asignada para [{path}]",
              "ar": "القيد {v}، الصف {r}: لا يوجد حساب مقابل لـ [{path}]"}),
    _Pattern(r"^(?P<code>\S+): (?P<n>\d+) (?P<fc>[A-Z]{3}) entr(?:y has|ies have) no rate yet — add a (?P<fc2>[A-Z]{3})→(?P<base>[A-Z]{3}) rate for (?:its|their) date first$",
             {"fa": "{code}: {n} ردیف {fc} هنوز نرخ ندارد؛ ابتدا برای تاریخش نرخ {fc2}→{base} را وارد کنید",
              "es": "{code}: {n} movimiento(s) en {fc} aún sin tipo de cambio; añade primero un tipo {fc2}→{base} para su fecha",
              "ar": "{code}: {n} من قيود {fc} بلا سعر صرف بعد؛ أضف أولًا سعر {fc2}→{base} لتاريخها"},
             example="1210: 2 USD entries have no rate yet — add a USD→IRR rate for their date first"),
    _Pattern(r"^Missing rate (?P<fc>\S+)->(?P<base>\S+) on/before (?P<on>\S+) for account (?P<code>\S+)$",
             {"fa": "نرخ {fc}→{base} تا تاریخ {on} برای حساب {code} موجود نیست", "es": "Falta el tipo {fc}->{base} en o antes del {on} para la cuenta {code}",
              "ar": "لا يوجد سعر {fc}->{base} في {on} أو قبله للحساب {code}"}),
    _Pattern(r"^(?P<name>.+): no bank account on file — add their bank details on the entity so payslips show the destination\.$",
             {"fa": "{name}: حساب بانکی ثبت نشده است؛ مشخصات بانکی را در پروندهٔ کارمند وارد کنید تا حساب مقصد در فیش حقوقی نمایش داده شود.",
              "es": "{name}: no hay cuenta bancaria registrada; añade sus datos bancarios en la ficha para que la nómina muestre el destino.",
              "ar": "{name}: لا يوجد حساب بنكي مسجّل؛ أضف بياناته البنكية في ملفه ليظهر الحساب في قسيمة الراتب."}),
    _Pattern(r"^(?P<unit>[^:]+): nothing at (?P<path>.+)$",
             {"fa": "{unit}: در مسیر {path} چیزی نیست", "es": "{unit}: no hay nada en {path}", "ar": "{unit}: لا شيء في {path}"}),
    _Pattern(r"^Asset concentration: (?P<name>.*) \((?P<code>[^)]*)\) represents (?P<pct>\S+) of total assets\.$",
             {"fa": "تمرکز دارایی: {name} ({code}) {pct} از کل دارایی‌هاست.", "es": "Concentración de activos: {name} ({code}) representa el {pct} del total de activos.",
              "ar": "تركّز الأصول: {name} ({code}) يمثّل {pct} من إجمالي الأصول."}),
    _Pattern(r"^Low liquidity: current ratio is (?P<r>\S+) \(below 1\.0\)\.$",
             {"fa": "نقدشوندگی پایین: نسبت جاری {r} است (کمتر از ۱).", "es": "Liquidez baja: la razón corriente es {r} (por debajo de 1,0).",
              "ar": "سيولة منخفضة: النسبة الجارية {r} (أقل من 1.0)."}),
    _Pattern(r"^High leverage: debt-to-equity ratio is (?P<r>\S+)\.$",
             {"fa": "اهرم مالی بالا: نسبت بدهی به حقوق مالکانه {r} است.", "es": "Apalancamiento alto: la razón deuda/patrimonio es {r}.",
              "ar": "رافعة مالية مرتفعة: نسبة الدين إلى حقوق الملكية {r}."}),
    _Pattern(r"^Net loss: margin is (?P<m>\S+)%\.$",
             {"fa": "زیان خالص: حاشیه سود خالص {m}٪ است.", "es": "Pérdida neta: el margen es {m} %.", "ar": "خسارة صافية: الهامش {m}٪."}),
    _Pattern(r"^Low gross margin at (?P<m>\S+)%\.$",
             {"fa": "حاشیه سود ناخالص پایین: {m}٪.", "es": "Margen bruto bajo: {m} %.", "ar": "هامش ربح إجمالي منخفض: {m}٪."}),
    _Pattern(r"^Net cash decreased by (?P<n>\S+)\.$",
             {"fa": "وجه نقد خالص {n} کاهش یافت.", "es": "El efectivo neto disminuyó en {n}.", "ar": "انخفض صافي النقد بمقدار {n}."}),
    # a VAT rate or treatment the company's country doesn't have (#1)
    _Pattern(r"^VAT rate (?P<rate>\S+)% isn't valid in (?P<juris>the UK|Iran|Oman|the UAE) on the invoice date\. Valid rates \(%\): (?P<valid>[0-9., ]+)\.$",
             {"fa": "نرخ مالیات بر ارزش افزوده {rate}٪ در تاریخ فاکتور در {juris} معتبر نیست. نرخ‌های معتبر (٪): {valid}.",
              "es": "El tipo de IVA del {rate} % no es válido en {juris} en la fecha de la factura. Tipos válidos (%): {valid}.",
              "ar": "نسبة ضريبة القيمة المضافة {rate}٪ غير صالحة في {juris} في تاريخ الفاتورة. النسب الصالحة (٪): {valid}."},
             values={"juris": _VAT_COUNTRY},
             example="VAT rate 15% isn't valid in the UK on the invoice date. Valid rates (%): 20, 5, 0."),
    _Pattern(r"^(?P<treatment>The standard rate|Zero rating|Exemption|Reverse charge) doesn't apply in (?P<juris>the UK|Iran|Oman|the UAE)\.$",
             {"fa": "رفتار مالیاتی «{treatment}» در {juris} کاربرد ندارد.",
              "es": "El tratamiento de IVA «{treatment}» no se aplica en {juris}.",
              "ar": "المعاملة الضريبية «{treatment}» لا تنطبق في {juris}."},
             values={"juris": _VAT_COUNTRY, "treatment": _VAT_TREATMENT},
             example="Reverse charge doesn't apply in Iran."),
    # an Omani company bills Oman's codes only, each while in force (#124)
    _Pattern(r"^Tax code (?P<code>\S+) doesn't belong to (?P<juris>the UK|Iran|Oman|the UAE)\.$",
             {"fa": "کد مالیاتی {code} متعلق به {juris} نیست.",
              "es": "El código de impuesto {code} no pertenece a {juris}.",
              "ar": "رمز الضريبة {code} لا يخص {juris}."},
             values={"juris": _VAT_COUNTRY},
             example="Tax code UK_VAT_ZERO doesn't belong to Oman."),
    _Pattern(r"^Tax code (?P<code>\S+) isn't in force in (?P<juris>the UK|Iran|Oman|the UAE) on the invoice date\.$",
             {"fa": "کد مالیاتی {code} در تاریخ فاکتور در {juris} اجرایی نیست.",
              "es": "El código de impuesto {code} no está en vigor en {juris} en la fecha de la factura.",
              "ar": "رمز الضريبة {code} غير سارٍ في {juris} في تاريخ الفاتورة."},
             values={"juris": _VAT_COUNTRY},
             example="Tax code OM_VAT_ZERO_FOOD_2026 isn't in force in Oman on the invoice date."),
    _Pattern(r"^The VAT number must be OM followed by 10 digits, e\.g\. (?P<eg>OM[0-9]{10})\.$",
             {"fa": "شماره مالیات بر ارزش افزوده باید OM و پس از آن ۱۰ رقم باشد، مانند {eg}.",
              "es": "El número de IVA debe ser OM seguido de 10 dígitos, p. ej. {eg}.",
              "ar": "يجب أن يكون الرقم الضريبي OM متبوعًا بـ 10 أرقام، مثل {eg}."},
             example="The VAT number must be OM followed by 10 digits, e.g. OM1100000300."),
    # an Emirati company's and its parties' TRN (#141)
    _Pattern(r"^The VAT number must be a 15-digit TRN, e\.g\. (?P<number>[0-9]{15})\.$",
             {"fa": "شماره مالیات بر ارزش افزوده باید یک TRN پانزده‌رقمی باشد، مانند {number}.",
              "es": "El número de IVA debe ser un TRN de 15 dígitos, p. ej. {number}.",
              "ar": "يجب أن يكون الرقم الضريبي رقم تسجيل ضريبي (TRN) من 15 رقمًا، مثل {number}."},
             example="The VAT number must be a 15-digit TRN, e.g. 100123456700003."),
]


_ISO_DATE = re.compile(r"\b([0-9]{4})-([0-9]{2})-([0-9]{2})\b")


def has_date(detail) -> bool:
    return isinstance(detail, str) and bool(_ISO_DATE.search(detail))


def _jalali_dates(text: str, *, persian: bool = False) -> str:
    """Every ISO date in ``text`` as the Jalali calendar writes it (1405/06/31);
    ``persian``: in Persian digits (۱۴۰۵/۰۶/۳۱)."""
    from datetime import date

    from app.core.money import persian_figures
    from app.utils.jalali import format_jalali

    def one(m):
        try:
            said = format_jalali(date(int(m.group(1)), int(m.group(2)), int(m.group(3))))
        except ValueError:
            said = m.group(0)
        return persian_figures(said) if persian else said
    return _ISO_DATE.sub(one, text)


def _translated(detail: str, lang: str) -> str | None:
    """``detail`` said in ``lang``, or None when nothing translates it."""
    if lang not in LANGS or not isinstance(detail, str):
        return None
    hit = EXACT.get(detail)
    if hit:
        return hit[lang]
    for p in PATTERNS:
        m = p.regex.match(detail)
        if m:
            return p.render(m, lang)
    return None


def localize_detail(detail, lang: str, *, jalali: bool = False):
    """``detail`` in ``lang`` when there is a translation; anything else as it was.
    ``jalali``: the company shows the Jalali calendar, so a date in the message
    is written that way too ("the period is closed through 2026-09-22" read
    Gregorian in a Jalali company: deep browser test, 2026-10-02, finding #31).
    A Persian sentence writes its dates in Persian digits, either calendar
    («دوره تا 1405/06/31 بسته است»: Persian copy review, 2026-10-31)."""
    if not isinstance(detail, str):
        return detail
    said = _translated(detail, lang)
    if detail in EXACT:      # a date in it shows how to type one: «۱۴۰۵/۰۷/۱۸ یا 1405/07/18» in a Jalali company
        return said or detail
    if said is None:
        return _jalali_dates(detail) if jalali else detail
    if lang == "fa":
        from app.core.money import persian_figures
        return _jalali_dates(said, persian=True) if jalali else _ISO_DATE.sub(lambda m: persian_figures(m.group(0)), said)
    return _jalali_dates(said) if jalali else said


# A page shows these lists as they come: an invoice's Moadian problems, a bank
# SMS it couldn't read, a statement's analysis, an import's errors (they reached
# Persian pages in English — retest 2, 2026-10-02, #53).
SHOWN_LISTS = ("problems", "warnings", "errors")


def say_all(items, lang: str, *, jalali: bool = False) -> list:
    """Each message of a list in ``lang``; anything not a message as it is."""
    return [localize_detail(x, lang, jalali=jalali) for x in (items or [])]


def localize_lists(value, lang: str, *, jalali: bool = False):
    """``value`` with every ``problems`` / ``warnings`` / ``errors`` list in it
    said in ``lang``, however deep (an export's skipped invoices carry their
    own problems); everything else as it is."""
    if lang == "en" and not jalali:
        return value
    if isinstance(value, dict):
        return {k: (say_all(v, lang, jalali=jalali) if k in SHOWN_LISTS and isinstance(v, list)
                    else localize_lists(v, lang, jalali=jalali)) for k, v in value.items()}
    if isinstance(value, list):
        return [localize_lists(v, lang, jalali=jalali) for v in value]
    return value


def said(value, request, db=None):
    """A response with its shown lists in the request's language (a dict, a
    Pydantic model or a plain list of messages); with ``db``, a date in them is
    written in the company's calendar."""
    lang = request_language(request.headers) if request is not None else "en"
    jalali = False
    if db is not None and _ISO_DATE.search(str(value.model_dump() if hasattr(value, "model_dump") else value)):
        try:
            from app.services.locale_service import get_display_calendar
            jalali = get_display_calendar(db) == "jalali"
        except Exception:  # noqa: BLE001 — a message never fails over the calendar
            jalali = False
    if lang == "en" and not jalali:
        return value
    if hasattr(value, "model_dump"):
        return type(value).model_validate(localize_lists(value.model_dump(), lang, jalali=jalali))
    if isinstance(value, list):
        return say_all(value, lang, jalali=jalali)
    return localize_lists(value, lang, jalali=jalali)


def request_language(headers: Mapping[str, str]) -> str:
    """The page's language (X-UI-Language), else the browser's best supported one, else English."""
    ui = (headers.get("x-ui-language") or "").strip().lower()
    if ui in LANGS or ui == "en":
        return ui
    for part in (headers.get("accept-language") or "").split(","):
        tag = part.split(";")[0].strip().lower().split("-")[0]
        if tag in LANGS or tag == "en":
            return tag
    return "en"
