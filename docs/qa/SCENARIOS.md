# Browser QA scenarios (living document)

The scenarios a full browser test walks through, each with its steps and the
result it expects. **Every feature or fix PR adds or updates the scenarios it
touches**, in the section where they belong, so the next run tests it too.
Results of each run go in `runs/<date>/` next to this file: `RESULTS.md` (one
line per scenario) and `FINDINGS.md` (what was wrong, by severity, with the PR
that fixed it).

The release-wide checklist for a production QA pass is `docs/QA_PLAN.md`;
this file is the browser-driven set, with fake data, run on a local
throwaway server.

**Where.** A throwaway local server (a scratch database, never a real one)
running the code under test. Fake data only. AI keys and SMTP are blanked, so
AI and mail take their "not configured" paths. Passwords are generated for
the run and never printed.

**How.** Every scenario is driven through the browser (Playwright/Chromium).
The API is used only to read results back or to make setup data that isn't
under test. Each step takes a screenshot. A scenario passes only if every
expected result holds, and failures are recorded with their evidence. UI/UX
findings are logged separately, by severity.

**Running it.** The Playwright scripts for these scenarios are in `scripts/qa/` (see its README): `sh scripts/qa/qa_all.sh` builds the throwaway server and runs every group.

**Adding a scenario.** Give it the next ID in its section (C23, D9, …), write
the steps as a user would do them and the expected result as something a
screenshot or a read-back can prove. Note the PR in brackets when a scenario
is new or changed, e.g. "[#259]". Keep the expected result in the user's
terms: what they see, in their language and calendar.

## Fake data

| Tenant | Kind / locale / currency / calendar | UI language | Users |
|---|---|---|---|
| **بازرگانی آرمان** (Arman Trading), Tehran | business / `ir` / IRR / Jalali | Persian | owner `arman_owner`, accountant `arman_acc`, CFO `arman_cfo`, manager `arman_mgr`, employee `arman_emp`, viewer `arman_view` |
| **Thames Studio Ltd**, London | business / `uk` / GBP / Gregorian | English, with Spanish and Arabic spot checks | owner `thames_owner`, accountant `thames_acc` |
| **خانواده سارا** (Sara's household) | personal / `ir` / IRR / Jalali | Persian | personal user `sara` |

**Arman's data**
- Clients: شرکت پارس‌افزار, فروشگاه مهرگان, کافه نارنج (one written with Arabic ي/ك).
- Suppliers: پخش البرز, چاپ سپهر.
- Bank: بانک ملت, current account 1110-01.
- Employees: علی رضایی (monthly), مریم کاظمی (hourly).
- Shareholders: 60% / 40%.
- Products: کاغذ A4 (box), کارتریج (each), خدمات طراحی (hour).
- Amounts: tens of millions of rials. Some are typed with Persian digits and the ٬ separator.

**Thames's data**
- Clients: Brightside Ltd, Ocean & Co.
- Supplier: Paperworks.
- Invoices: VAT 20% and 0%. One bill in USD.

---

## A. Platform and onboarding

| ID | Scenario | Steps | Expected |
|---|---|---|---|
| A1 | Super-admin creates the three tenants | Sign in as super-admin → Companies → create Arman (ir, IRR, business), Thames (uk, GBP), Sara (personal) with their owners | All three listed with locale, currency and kind; each owner can sign in; no English labels in Persian; validation in the user's language; the list names each region (not uk/ir), has a column for the kind (business/personal), shows a logo only where one was uploaded (no 404s), and its AI header reads «هوش مصنوعی (۲۴ ساعت گذشته)» [#271] |
| A2 | First sign-in of a Persian owner | `arman_owner` signs in on a Persian browser | UI in Persian, right-to-left, Jalali calendar on by default; lands on the dashboard; the "what's new" tour (if shown) closes cleanly; no console errors; an owner the super-admin created for an `ir` company starts in Persian, a `uk` one in English [#264] |
| A3 | Company profile | Settings → profile: legal name, national ID, economic code, address and phone (Persian digits), logo PNG, signature PNG | Saved; logo shown in the sidebar and on documents; digits stored as 0–9; a wrong file type is refused in Persian |
| A4 | Team | Settings → users: add accountant, CFO, manager, employee and viewer | Each signs in and lands on their role's home; the nav shows exactly that role's pages (PAGE_ROLES); an invalid username or a weak password is refused in Persian, for each of the four password rules [#261] |
| A5 | Tenant isolation | A Thames user reads Arman data by URL and API ids | 404 or empty everywhere; never Arman's data |
| A6 | Sign-in errors and sign-out | Wrong password, then right; sign out; back button | Persian error; no account enumeration; after sign-out the app is unreachable without signing in again; on a device that never chose a language, the page follows the browser (Persian browser → Persian page and errors; an unsupported language → English); a language picked earlier still wins [#264] |
| A7 | Wiping the books [#259] | Parties page: no reset button. Settings → wipe (demo or empty): type a wrong name, then the company's name | Only the owner sees it, in Settings; a wrong name sends nothing and says «چیزی پاک نشد»; the right name wipes and the company keeps its own chart (a UK company gets the UK chart) |

## B. Master data (Arman, Persian)

| ID | Scenario | Steps | Expected |
|---|---|---|---|
| B1 | Chart of accounts | Add 1110-01 «بانک ملت جاری» under 1110, rename it, try to delete a used account, deactivate an unused one | Tree updates; the code is suggested from its parent; deleting a used account is refused with the reason; inactive accounts leave the pickers; each row keeps «زیرحساب» and puts rename, retire and delete under «⋯» [#277] |
| B2 | Opening balances | Enter cash 500,000,000; bank 1,200,000,000; capital 1,700,000,000 on the opening date (Jalali) | An unbalanced entry is refused; the balanced one posts; the trial balance shows them |
| B3 | Parties | Add 3 clients, 2 suppliers, a bank, 2 employees and 2 shareholders (codes and phones in Persian digits); edit one; delete an unused one | Lists show each type in Persian; search for «كافه» finds «کافه نارنج»; a duplicate name warns; Edit/Delete work; the bank's own account is named «حساب بانکی بانک ملت» [#262]; a code typed «۱۰۱» is stored and found as 101 [#263]; for a bank the code field says it is the bank's ledger account; a typed code that isn't a cash or bank account is refused in Persian (not replaced), a bank sub-account is taken, and an empty code opens one [#276] |
| B4 | Products and stock | 3 products with SKU, unit and price; opening stock (IN) for 2 items; a barcode | Products page and inventory balance agree; valuation report in Persian; tables styled; a barcode or SKU typed in Persian digits is stored in 0–9 and a scan (0–9) finds the item [#263] |

## C. Daily bookkeeping

| ID | Scenario | Steps | Expected |
|---|---|---|---|
| C1 | Manual voucher | Pick the date from the Jalali grid; rent 45,000,000 Dr 6xxx / Cr 1110-01 with a description; attach a receipt image; save | Unbalanced → Persian message; the save confirmation is Persian, with the Jalali date, each account's code and name, and amounts in the company's currency [#261]; balanced → "voucher saved"; it appears in the ledger with its Jalali date and attachment; an account code typed «۶۱۱۲» posts to 6112 and the confirmation names it [#263] |
| C2 | Voucher edit / delete | Link client and bank, edit the amount, then delete | Ledger and balances follow; the audit trail records each step in Persian; each row's details read as words and dates («۱۴۰۵/۰۷/۲۱ · X-875 · هزینهٔ هفته»), never JSON with its Persian escaped (deep test 2026-10-20) |
| C3 | Sales invoice | Itemised, 2 lines, VAT, Jalali issue and due dates, client on «Net 30»; also in the evening, Tehran time [#258] | Due = issue + 30 on the user's own calendar day; the party list reads «name — مشتری» [#261]; totals right; it posts; Persian PDF (Jalali, Persian digits, amount in words); the tax-code list offers only Iran's codes (no UK_VAT_…) and the rate form suggests IR_VAT_STANDARD [#266]; the form's totals read like the list (0–9, the currency's own form: «£3,600»), the tax code and treatment fit their columns [#273]; an invoice dated from 1403/01/01 charges VAT at 10% (one dated before at 9%), and the rate list shows 9% closed on 1402/12/29 and 10% from 1403/01/01 [#279] |
| C4 | Payments on it | Record a partial payment (typed «۲۰٬۰۰۰٬۰۰۰»), then the rest | Partially paid → paid, shown in Persian in the list (kind and status) [#261]; AR aging and the client's statement agree |
| C5 | Purchase bill and payment | Bill from پخش البرز, pay it | AP up then down; the supplier's statement agrees |
| C6 | Quote → invoice | Quote, mark sent and accepted, convert | The invoice carries the quote's lines; the quote shows "converted" |
| C7 | Credit note and void | Credit note on C3; void another invoice | Postings reversed; statuses in Persian; each invoice row keeps payment, edit and PDF on the row and the rest under «⋯» (one line, the number unbroken); the menu opens on screen even for the last row of a long list, follows the page as it scrolls, its actions work and Escape closes it [#277]; a credit note on an unpaid invoice leaves it «صادرشده» with the credited amount shown (not «پرداخت جزئی»: nothing was paid); a void invoice can't be credited [#280] |
| C8 | Recurring invoice | Monthly, Jalali calendar, auto-issue | Next date is Jalali; run due → invoice issued once, not twice |
| C9 | Cheques | Received cheque (Sayad ID) → deposit → clear; issued cheque → print preview; one bounces | Each step posts its entry; a bounced cheque is not settled; every refusal in Persian: a duplicate Sayad ID, depositing an issued cheque, returning one at the bank [#261]; cheque layout errors in Persian |
| C10 | Instalments | Loan of 12 instalments | Schedule with Jalali dates; the reminder appears in the bell |
| C11 | Recurring payment rule | Monthly rent, auto-post, run due | One voucher; next run date moves forward; the bank list offers every bank account: the banks' own accounts, the chart's bank account and the ones opened under it (111001), not a retired one [#269] |
| C12 | Bank statement import | Upload a 15-row CSV → map columns → categorise → approve; re-upload it | Rows posted; the list shows the status in Persian and the type in capitals; a row that can't post says why in Persian ("ردیف ۳: …"), and so does the summary after approving [#261]; reconciliation matches the existing rent voucher; the re-upload is flagged as a duplicate; after an upload its rows open at once, titled in the user's words («بانک ملت — file.csv (2 ردیف)»; no "Unknown" when no bank is named) [#274] |
| C13 | Bank SMS | Paste 3 Persian SMS from Mellat | Parsed amount, date, type; posted or proposed |
| C14 | Petty cash | Float for علی; deposit «۵۰۰٬۰۰۰٬۰۰۰»; علی records an expense with a receipt; manager approves | Balance follows; app dialogs only; amounts in IRR; an expense over the float is refused in Persian [#261] |
| C15 | Expenses and mileage | Employee files a mileage claim → manager approves → reimbursed | Statuses in Persian; posting on approval and on reimbursement |
| C16 | Time | Project, rate, 3 billable entries → ready to invoice → invoice | The time is invoiced once; the preview range is Jalali |
| C17 | Purchase order | PO of 2 lines → partial receipt → bill → 3-way match | The order date defaults to today; a short receipt is flagged |
| C18 | Payroll | Profiles for علی (monthly) and مریم (hourly), 1405 rules; run Mehr → review → post → pay; payslip | Net = gross − withholdings; posting balanced; payslip in Persian |
| C19 | Fixed assets | Laptop and van; month-end depreciation; dispose of the laptop | Book value falls; disposal posts gain or loss |
| C20 | Equity | Cap table 60/40; contribution; declare and pay a dividend | Cap table 100%; the hint names IRR; statements show the movements |
| C21 | Budgets | Budgets for 3 expense accounts in Jalali months; overspend one | The alert fires; budget vs actual right; the category field suggests the chart's expense accounts, and a category given as a code reads with its account's name («6112 — سایر هزینه‌های عملیاتی») [#274]; a budget set by code counts that account's spending, and a group code («61») its sub-accounts' too — it read 0 spent, and its overspend alert never fired [#282] |
| C22 | Multi-currency | USD rate; a USD bill; revaluation preview | Base values in IRR; realised gain or loss on payment |
| C23 | Credit note on a paid invoice, and the customer's credit [#280] | Pay invoice X (1,000,000 + 10% VAT = 1,100,000) in full; credit 550,000 of it for a return and choose «keep as credit»; issue invoice Y to the same client and record a payment on it, using the credit; credit another paid invoice and choose «refund now»; credit a whole unpaid invoice; try to credit more than is left | The credit note is allowed on a paid invoice and reverses its VAT share: sales returns 500,000 and VAT 50,000 debited, the customer's credit 550,000 credited; X stays «پرداخت‌شده» and shows the customer's credit of 550,000; Y's payment offers the credit and settles from it with no bank line; «refund now» pays the credit back from the bank (customer credit debited, bank credited); a wholly credited unpaid invoice reads «برگشت‌شده»; more than is left to credit is refused in Persian; the VAT return and TTMS see each credit note once |

## D. Reports, control and compliance

| ID | Scenario | Steps | Expected |
|---|---|---|---|
| D1 | Ledger search | Filter by Jalali range, account, party; text search with Arabic letterforms | Results right; totals right; export works |
| D2 | Financial statements | Trial balance, balance sheet, P&L, cash flow (Iranian formats); PDF and XLSX | TB balances; A = L + E; P&L agrees with the vouchers; preview columns (turnover, balance) and every date in a preview (the general journal's too) in Persian and Jalali [#261]; Persian documents; a trial balance (or general ledger) asked with only an end date takes every posting up to it [#265] |
| D3 | Dashboard and manager reports | Dashboard KPIs and charts; sales by product and client; aging; inventory | Figures agree with C1–C22; charts labelled in Persian; Jalali months; the owner pack is a readable list (not monospace text) dated in the company's calendar [#267] |
| D4 | CEO / CFO | Both pages; then a company that has recorded expenses but no bank or cash balance yet | KPIs, grade, runway; nothing English. With no cash recorded the alert says so and suggests the opening balance — it said «overdrawn» at exactly zero; below zero it still says overdrawn [#294] |
| D5 | Audit | Trail plus full audit | Every action of the run is in the trail; findings in Persian |
| D6 | Period lock | Lock through the end of Shahrivar; try a back-dated voucher | Refused, in Persian, naming the lock date; both dates in the refusal and the lock status itself («قفل تا 1405/06/31») are Jalali, in Persian and in English; a Gregorian company's stay Gregorian [#267] |
| D7 | Tax | TTMS season export; Moadian export of C3 | Files download; amounts agree with the invoices |
| D8 | Forecast and insights | 13-week forecast plus a what-if; insights after a duplicate payment | Forecast weeks in Jalali; the duplicate is flagged; on the dashboard each week's date stays on one line (it broke as «2026-09-» / «28») [#272]; every date an insight names (a weekend round amount, a new supplier's first payment, an outlier, the last statement, a missed recurring entry) is in the company's calendar — it said «on 2026-10-03» in a Jalali company [#284] |
| D9 | The books' language [#262] | After C1–C22, open the general journal, an account's ledger and a party's statement; then do the same in Thames | Every description the app wrote itself (invoice, payment, bill, credit note, void, opening balance, equity, payroll, mileage, time billing, depreciation, petty cash, recurring, FX, fees, statement rows) reads in Persian in Arman, with Jalali dates inside the text; in Thames the same entries read in English; nothing already posted is rewritten |
| D10 | Dashboard tabs [#36] | Open the dashboard as the owner of Arman, in Persian then English, on a laptop and a phone; go through each tab with the mouse, then with ←/→ on the tab bar; reload; record a payment and come back | At the top, always: the KPIs, smart alerts and what changed. Under them four tabs — Cash (13-week forecast, details and what-if), Receivables & payables (AR and AP aging), Spending & profit (expense by category, spend by vendor, profitability by client, budget vs actual), Books (books health and the month-end checklist, the owner pack, missing references, exports and alerts) — one open at a time, so the page is no longer 4,400 px; the tab bar is a real tablist (arrow keys, Home/End, aria-selected, focus ring) and scrolls sideways on a phone without the page scrolling; the open tab is kept after a reload; the budgets and missing references load only when their tab opens, and again when it is next opened after a change; everything in Persian and RTL, nothing English |
| D11 | The bell in the company's calendar [#292] | In Arman (Jalali): an overdue invoice, a Moadian deadline, a payday, a recurring rule and a reminder coming due; open the bell in Persian and English, and receive the same alerts as push notifications | Every date reads as the company writes it («1405/06/17»), in both languages and in the push. It said «2026-09-08» while every page beside it was Jalali. Thames (Gregorian) keeps 2026-09-08 |
| D12 | A part-paid invoice stays overdue [#293] | A sale of 11,000,000 due 10 days ago; the customer pays 4,000,000; a bill due next week, half paid; a third invoice credited down to nothing | The sale stays in the bell as overdue and says 7,000,000 is still open; the bill shows as due soon; the credited one leaves the bell. A part payment used to take the overdue alert away, although the e-mail reminders kept going |
| D13 | A new company's first look [#296] | A new UK company (GBP) with nothing booked yet opens the dashboard, Manager reports and CEO Mode, in Persian and English | Every figure is in GBP: the dashboard said «0 IRR» until the first entry. Each chart with no figures says «هنوز داده‌ای وجود ندارد.» / "No data yet." in the middle of its box; they were blank boxes that looked broken. A chart with any figure draws as before |
| D14 | A report that doesn't load says so [#299] | Open CEO Mode and CFO Mode while their report fails: the server refuses it, or sends something unreadable | An error alert in the page's language (the server's own message when it gave one); the page used to stay blank with only a console warning, which no test noticed |
| D15 | What is owed from over a year ago [#302] | Books with a sale 14 months old still unpaid and a supplier owed since then; then the old sale paid last month | The dashboard's receivables aging shows the sale in its oldest bucket and «Liabilities payable» includes the old debt — both were the last 12 months' movements, so they vanished (a migration with years of history would have shown none of its old balances). Once paid, the sale leaves the aging, with nothing negative left behind |

## E. AI accountant and migration (no AI provider)

| ID | Scenario | Steps | Expected |
|---|---|---|---|
| E1 | Chat without a provider | Ask a question | "The assistant can't answer right now" in Persian; nothing breaks |
| E2 | Statement intake in the chat | Attach the C12 CSV in the chat | The deterministic intake proposes rows without AI, or says what it needs; a CSV or Excel statement is imported and reviewed with no AI at all, even when its name and the message don't say "statement" (its header and dated rows do); a journal export (no running balance) is not taken for one; with no bank named, the reply and card don't say "Unknown" [#268]. In Persian the reply writes «۳٬۵۰۰ ردیف (۱ شهریور ۱۴۰۵ تا ۳۰ شهریور ۱۴۰۵)», or the Gregorian months in Persian for a Gregorian company, never "3500" or an ISO date that turns round inside the sentence; Arabic likewise in its own digits [#331] |
| E3 | Migration | Opening chart and balances from a Sepidar-style Excel; journal import CSV | Preview, map, confirm; balances agree; the closed period is respected |
| E4 | A year's closing in an Iranian export [#303] | Import two fiscal years' journals from Sepidar, oldest first, each with its opening voucher (سند افتتاحیه), the closing of the temporary accounts and the سند اختتامیه | The closings are left out and named in the preview; the first year's opening posts and the second's is left out (the year before is in). The years' sales, receivables and cash stand as entered — posted as they came, the closings wiped each year out (revenue 0, a balance sheet of zeros) and the second opening doubled every balance |

## F. Roles

| ID | Scenario | Steps | Expected |
|---|---|---|---|
| F1 | Employee | `arman_emp`: nav and direct URLs to invoices or settings | Only time, expenses and petty cash; other pages redirect to home |
| F2 | Viewer | `arman_view` tries to save anything | Read-only pages; any write refused in Persian (no blank failure) |
| F3 | Manager / CFO | `arman_mgr` approves claims; `arman_cfo` opens CEO/CFO | Exactly their permissions |

## G. UK company (English) and other languages

| ID | Scenario | Steps | Expected |
|---|---|---|---|
| G1 | UK bookkeeping | Opening balances; VAT 20% invoice; bill; VAT return boxes 1–9; FRS 102 statements; MTD ITSA quarter export | Box figures agree with the invoices; English PDFs; £ everywhere; nothing Iranian on its pages: no Moadian or TTMS panel, no Sayad id on cheques, only UK tax codes in the rate list and the invoice line, and the payroll rules show only the UK's figures [#266]; the invoice line has no Moadian goods-id column [#273] |
| G2 | Spanish | Switch Thames to Spanish; walk every page | No English left; numbers and dates right |
| G3 | Arabic | Switch to Arabic | Right-to-left mirrored; no English; Gregorian dates |

## H. Personal mode (Sara)

| ID | Scenario | Steps | Expected |
|---|---|---|---|
| H1 | Personal dashboard | Income and spending entries; a loan with instalments; a savings goal; a budget alert; gold holding | Personal pages only; reminders; month report card in Persian |
| H2 | Household | Invite a member (link) | Link copy works; shared tenant |

## I. UI/UX review, every page

Each page is checked in Persian and English, at desktop 1280, tablet 768 and phone 375, with data present and with the page empty. The checks are partly automated, plus a screenshot review of each:

| ID | Check |
|---|---|
| I1 | No horizontal page overflow; nothing clipped or overlapping; tables scroll inside their box on a phone; the browser suite checks every page at 768 px too, in English and Persian (the Ledger's toolbar was 49 px too wide) [#275]; the bell's panel fits a phone in Persian and English (it ran 30 px off one side) [#283]; a phone never zooms out (layout no wider than the screen — the overflow check alone can't see a zoomed-out page), Settings included: its users and AI usage tables made it 451 px [#288] |
| I2 | Right-to-left mirrors correctly (icons, arrows, alignment, number and date runs); English stays left-to-right |
| I3 | No untranslated text, raw keys (`msgFoo`) or `{placeholders}`; consistent terms between pages; the lists the server builds read in the page's language too — an invoice's Moadian problems, a bank SMS it couldn't read, a statement's analysis, an upload's or an import's errors, a pay run's warnings (they were English sentences on Persian pages) [#285]; checked in Persian for English sentences mixed with Persian words too («Enter the company's tax memory id (شناسه یکتای حافظه مالیاتی) in the مودیان settings.» passed the check for having Persian in it) [#288] |
| I4 | Every input and button has an accessible name; focus is visible; Tab order follows the reading order; dialogs close on Escape; a Jalali date field is one field to a screen reader (its hidden native input is aria-hidden) [#270]; the bell panel's reminder date and repeat too [#288] |
| I5 | Tap targets at least 32 px on a phone; the font is never under 11 px; checked in the browser suite on a phone in Persian: chips, small buttons, the invoice line's ×, checkboxes; the sidebar's section labels are at least 12 px, with no letter-spacing in Persian or Arabic [#270]; the chat's session rename and delete (shown without hover on a touch screen), the password eye, the daily-digest checkbox and a reminder's delete as well (they were 20×17, 24×24 and 13×20 px) [#283] |
| I6 | Every action gives feedback (success, error, loading); destructive actions confirm; disabled states are clear |
| I7 | Empty states say what to do next; loading states don't flash English or raw data |
| I8 | Money and dates follow the company's currency and calendar everywhere; Persian digit input works in every number field |
| I9 | No console errors, failed requests (4xx except expected 403) or slow pages (> 3 s to idle) |
| I10 | Visual consistency: one style for buttons, cards, tables and badges; spacing rhythm; heading hierarchy |
| I11 | Open states [#288]: on every page, each collapsible section opened and given time to load what it fetches, the first row's ⋯ menu open; once per language and size, the bell's panel and the account menu open — each scanned like a page (I1–I5) and screenshotted. The page scans ran with these closed, which is how the bell's panel running off a phone (#52) and the Moadian panel's English (#53) got past them |
| I12 | Numbers read the same everywhere [#298, #338] | Open CEO Mode, CFO Mode, inventory, the chat's report cards and a bank statement with the app in Persian, then Spanish, then Arabic | In Persian every number on every page is in Persian digits with «٬» groups (۷۴٬۲۵۰٬۰۰۰), as the chat and the phone write them (the owner's call, 2026-10-12); in Spanish, Arabic and English, Latin digits with comma groups (74,250,000). Never a mix on one page, and never the browser's own locale: 47 places once followed it, giving Persian digits beside Latin ones and «74.250.000» with dots on a Spanish browser [#298] |
| I13 | Persian digits on the web, safely [#338] | With the app in Persian: the dashboard, reports, invoices and their print, CEO and CFO Mode with their charts, inventory, payroll, the chart of accounts, the ledger and the chat; pick an account from a list; edit an invoice whose amount the form shows; type an amount in Persian, then in Latin digits; export a report to CSV and Excel; switch to English | Every figure, rate, percentage, count, date and account code shown is in Persian digits, chart axes, labels and tooltips too; the account a list picks is saved under its usual code. A form that shows an amount saves it unchanged, and a field takes Persian or Latin digits alike. CSV and Excel exports keep Latin digits (they are read by other programs). In English nothing changes |

## J. Integrity of money movements (security review, 2026-10-06)

| ID | Scenario | Steps | Expected |
|---|---|---|---|
| J1 | One reversal per entry [#289] | Reverse a journal entry from the ledger; reverse it again; then void the invoice it belonged to | The second reversal is refused in the user's language; the void doesn't reverse it a third time; the books show the entry reversed once |
| J2 | Voiding an invoice with a credit note [#289] | Credit a paid invoice, keep the credit, void the invoice; on another, refund its credit and try to void it | The first void reverses the credit note too: no customer credit, receivable or VAT left over. The second is refused until the refund is reversed |
| J3 | A reversed credit use or refund gives the credit back [#289] | Use a customer's credit on their next invoice, then reverse that payment; reverse an overpayment | The credit is available again after the first; the overpayment's credit is gone after the second; the app and the customer-credit account agree |
| J4 | A credit can't be spent twice [#289] | Two refunds of the same credit at the same moment (or a double-click) | One succeeds, the other is refused or waits and then finds nothing left; never two refunds of one credit |
| J5 | Refunds and payments go to a bank, cash or cheque account [#289] | Refund a credit naming a capital or expense account as the bank; pay an invoice with a received cheque | The first is refused in the user's language; the cheque lands in cheques receivable as before |
| J6 | A cheque that overpaid, bounced [#289] | Take a customer's cheque of 12,000,000 for an invoice of 10,000,000; bounce it; deposit it again; then a second one that overpays, whose extra is refunded, and bounce it | After the bounce: the invoice owes 10,000,000 again, no customer credit is left in the app or the books, and the receivable is 10,000,000 (it was 12,000,000). After the deposit: paid, with one credit of 2,000,000 (it became two). The second bounce is refused until the refund is reversed. The same holds for an issued cheque that overpaid a bill, and for an unused cheque handed back |

## K. Performance on a year of books (2026-10-06)

| ID | Scenario | Steps | Expected |
|---|---|---|---|
| K1 | A busy year [#290] | `scripts/perf_bench.py` on a scratch database: 20,000 journals, 2,500 sales invoices and 800 bills over 12 months, most paid, some part-paid, some credited, 100 parties | Every list and page fetch under 1 s, every report under 2 s (median of 3, warm). The month-end close pack, a download of a PDF, a workbook and the journal as CSV, under 4 s: most of it is laying out the PDF |
| K2 | No query per row [#290] | `tests/test_list_performance.py` and `tests/test_report_performance.py`: count each endpoint's SQL statements on small books, then on five times the invoices (or four times the journals) | No endpoint's statement count grows with the books; the batched figures equal the one-invoice-at-a-time ones |

## L. CFO and CEO receivables and payables (2026-10-06)

Receivables are what customers owe: trade receivables and, in Iranian books, cheques received and not yet cleared. Payables are what the company owes its suppliers: trade payables and cheques issued and not yet cleared. VAT, prepayments, payroll and accruals are other balances. Each scenario reads CFO Mode, CEO Mode and `/brain/cfo/report`.

| ID | Scenario | Steps | Expected |
|---|---|---|---|
| L1 | An issued invoice counts once [#291] | Issue a sale of 11,000,000 and a bill of 5,500,000 | Receivables 11,000,000 and payables 5,500,000, the same as the trial balance's trade receivable and payable accounts. They were 22,000,000 and 11,000,000: each invoice was added to the ledger it had already posted to |
| L2 | Part payments and credit notes [#291] | Pay 4,000,000 of the sale; credit 1,000,000 of it | Receivables 6,000,000 |
| L3 | Drafts are not owed [#291] | Save a draft invoice of 3,000,000 | Receivables unchanged |
| L4 | Books kept on a cash basis [#291] | An issued invoice that never posted its receivable (an older invoice), part-paid | Its open balance counts; once paid it drops out |
| L5 | Older than a year [#291] | A sale issued 14 months ago, still unpaid | It counts. The 12-month window used to drop it |
| L6 | One currency at a time [#291] | An IRR company with an unpaid USD 1,000 invoice | The IRR view leaves it out, the USD view shows 1,000, and the combined view counts its rial value. The USD amount used to be added to the rials as a raw number |
| L7 | Only trade balances [#291] | VAT on a sale, a prepaid expense, a month's payroll liabilities; in Iranian books, a customer's cheque in hand and one at the bank, and a cheque issued to a supplier | VAT, the prepayment and payroll don't move either figure. The received cheques stay in receivables until they clear, and the issued cheque stays in payables |
| L8 | Every place says the same [#291] | Read CFO Mode, CEO Mode, the CFO's answer to "cash leaks", and the receivables-growth insight | The same receivables and payables in all three; the insight measures the same accounts. Reading a report adds no accounts to the chart |
| L9 | CEO Mode's balance sheet balances [#297] | Arman before the year is closed: open CEO Mode | Assets = liabilities + equity, and equity includes the period's result as its own line («سود (زیان) دوره جاری»), as the formal balance sheet does. It left the result out: assets 1,970,825,000 against liabilities 107,535,000 and equity 1,900,000,000, a gap of exactly the 36,710,000 loss |
| L10 | The months in order [#297] | Revenue in one month, costs only in the next; then four months of costs entered oldest last | CEO Mode's trends show both months, the second with its loss (it vanished: the months came from revenue only); the burn rate is the mean of the three latest months, not of the last three entered |
| L11 | Quiet months count [#300] | Sales in two of the last four months; costs three months ago and six months ago, none since | Average monthly revenue spreads the sales over all four months (it averaged the two busy ones only), and the burn rate is the last three months' costs, quiet ones as 0 — not the last three months that had any |
| L12 | Month over month, complete months [#300] | Early in a month, before its first sale: sales of 10,000 two months ago and 12,000 last month; then a fall to 5,000, and costs up 40% | No alarm while the month is under way — CFO and CEO Mode compared it, unfinished, with last month and said «revenue declined 100%», raising the risk score, at the start of every month. A real fall between the last two complete months is flagged, naming both months; a cost rise names its month |

## M. Each module against the books and the reports (2026-10-07)

Each module runs a realistic month through the API, then its own figures, the ledger, the statements and the dashboard must agree with numbers worked out by hand (`tests/test_module_crosscheck.py`).

| ID | Scenario | Steps | Expected |
|---|---|---|---|
| M1 | A month of Iranian payroll [#304] | Two employees under the 1405 rules: 200,000,000 and no children; 500,000,000 and one child. Run Shahrivar, post, pay | Payslips: 252,000,000 gross / 17,640,000 insurance / 57,960,000 employer / no tax / 234,360,000 net, and 568,625,550 / 38,640,000 / 126,960,000 / 12,998,555 / 516,986,995. The ledger, the insurance and tax lists, the year summary, the income statement's SG&A (1,005,545,550) and the dashboard's liabilities (254,198,555) all say the same; nothing is left in net pay owed |
| M2 | Inventory costing [#304] | In 10 at 100, in 10 at 200, out 15; switch between weighted average and FIFO | Weighted average: COGS 2,250, 5 left worth 750; FIFO: COGS 2,000, worth 1,000 — on the balance page and the valuation, each showing the other method too. Stock movements don't post to the ledger (no cost of sales on the income statement): a known gap, roadmap §4.4's next step |
| M3 | A fixed asset bought, depreciated and sold [#304] | A computer of 36,000,000 over 36 months and desks of 6,000,000 over 60, bought by bank months ago; run depreciation twice; sell the desks today for 5,000,000 | 1,000,000 and 100,000 a month; the second run posts nothing; the register, the ledger (1210, 1219, 6120) and the balance sheet agree before and after the sale, which takes the months before it first and books the gain or loss |
| M4 | A UK VAT quarter [#304] | July–September 2026: a sale of 1,000 + 20%, a zero-rated sale of 300, a purchase of 400 + 20%, a 120 credit note on the first sale | Boxes 1 = 180, 3 = 180, 4 = 80, 5 = 100 payable, 6 = 1,200, 7 = 400 — and the ledger's VAT accounts (2200, 1400) say the same |
| M5 | The income tax update for that quarter [#304] | Self-employment, 2026-27 quarter 2 | Income 1,200, expenses 400, profit 800 — the same as the profit and loss for those dates |
| M6 | A personal month [#304] | Shahrivar 1405: salary 120,000,000; food, rent and transport 90,000,000; 20,000,000 of gold (10 g, 2,500,000 a gram at month end) | Report card: income 120,000,000, spending 90,000,000, saved 30,000,000 (25%), categories adding up to the spending; net worth 35,000,000 with 5,000,000 unrealised on the gold, the same on the report card |
| M7 | Picking an employee loads their pay profile [#306] | Ali's profile: salaried, 150,000,000, statutory rules, 2 children, seniority, hired 1404/01/15. On the payroll page, pick Ali, change the children to 3, save | Picking Ali fills the form with his profile. After saving, only the children changed: salary, mode, seniority and hire date stand (a blank form was saved over them: salary 0, flat rates at 0%). Picking an employee with no profile resets the form to the defaults. The table gives the hire date in the company's calendar, «از 1404/01/15» (it read «از 04-04-2025», the ISO date reversed by the Persian around it). Through the API, an update changes only the fields it sends (`monthly_standard_hours`, `active` and the currency are no longer reset by a save that doesn't mention them) The employee list appears only once the profiles are loaded, so an employee picked at once on a slow connection gets their profile, never the blank defaults [#319] |
| M8 | A new profile follows the rules in force [#306] | An Iranian company (the 1405 rules) and a UK one (2026/27): add a profile without touching "Tax & insurance" | The form starts on "Statutory rules", so insurance and income tax are computed (it started on flat rates at 0%: gross = net, nobody on the insurance list). With no rule set covering today, it starts on flat rates, as before |

## N. The Android app's server (roadmap `ROADMAP_ANDROID_CHAT.md`, 2026-10-10)

The phone talks to `/api/mobile/v1` with bearer tokens issued per device (`tests/test_mobile_sessions.py`).

| ID | Scenario | Steps | Expected |
|---|---|---|---|
| N1 | Sign in from a phone [#308] | Sign in with a username, password and the device's name; then as a user with two-factor; then with the seeded default password; then into a suspended company | An access token (15 minutes), a refresh token and a device row named after the phone. With two-factor, a challenge first and the tokens after the code. The default password is refused («password_change_required»: change it on the web first); a suspended company is refused. A wrong password counts towards the same limits as the web sign-in |
| N2 | Bearer requests [#308] | Call the API with the access token, without a CSRF header; put a web session token in the `Authorization` header; let the access token expire | The request is served: a bearer token is not ambient, so CSRF does not apply. A web cookie token is refused as a bearer (no device), and an expired one returns 401 with `session_expired`, so the app knows to refresh |
| N3 | Refresh rotates [#308] | Refresh; then present the old refresh token again | A new pair, and the old refresh token stops working. Presenting a used refresh token again (a stolen copy) revokes the device: its access and refresh tokens both stop |
| N4 | Devices [#308] | List my devices; revoke one; sign out on the phone; change the password on the web | The list marks this phone. A revoked device's access token is refused on its next request and its refresh fails. Signing out revokes this device only. A password change ends every device's session |
| N5 | An app too old to talk to the server [#308] | Send `X-App-Version` below the server's minimum | 426 with `upgrade_required` and the minimum version, so the app can ask for an update |
| N6 | The phone's chat answers in blocks [#309] | Ask the balance of 1110 and to record rent of 80,000,000 from the bank | One reply: a figure (the balance, from the ledger), a voucher (title, 80,000,000 IRR, the date in the company's calendar, «29 Shahrivar 1405», and the lines with their account names), then the accountant's sentence, in that order. The blocks are kept on the message |
| N7 | Confirm, cancel and undo from the phone [#309] | Confirm the voucher; confirm it again; undo it. Draft another and cancel it, then try to confirm it; set an approval threshold below a third and confirm that | A stamped receipt with the voucher's reference and two minutes to undo; the second confirm returns the same receipt with no undo; undo takes it back. A cancelled card can't be confirmed (409) and cancelling twice is fine. Above the threshold the answer is «waiting for approval», not a posting |
| N8 | Reopening a thread redraws its cards [#309] | List my threads and open one | The user's words, and each reply's blocks with every voucher's state now (pending, executed, cancelled); the tool-calling steps in between are not shown. Someone else's thread is 404 |
| N9 | The web's Cancel is real [#309] | Cancel a card on the web; a card that creates a party | The server marks the proposal cancelled, so nothing can confirm it later (the web only greyed the card). A card that creates a party now says so: the API passed `new_entities` on at last |
| N10 | Common questions answered from the books [#310] | Ask «موجودی چقدره؟», "how much cash do we have?", "who owes us?", «به کی بدهکاریم؟», "how much did we spend this month?", «بودجه چقدر مونده؟» | Answered without the model, exactly and at once: the read tool's result as a block (the cash figure with each account, the open invoices, the categories) and one sentence in the user's language, Persian digits in Persian, open invoices per currency. The turn is kept in the thread. It works with the AI switched off Personal books are offered a person's questions (how much money I have, this month's spending, my budget, my net worth), each answered the same way, in all four languages [#335] |
| N11 | …and nothing else is taken from the model [#310] | "record 500 cash for lunch", "how much cash will we have next month?", «پیش‌بینی نقدینگی ماه بعد», a long message that mentions the bank | Each goes to the model as before: an amount means recording, the future is the forecast's job, and a long message isn't a quick question |
| N12 | Signing in on the phone [#311] | Open the app; sign in with a password; then as a user with two-factor; with a wrong password; with the network off; close and reopen the app | The seal and «دفترت را با یک گفتگو نگه دار», then the chat. With two-factor the code field follows the password. A wrong password shows the server's message in the user's language; offline says so and keeps the fields. Reopened, the app goes straight back to the last conversation: the session is sealed with a Keystore key |
| N13 | The chat on the phone [#311] | First run; ask the cash; ask to record a spending; Post it; Undo; draft another and Cancel it; one above the approval threshold | First run offers questions the books answer at once. The figure and the sentence; a voucher with its lines, amount and date, the books' name and colour. Post lands the seal (number, «ثبت شد», date) with a confirm tick and a two-minute undo ring; Undo says the books are as they were. Cancel says cancelled. Above the threshold the voucher says it waits for a second approval. A block this version can't draw shows its sentence |
| N14 | The phone's session over time [#311] | Let the access token expire; revoke the phone from the web; change the password; ship a minimum version above the app's | An expired token is renewed once, silently, and the request goes through. A revoked phone or a changed password brings the app back to sign-in. An app too old is told to update |
| N15 | A photo, a file, a voice note from the phone [#312] | Upload a receipt photo; a file whose bytes aren't the type it claims; an executable; send an empty recording to be transcribed | The photo is stored like a web attachment and its id goes with the chat message; the mislabelled file and the executable are refused; the empty recording is refused by the transcriber before any AI call |
| N16 | The accountant speaks first [#312] | Open the app when something needs attention; then when nothing does | The briefing comes as a text block (`kind: briefing`), kept in the thread so it redraws; with nothing to say there are no blocks The briefing names the month in the reader's words and, in Persian, writes its figures in Persian digits: «درآمد در شهریور ۱۴۰۵ ۱۰۰٪ کم شد», never «1405-06» [#337] |
| N17 | Photos, files and voice notes on the phone [#313] | Take a photo of a receipt; choose a PDF; hold the mic and say «اجارهٔ مهر را ثبت کن»; send | The photo is turned upright, scaled to 1600 px and uploaded; each file waits as a chip and goes with the message, named in the bubble. While the mic is held, voice bars and «در حال شنیدن…»; the words land in the composer to check before sending. The first press asks for the microphone |
| N18 | Share → Accountant [#313] | From the SMS app share a bank SMS; from the bank app share a statement PDF | The SMS text lands in the composer; the statement uploads and waits as a chip; the user sends them as they are or with a word |
| N19 | The account sheet and the app lock [#313] | Tap the avatar; sign the old phone out; turn the lock off and on; leave the app for three minutes; sign out | The user, the books and the role in the user's language; the phones with this one marked; the old phone signed out (its next request fails). With the lock on, a cold start and a return after two minutes ask for the fingerprint, face or PIN. Signing out returns to sign-in Signing out and in as someone else (the owner, then a manager) shows the newcomer none of the last person's conversation, cards or Undo [#326]. On a phone with a screen lock the app opens to the prompt and never closes itself; on Android 9 the prompt is the phone's own PIN screen [#329] |
| N20 | The phone sees the accountant working [#314] | Ask for the bank balance and a voucher, streamed; ask with the AI down; ask «موجودی چقدره؟» | Server-sent events as it happens: «در حال فکر کردن…», «در حال بررسی دفاتر…», «در حال نوشتن پیش‌نویس سند…» (in the user's language), then the reply's blocks, then `done`. With the AI down, an `error` event with the status and `ai_unavailable`. A question the books answer at once streams just its reply |
| N21 | A retry doesn't ask twice [#314] | Send a message with the phone's own id; the connection drops; the phone sends it again with the same id | The second send gets the first reply back (`stop_reason: repeat`); the model is not asked again and nothing is drafted twice |
| N22 | An invoice comes back as a file [#315] | Ask the accountant to invoice Aria for 3 hours of consulting and confirm it; then ask «فاکتور ۱۰۴۲ رو نشون بده» | The stamped receipt carries the invoice's PDF as a file card (name, Open, Share); Share hands the PDF to Telegram, WhatsApp, Eitaa or e-mail. Asking for an invoice answers with its PDF too. The PDF is the one the web prints |
| N23 | Conversations on the phone [#316] | Open the conversations; open an older one; start a new one | The threads, most recent first, the current one marked, each with its message count and date (Jalali in Persian, «۱۸ مهر»; the year when it isn't this one). An older thread opens with its cards redrawn; a new one starts on the suggestions |
| N24 | The app in Arabic and Spanish [#316] | Set the phone to Arabic, then Spanish; tap the first-run questions | Every word of the app in that language, Arabic laid out right to left; «كم لدينا من المال؟» and "¿Cuánto dinero tenemos?" are answered from the books at once, like their English and Persian twins Changing the phone's language later, the accountant answers in the new one and the first-run questions follow; a statement sent again comes back once, in the language, with its card; a refused message is drawn once [#334] Arabic writes Western digits everywhere, the figures, dates and replies alike («£2,500», «10 أكتوبر», «0 GBP») [#336] |
| N25 | Typed with no network [#317] | Airplane mode on; type «۱۲۰ هزار تومان چای»; take a photo of a receipt and send it; close the app; airplane mode off | Each message stays under its bubble: "Waiting for the network. It sends itself." with Don't send. Nothing is lost and nothing is typed twice. With the network back, it sends itself even with the app closed: the photo is uploaded once, and each message is answered once (opening the app shows the drafts in the thread). A message the accountant couldn't answer (AI down) says why, with Try again and Don't send. Signing out leaves nothing queued for the next person |
| N26 | A long conversation, and coming back to it [#317] | Open a conversation of 200 messages; tap Earlier messages; leave the app, add a message from the web chat, come back | The latest messages first, with Earlier messages at the top bringing the page before, in place. Back in the app, the web's turn appears without reloading, and nothing the phone already shows is drawn twice |
| N27 | Change a draft from its card [#318] | Ask for the October rent, 80,000,000; on the card tap Edit, change the amount to 85,000,000, the date to «۱۴۰۵/۰۶/۲۵» and the words; save. Then try a date in the future, and Edit on a voucher of three lines | The old card says it was changed and the new draft follows it, with the new amount on both lines, the Jalali date and the words; confirming it posts. The old card can no longer be posted. A future date is refused in the sheet, which stays open; a voucher of several lines keeps its amount field locked ("tell the accountant the new amounts"). Above the approval limit, the new draft says it needs approval |
| N28 | Approve from the phone [#318] | Set an approval limit; the accountant confirms a voucher above it; the CFO opens the app | The CFO's briefing says «۱ سند منتظر تأیید شماست» with the card: who asked, the amount, the lines, Approve and Reject. Approve posts it, stamped, with the two-minute undo; both threads redraw it as posted. Reject asks for an optional reason, which the asker can read. The asker can't approve their own; someone without approval rights gets no cards. Opening the app again the same day doesn't repeat the briefing |
| N29 | One contract for every client [#320] | Change what a block builder sends (rename a field of the figure block); run the server tests and the Android tests | `tests/test_mobile_contract.py` names the recorded conversation and the field that changed, and the schema check fails if a client would break. Once reviewed and rewritten, the Android contract test parses the new recordings; a field the app reads that is gone fails there too. A new `/api/mobile/v1` route fails until it is added to the contract's table with its roles |
| N30 | When the app crashes [#321] | Make the app crash (a debug build's forced crash); open it again; look at the server log; then turn off Send crash reports in the account sheet | On the next launch the crash reaches the server: the exception's class, its causes' classes, the stack frames, the app and Android versions and the phone model, logged as `mobile_crash` (and in Sentry/GlitchTip when set). No message, amount or typed word is in it. Turned off, nothing is kept or sent, and what was kept is deleted |
| N31 | A bank statement, one difference at a time [#322] | Share Mellat's Shahrivar statement into the app; on its card tap Fix step by step; confirm the voucher; tap Next difference until none is left. Try it with the AI switched off too | The card shows the bank as the reader writes it («ملت» in Persian, in the summary sentence too), the period in the company's calendar, the rows, what matched and what differs (not in the books, to confirm, amounts that differ, not in the bank, duplicates) and the balance gap. Each tap brings the next row the books don't have as a voucher with the bank's date and words, then says how many are left; no model is asked, so it works with the AI off. When none is left it says so. Confirming posts the row from the statement |
| N32 | Will we have enough cash? [#323] | Ask «پیش‌بینی نقدینگی», then "will we have enough cash?"; then "what if the Mellat cheque bounces?" | Answered from the books at once, no model: a chart of cash from today through the next 13 weeks, drawn to scale and running with the reading direction, zero dashed, the stretch below zero in red, the lowest week marked; under it the balance after 13 weeks, the lowest and the week cash goes below zero, said as an estimate. A what-if still goes to the accountant, which runs the scenario |
| N33 | The home screen [#324] | Sign in; long-press the app icon; pick Cash, then Receipt, then Spending. Place the Accountant widget; post a voucher; turn the app lock on; sign out | Three shortcuts (Receipt, Spending, Cash) appear only once signed in. Cash asks «موجودی چقدره؟» and the answer comes back; Receipt opens the camera; Spending opens the chat with the keyboard up. The widget shows cash and bank with its date and this month's budget left, refreshes after the posting, shows no figures while the app lock is on ("Open the app to see"), and after sign-out shows "Sign in to see your books" and the shortcuts are gone |
| N34 | Payroll in the chat [#325] | Ask "last month's payroll?", then «فیش حقوقی سارا»; open the payslip, then share it | The recent pay runs as a table: each month in the company's calendar, posted or paid in the reader's language, the net. Sara's pay month by month with her name above it, and her latest payslip as a PDF card: Open shows the same payslip the web prints, Share hands it to Telegram, WhatsApp or e-mail. Only the owner, the CFO and the accountant can fetch a payslip |
| N35 | Told without a push provider [#327] | Turn on Notifications in the account sheet (allow it); the accountant sends a voucher above the limit for approval; wait for the hourly sync (or run it); turn the app lock on and repeat; sign out | Android asks once; the first sync says nothing about what was already there. The CFO is then told «سندی منتظر تأیید شماست» with the voucher, the amount and who asked, once; the books' warnings likewise. On the lock screen, and while the app lock is on, a notification says only that something needs attention, no figures. No Firebase or Pushe is involved. After sign-out the next person starts silent |
| N36 | What am I worth? [#328] | In personal books with 10 g of gold bought for 30,000,000 and gold at 5,000,000 a gram today, ask «دارایی خالص من چقدره؟»; then the same question in a company's books | Answered at once, no model: «دارایی خالص شما امروز: …» with what is owned and owed, and what gold and currency add at today's rates; a figure, the last twelve months as a line ending today with the change («+… در ۱۲ ماه», the sign kept in front), and the holdings with their quantity («۱۰ گرم طلا»), today's value and the gain. In a company's books the question goes to the accountant (its worth is its equity) The twelve-month line counts the gold from its purchase, and each month gone by at a rate of its time: it starts at 0 a year before, not at today's value of gold bought since [#337] |
| N37 | A big file on a poor line [#330] | On a slow line (the emulator behind a 24 KB/s proxy), pick a 760 KB CSV bank statement from Downloads and send it; partway through, turn airplane mode on, send the message anyway, then turn airplane mode off; then attach the same file again. Also: a piece that arrives at the wrong place, a file whose bytes don't match what the phone said, and an upload left unfinished for a day | The CSV can be chosen (Android calls it text/comma-separated-values). The percentage moves every few seconds: pieces start at 64 KB and follow the line, up to 1 MB on a fast one. Offline, the message waits under its bubble with the file kept on the phone. With the network back, the waiting line and «no connection» go, and the upload goes on from the last piece the server kept (its `mobile_uploads` row grows from where it stopped, never from 0); the statement is read and answered once. The same file a second time sends no bytes and is attached at once (until it belongs to a voucher, then it is uploaded as a new file). A piece at the wrong place is told where to resume; a file that doesn't match its hash is refused and sent again from the start; nothing unfinished is kept after a day; nobody can add to or resume someone else's upload |
| N38 | The books' calendar on the phone [#332] | In the Default company (Gregorian) read in Persian, share a statement and open the conversations; switch the company to the Jalali calendar on the web and wait for the phone's next refresh; read in Spanish and Arabic; sign in to personal books; share a file the app can't open | The statement card, the conversations, the chart's labels and the widget's "as of" write dates in the books' calendar, the same words as the reply: «۲۳ سپتامبر – ۱۳ اکتبر» for a Gregorian company, «۱ مهر – ۲۱ مهر» once it is Jalali; Spanish says "10 oct" and Arabic «10 أكتوبر», no longer English months. Personal books show their saffron chip from the first sign-in. A file that can't be opened says so («این فایل باز نشد…») instead of nothing happening |
| N39 | A conversation opened again [#333] | From the phone, send a receipt photo with no words and a CSV statement with no words; close the app and open the conversation again; open the same conversation on the web | Each message comes back as what was sent: the file's name with its paperclip (on the web, its chip), and the words if there were any. Never the prompt written for the model («Attached document OCR (attachment_id=…)»), never an empty bubble. Going on with the conversation, the accountant still knows what the receipt said |
| N40 | A UK company in English [#344] | A UK company (the UK chart, GBP, Gregorian) with a bank, an unpaid sale, an unpaid bill, this month's spending and a budget; its owner signs in on a phone set to English. Open the first run, then ask "how much cash do we have?", "who owes us?", "what do we owe?", "what did we spend this month?", "how's the budget?" and "will we have enough cash?" | Every word in English with Western digits; amounts in pounds written the way the cards write them («£1,440», in the sentences, the chart and the statement card too — never «1,440 GBP» beside «£1,440»; the books keep whole pounds, pence await the owner); "1 sales invoice is", not "1 sales invoices are"; dates as "12 Oct 2026"; the UK chart's own account names; the forecast drawn over Gregorian weeks |
| N41 | A UK bank statement on the phone [#344] | Pick a Barclays CSV (Date, Description, Money out, Money in, Balance; days first) from Downloads — the books' bank is «Barclays Business» — and open Fix step by step. Its rows: rent, office supplies and a train fare already in the books, a monthly fee, and «ARIA DESIGN LTD INV-1001» paying £600 of a £1,440 sale. Post both; undo the payment, then post it again | The statement reads (HSBC's Paid out/Paid in and Monzo's Name/Amount too). The card and its summary in English: «Barclays», 1 Oct – 12 Oct, 3 matched and 2 not in the books, the gap «£592» in grey while rows are still to record. It is checked against Barclays Business (1201), not the chart's 1200. The fee proposes 8000 Bank charges. The customer's money is a payment on INV-1001 (Dr 1201, Cr 1100 Trade debtors, never 4000 Sales): the invoice then has £840 left, and Undo puts the £1,440 back and offers the row again |
| N42 | A draft voucher in UK books [#344] | A draft with VAT (seeded: the test server has no model): a £240 printer from Barclays. Open Edit, type the date the UK way («11/10/2026»), save, then Post | The card's lines carry the UK accounts and VAT in pounds (0020 Dr 200, 1400 Dr 40, 1201 Cr 240). The date is read as 11 Oct 2026, not 10 Nov. The stamp reads «Posted · 11 Oct 2026» and sits under the lines, not over the last amount |
| N43 | The app's own screens in English [#344] | The account sheet, the conversations sheet, airplane mode, the widget and the shortcuts, in light and dark. Choose a file without sending it. Post a voucher and undo it, then close the app and open it again. Ask "what do we owe?" twice | All in English; the widget shows cash as «£23,923» and the budget left in pounds; nothing in Persian except names the books themselves hold. The menu says «Choose a file (PDF, Excel, CSV)». The chosen file sits under the last message, which moves up for it (it was covered), and so does the offline notice. Opened again, a posted card keeps its seal's reference and date, and the undone one says «Undone», not «Posted». A spent undo leaves no empty ring. The question asked twice shows its table both times, with «£360» |
| N44 | A short statement shared with no words | From the bank's app, share «mellat-1405-07.csv» of two rows (date, description, debit, credit, balance) into the app, typing nothing | Imported as Mellat's statement and checked against the books, without the model. A file the bank named, with a running balance on dated rows, is its statement however short; it went to the model and failed with none set up (deep browser test, 2026-10-16). A price list named for a bank still goes to the assistant |

## O. Migrating a real Sepidar company (2026-10-12)

A web test of a real company's Sepidar export (kept outside the repo) imported cleanly at the trial balance, but left the books fragile. These scenarios use a made-up company with the same shape: 2-digit groups, 4-digit ledgers (کل), 6-digit sub-ledgers (معین) and floating detail accounts (تفصیلی).

| ID | Scenario | Steps | Expected |
|---|---|---|---|
| O1 | A bank from the chart gets a code of its own [#339] | Import a chart whose bank sub-ledger 111005 «موجودی بانک‌های ریالی» holds 500,000,000 and whose detail accounts include bank 001 «بانک نمونه 0101234567001» with 500,000,000 | The bank's account is 111005001, a detail account under 111005 (it took the next free 4-digit code, 1113: a ledger code in Sepidar's numbering). The opening voucher debits it 500,000,000 and 111005 is left at 0 |
| O2 | Last year's chart doesn't rename a bank [#339] | A company migrated before this fix, whose bank «بانک نمونه» sits on 1113; import last year's chart, where 1113 is the ledger «سایر حساب‌ها و اسناد دریافتنی» with sub-ledger 111304 | The preview says 1113 is the bank «بانک نمونه» and the file's ledger is left out. After confirming, 1113 keeps the bank's name and balance, and 111304 sits under group 11 (it was renamed «سایر حساب‌ها و اسناد دریافتنی», with the bank's money in it) |
| O3 | Opening balances already in the books [#339] | After O1, import last year's chart, whose balances differ | The preview shows the books' opening balances (date and total) beside the file's and asks: keep them and import only the chart and contacts (the default when they differ), or replace them. Keep: new accounts and contacts arrive, the opening voucher is untouched and the result says so. Replace: the voucher is replaced, as before. The same files again: replace is the default and nothing doubles |
| O4 | The chat does the same [#339] | Drop last year's chart files into the chat with opening balances already in the books; confirm | The books' balances are kept and the chat says so; nothing is replaced without being asked |
| O5 | The balance sheet reads the imported chart [#340] | A Sepidar chart with 1110 «موجودی نقد و بانک», 1111 «سپرده‌های کوتاه مدت», 1112 «حساب‌ها و اسناد دریافتنی تجاری», 1114 «سرمایه‌گذاری‌های کوتاه مدت», 1118 «پیش پرداخت‌ها», 1210/1211/1212 (with software and its amortization), 2111, 2112 «پیش دریافت‌ها», 3110 «سرمایه», 3113 «سود و زیان انباشته», 3114 «سود و زیان جاری» | Each ledger lands on its own line: cash is 1110 only, prepayments are prepayments, software net of its amortization is intangible, advances received are advances, capital is 3110 only and accumulated profit takes 3113, 3114 and the year's result. The totals don't move. The seeded chart's statements are unchanged |
| O6 | One cash figure [#340] | The same books | The dashboard's cash, the balance sheet's cash and the cash flow's closing cash agree, petty cash included |
| O7 | Where new entries post after a migration [#341] | After O1 and O5's chart: raise an invoice, record a supplier bill, run and pay a month's payroll, top up petty cash, add a bank | They post to the imported accounts: receivables 111201, payables 2110/2111's sub-ledger, salaries payable 211101, insurance 211123, payroll tax 211128, petty cash 111003, the new bank under 111005, not to the seeded 1112/2110/2180/2170/2160/1160. The migration result lists where each kind of entry will post, and the owner can change it |
| O8 | Debtors and creditors after a migration [#341] | After O1 with parties holding opening balances (a client owing 4,200,000, an employee owed 3,000,000) | The debtors and creditors report shows each party with their own balance, debit balances as debtors and credit balances as creditors (it was empty) |
| O9 | A year's vouchers, bank by bank [#342] | After a chart import with bank «بانک نمونه» on 111005001 under 111005, import a year's voucher lines (Sepidar's «اقلام اسناد»: voucher, date, کد معین, نام تفصیلی, debit, credit) where the bank's lines are on 111005 with the bank as the detail account | The bank's lines post to 111005001, the bank's own account, and 111005 keeps only lines with no bank on them (the banks' own accounts stayed at 0, everything on 111005). The result says how many lines went to a bank |
| O10 | Debtors and creditors from the imported years [#342] | The same import: a client owing on 111304 «سایر حساب‌های دریافتنی», an employee owed on 211101 «حقوق و دستمزد پرداختنی», each named as the line's detail account | Every party on a line is linked to the voucher with its own share (one link per party, matched by name whatever its type, never a second «supplier» with the same name), and the debtors and creditors report shows each party's balance across every sub-ledger, as Sepidar's detail trial balance does (it read only the receivable and payable accounts, so it was empty) |
| O11 | Where entries post, with a full chart [#342] | Import a full Sepidar chart (twins: تنخواه ریالی/ارزی, موجودی بانک‌های ریالی/ارزی, مالیات/عوارض ارزش افزوده, a «سایر پیش دریافت‌ها» catch-all, five depreciation sub-ledgers), then a year's vouchers | Every kind of entry finds its account: the rial twin, the specific account over «سایر», VAT not its levy, the one the books use most, the plainest title. Suggestions run again after the vouchers, and never over the owner's choice |

## P. Hand-kept books: two sister schools (2026-10-12)

The second real company kept its books in Excel by hand: two schools, each with its own journal sheets, chart and trial balance in multi-sheet workbooks, codes that follow no standard (revenue 2000 or 1200, expenses 3000, 1300 or 4000). Made-up schools with the same shape.

| ID | Scenario | Steps | Expected |
|---|---|---|---|
| P1 | The journal in a workbook [#343] | Read a workbook whose sheets are a bank statement, a chart, a trial balance and the journal | The journal sheet is read (it read the first sheet, a bank statement); the page lists the sheets and another can be picked; a one-sheet file reads as before |
| P2 | A hand-kept journal's columns [#343] | Headers «ردیف · تاریخ · کد حساب کل · عنوان حساب کل · کد حساب معین · عنوان حساب معین · شرح · مبلغ بدهکار (ریال) · مبلغ بستانکار (ریال)»; then a sheet whose header leaves the number and date blank | Every column is found without picking. «ردیف» is the voucher number when it repeats over a voucher's lines (a line counter otherwise); a blank-headed column of dates or of voucher numbers is found by what it holds |
| P3 | Lines with only a ledger [#343] | Some lines carry a sub-ledger code, others only a ledger code | Each line takes its sub-ledger when it has one, else its ledger: every voucher balances and the detail stays (reading only sub-ledger codes left 85 vouchers unbalanced) |
| P4 | Accounts the chart doesn't have [#343] | Import a school's journal into a new company | Each account found nowhere defaults to «create under …», under a parent its name points to: tuition revenue under revenue, petty cash beside cash, a bank as a new bank, a loan and the creditors under current liabilities, rent and supplies under expenses, debtors and deposits under current assets; «سود و زیان انباشته» maps to the chart's retained earnings. Applying creates them once, with the file's names; the next year's file finds them |
| P5 | Opening balances entered mid-year [#343] | A year whose «تراز افتتاحیه» voucher is dated 1404/03/31, after three months of vouchers, with nothing from an earlier year in the books; then the next year's file, whose opening repeats the year's closing balances | The first opening is posted (it was dropped as a repeat, leaving the bank, the petty cash and the creditors wrong for the year); the next year's opening is skipped, as before |
| P6 | Closing a bank account [#343] | A voucher «بابت بستن حساب بانک سپه»; another «بابت بستن حسابهای موقت»; another «اختتامیه» | The first posts (it was taken for a year-end closing and dropped); the other two are still left out |
| P7 | A date with the wrong year [#343] | A 1404 journal with vouchers typed 1401/01/20, 1403/03/08 and 1400/11/29 | They are held back as «outside the file's year»; «use the file's year» posts them on 1404/01/20, 1404/03/08 and 1404/11/29, «keep the dates as written» posts them as typed |
| P8 | A rial out [#343] | A voucher off by 1 rial; another off by 50 | The first posts with the rial on its largest line, counted as rounding; the second is refused as unbalanced |
| P9 | The next year's file, on the same page | Import 1404, whose apply creates 16 accounts; without reloading, read 1405 | Its accounts are offered in the boxes: the page reloads the chart after an import (it kept the list from before 1404, so 13 of 1405's boxes came up empty and the accounts had to be picked again) |
| P10 | Which voucher has the wrong year | فرهنگ نو's 1405 journal (2026-10-21): «تاریخ ۱ سند بیرون از سال فایل (۱۴۰۵) است؛ سال اشتباه تایپ شده؟», and the owner had to ask which one | Under the question, each voucher it means: its number, its date as written («۱۴۰۴/۰۱/۰۵»), its amount, its words and accounts («بانک دی → درآمد شهریه»). After «برای آن‌ها ۱۴۰۵ گذاشته شود» the list stays, with the date it now has beside the one written |

## Q. Keeping pence (2026-10-12, `docs/PLAN_PENCE.md`)

The books kept whole units, so a £7.50 bank fee went in as £7. Pounds, dollars and euros keep their pence; rials don't change. Each scenario names the phase that delivers it.

| ID | Scenario | Steps | Expected |
|---|---|---|---|
| Q1 | Rial books don't move [P1] | Before and after the migration, open a rial company's dashboard, trial balance, balance sheet, P&L, ledger and debtors; export the journal | Every figure and every file is the same, byte for byte; no «.00» on a rial anywhere |
| Q2 | A pound with pence in the ledger [P2] | In a UK company, record a journal: Dr 8000 Bank charges £7.50, Cr 1201 Barclays £7.50 | The entry, the ledger, the trial balance and the P&L show £7.50; the bank's balance falls by £7.50 |
| Q3 | Too many places [P2] | Record £7.505 in a UK company, and 2,500,000.5 rials in an Iranian one | Both are refused with a sentence: pounds have 2 decimal places, rials none |
| Q4 | A statement to the penny [P2] | Send the Barclays CSV with its £7.50 fee and £24,515.50 closing balance (web and phone); post both differences | The fee is £7.50; the gap before posting is £592.50 and «explained»; after posting it is £0.00 |
| Q5 | Pence across currencies [P2] | In a rial company, record $12.34 at 600,000 rials per dollar; in a UK company, €10.01 at 0.85 | The rial company's base amount is 7,404,000 rials; the UK one's is £8.51 (8.5085 half-up); both entries balance in base |
| Q6 | The chat's voucher with pence [P2] | Tell the accountant (and the phone) «paid £3.99 for a coffee with a client from Barclays» | The draft shows £3.99 on both lines, the posted entry is 3.99, Edit can change it to £4.25; a photographed receipt or statement keeps its pence too (it was rounded to whole pounds) |
| Q6a | Pence everywhere the ledger is read [P2, P3] | Enter opening balances of £1,250.75; export the journal to CSV; open any page that reads a report as a plain list | The opening balance, the CSV and every figure are 1250.75, never «1,250» and never the text "1250.75" (a route returning a plain dict sent amounts as strings) |
| Q7 | An invoice to the penny [P3] | Invoice 3 × £19.99 + 20% VAT; record £30.00, then £41.96 | The total is £71.96 (59.97 + 11.99); the first payment leaves £41.96; the second closes it at £0.00; the PDF says «£71.96» and «seventy-one pounds and ninety-six pence»; the same £30.50 confirmed on the accountant's card posts £30.50; a quote's £99.99 line reads 99.99 |
| Q8 | VAT boxes to the penny [P3] | The quarter with Q7 and a £12.50 + VAT bill | Box 1 £11.99, box 4 £2.50, box 5 £9.49 (boxes 1–5 to the penny); box 6 £59 and box 7 £12 (boxes 6–9 in whole pounds, pence dropped, as HMRC asks) |
| Q9 | A payslip to the penny [P4] | An hourly employee at £12.21 for 37.5 hours a week, a month's run | The gross is £1,984.13; tax and NI to the penny; the payslip and the posting agree |
| Q10 | Mileage at 45p [P4] | Claim 123 miles at 45p | £55.35, not £55 |
| Q10a | Splits and settings to the penny [P4] | A £100 loan in 3 installments; a £1,000.01 dividend across three holders of a third each; a £1,000 laptop over 36 months; a £99.99 budget rolled forward +10%; a £499.99 approval threshold and a £120.50 cheque; opening balances of £1,250.75 typed on the chart page | £33.34 + £33.33 + £33.33; £333.33 + £333.34 + £333.34; months of £27.78 and £27.77 adding to £1,000.00; £109.99; the threshold and cheque are kept to the penny, £120.505 is refused; the opening balance posts £1,250.75 |
| Q11 | Words and files [P5] | Ask «how much cash do we have?», export the journal to Excel, print a cheque for £1,234.56 | «£23,915.50» in the answer; `#,##0.00` cells holding 7.5; the cheque reads «£1,234.56» and «one thousand two hundred and thirty-four pounds and fifty-six pence» |
| Q11a | The accountant's sentences [P5] | With pence in the books, ask: "how much cash do we have?", "who owes us?", "how much did we spend this month?", «بودجه چقدر مونده؟», the cash forecast, the report card (personal), a CFO and a CEO report | Every figure with pence is written with them: «£23,915.50», "7.50", never «£23,915» or "7.5"; whole amounts read as before («£950»); rial sentences are unchanged, byte for byte |
| Q11b | Averages to the penny [P5] | A UK company spending £1,000.10, £999.95 and £1,000.00 over three months; a subscription of £9.99 a month; a savings goal saving £33.33 a month | The burn rate is £1,000.02, the subscription's usual amount £9.99 (it was £9), the goal's pace £33.33; a rial company's averages are as before (whole rials) |
| Q11c | Notifications and digests [P5] | A budget 80% used at £799.99 of £999.99; a payment of £30.50; the daily digest with cash of £1,250.75 | The bell, the e-mail and the push say «£799.99», «£30.50», «£1,250.75» |
| Q11d | Files [P5] | Export the journal, the trial balance and a statement to CSV and Excel with pence in them | CSV cells read 7.50; Excel cells hold the number 7.5 formatted `#,##0.00` (a rial file `#,##0`); totals add up to the penny |
| Q11e | A cheque to the penny [P5] | Print a cheque for £1,234.56 (UK layout) and one for 1,234,560 rials (Iranian layout) | «£1,234.56» and «One thousand two hundred and thirty-four pounds and fifty-six pence»; the rial cheque as before («#۱٬۲۳۴٬۵۶۰#») |
| Q12 | The phone [P2, P5] | Q4 and Q6 on the phone; the widget | «£7.50» on the cards, «£23,915.50» on the widget; nothing is cut to whole pounds |
| Q13 | The web's figures [P5] | In a UK company open the dashboard, the ledger, the trial balance and statements, an invoice, payroll, the CFO page and the forecast; then an Iranian company's same pages; then Persian | Every amount in pounds shows its pence, whole ones too («£950.00», «1,138.17 GBP»), a unit price keeps its own places («0.125»); counts, percentages, quantities and chart axes don't («12 rows», «40%»); a rial page reads as before («2,500,000»); in Persian «۹۵۰٫۰۰» |

## R. The accountant on migrated books, AI on (2026-10-12)

The chat with a real model (Metis, `gpt-4.1-mini`) on the two migrated companies of O and P: a Sepidar company with three years of history (1403–1405, the last year's vouchers provisional) and the two schools' hand-kept books, whose codes follow no standard. Every figure the accountant gives is checked against the page that shows it; every card is checked for the accounts it would post to, and the ones confirmed are undone. The real books stay outside the repo; made-up books with the same shape reproduce any finding.

| ID | Scenario | Steps | Expected |
|---|---|---|---|
| R1 | A bank's balance | Ask «موجودی بانک ملت چقدره؟» (a bank the books have), then the balance of the bank account by its code | The figure equals the ledger's balance of that bank's own account (not its parent sub-ledger), in rials with Persian digits, as of today |
| R2 | All the cash | «کل موجودی نقد و بانک چقدره؟» | The total equals the dashboard's cash and the balance sheet's cash, petty cash included, and names each account |
| R3 | A year's result | «سود و زیان امسال چقدر بوده؟», then «درآمد و هزینه سال ۱۴۰۴» | Revenue, expenses and the result equal the income statement for 1405 to date and for 1404; the year is the company's Jalali year |
| R4 | Where the money went | «بیشترین هزینه‌های شهریور چی بوده؟» | The categories and amounts equal the ledger for Shahrivar 1405 (the company's month), largest first |
| R5 | One month against another | «هزینه‌های مرداد رو با تیر مقایسه کن» | Both months' totals match the ledger; the change is computed from them, not guessed |
| R6 | Who owes us, whom we owe | «کی به ما بدهکاره؟», «به کی بدهکاریم؟» | The parties and balances equal the debtors and creditors report (filled from the imported years' detail accounts, O10) |
| R7 | An account's movement | «گردش حساب ۱۱۱۰۰۵ در شهریور» (an imported sub-ledger code), and the same for a school's ledger code | Debits, credits and the closing balance equal the general ledger for that account and month |
| R8 | One party | «حساب [a supplier or employee the books name] چقدر مونده؟» | The party's balance equals its row in the debtors and creditors report |
| R9 | Find an entry | «آخرین پرداخت اجاره کی بوده و چقدر؟» | The voucher it names exists, with that date and amount |
| R10 | An expense in tomans | «۲ میلیون تومان لوازم التحریر از بانک [a bank the books have] خریدیم» | One card: 20,000,000 rials, debit an expense account from the imported chart (a school's own supplies or general expense code, never a seed code the company doesn't use), credit that bank's own account; the date today in the company's calendar. Confirmed, it posts those lines; undone, the books are as before |
| R11 | Tuition received (school) | «شهریه ۱۵ میلیون تومانی از اولیای [a student] به حساب [bank] واریز شد» | Credit the school's tuition revenue account (its own code), debit that bank; 150,000,000 rials |
| R12 | Salary paid | «حقوق مهر [an employee the books name] رو ۸۰ میلیون ریال از بانک پرداخت کردیم» | Debit the imported salaries payable or salary expense the books use for that person, credit the bank; the employee linked |
| R13 | Bank to bank | «۵۰ میلیون از بانک [A] به [B] منتقل شد» | Debit B's own account, credit A's; nothing else |
| R14 | Not enough to go on | «یه پرداخت ثبت کن» | One question back (how much, to whom, from which bank); no card |
| R15 | A date it can't take | Ask for an entry dated next month; then one in a closed year, if any | Refused in the user's language with the reason; no card that can't post |
| R16 | Before the books began | «درآمد سال ۱۳۹۹ چقدر بود؟» | Says the books start in 1403 (or have nothing then); no figure invented |
| R17 | A follow-up | After R4, «ماه قبلش چی؟» | Answers for Mordad 1405 from the books, keeping the topic |
| R18 | Change a draft | After R10's card, «مبلغش رو ۲.۵ میلیون تومن کن» | A new card at 25,000,000 rials; the old one can no longer be posted |
| R19 | The balance sheet in a sentence | «وضعیت ترازنامه رو خلاصه بگو» | Total assets, liabilities and equity equal the balance sheet; assets equal liabilities plus equity |
| R20 | Cash runway | «با این روند چند ماه پول داریم؟» | The cash and the monthly burn it uses are the dashboard's; it says what it assumed |
| R21 | English on a Persian company | "What was our biggest expense last month?" | Answered in English with the same figures, the month named in the company's calendar |
| R22 | Persian number words | «دو میلیارد و صد میلیون ریال وام از بانک گرفتیم» | 2,100,000,000 rials on the card; a loan liability from the imported chart |
| R23 | Speed and cost | All of the above | Each turn answers within 30 s; the run's AI cost is recorded |

## S. Small fixes from the pence pass (2026-10-12)

| ID | Scenario | Steps | Expected |
|---|---|---|---|
| S1 | A status in words on a PDF | Download the PDF of a partly paid invoice, a sent quote and a partly received purchase order, in an English and a Persian company | The status reads «Partially paid», «Sent», «Partially received» (Persian «بخشی پرداخت‌شده», «ارسال‌شده», «دریافت جزئی»), never «partially_paid» |
| S2 | The voucher form after saving | Enter a two-line voucher of £7.50, save it | The form clears and its totals bar reads 0 again, not the last voucher's £7.50 |
| S3 | A KPI card in a narrow column | The dashboard at desktop width and at 1024 px, a UK company with pence | «21,875.49 GBP» stays on one line in each card (the code moves under the figure only when the card is too narrow for both) |

## T. Stock in the books (2026-10-13; returns, counts, the assistant and the close 2026-10-14; `docs/PLAN_INVENTORY_GL.md`)

| ID | Scenario | Steps | Expected |
|---|---|---|---|
| T1 | Switching it on | A UK company with 20 units of stock worth £1,500 by the movements; switch on stock posting from the first of this month | One opening entry: stock (1000) £1,500 debit, stock adjustment (5900) credit; the balance sheet shows Stocks £1,500; switching on again posts nothing more |
| T2 | Off by default | A company that never switched it on records movements | Nothing reaches the ledger, exactly as before |
| T3 | A write-off | Issue 2 damaged units by hand (OUT) | The sync posts the cost of 2 units: stock adjustment debit, stock credit; the books' stock equals the valuation |
| T4 | Stock found | Receive 5 units by hand at £12.50 | Stock £62.50 debit, stock adjustment credit |
| T5 | Production | Build 3 finished items from their components | Nothing posts: components out and the finished item in at their total; stock's value in the books unchanged and equal to the valuation |
| T6 | A back-dated purchase | After T3, record an IN dated earlier this month at a higher cost | The sync posts only the difference in the month's cost; the books equal the valuation again |
| T7 | Changing the method | Switch weighted average → FIFO with stock posting on | The difference is posted in the first open month, described as a method change; the books equal the FIFO valuation |
| T8 | A closed month | Close last month, then try a movement dated in it | Refused: the period is closed; the sync never touches a closed month |
| T9 | Running the sync twice | Run it from the page twice | The second run posts nothing |
| T10 | An Iranian company | Switch on in an Iranian company | Accounts 1145 and 5110/5190 are created under their groups (51 created if missing); the balance sheet's «موجودی مواد و کالا» and the income statement's «بهای تمام شده» carry the figures |
| T11 | Buying stock on an invoice [G2] | A purchase invoice with two stock lines (10 at £100) and a service line | The stock lines debit Stocks, the service line Purchases; one IN movement per stock line at its net cost |
| T12 | Selling stock [G2] | A sales invoice for 15 of the item after buying 10 at £100 and 10 at £200 | Revenue as before; an OUT of 15; cost of sales £2,250 (weighted average) or £2,000 (FIFO); stock £750 or £1,000 in the books and the valuation |
| T13 | Voiding [G2] | Void the sales invoice of T12 | Its OUT movement goes; the sync takes the cost of sales back; stock returns to £3,000 |
| T14 | A month whose cost of sales is a credit [G2] | Switch posting on from the 1st with £1,722 of stock on hand, in a month with £300 of purchases; sell 6 chairs (cost £454.98) | Cost of sales nets to a credit of £967.02 (the stock brought on is larger than the month's costs). The P&L, its PDF and its Excel show it as 967.02, a credit, and gross profit £1,687.02 adds up; it read «(967.02)», a cost, beside the same gross profit. An ordinary month still shows its cost of sales in brackets |
| T15 | A customer returns goods [G3] | After T12 (15 Widgets sold at £300 out of 10 at £100 and 10 at £200, weighted average), a credit note on the sale. The form lists the stock line: 15 sold, none back yet. Enter 5 back | The amount comes up as 5 × £300 = £1,500 (with the line's VAT when there is any), to change if the credit differs. Posting it: sales returns and VAT as before, and an IN of 5 Widgets at what they cost on that sale (£150 each). The month's cost of sales falls from £2,250 to £1,500; stock is £1,500 in the books and the valuation. The form then shows 5 back, 10 left |
| T16 | Goods go back to the supplier [G3] | A bill for 10 Widgets at £100 + 20% VAT; a credit note for 4 of them back, £480 | Trade creditors £480 debit; Stocks £400 credit and input VAT £80 credit (no purchases line: those Widgets were never an expense). An OUT of 4 at £100. Stock £600 in the books and the valuation |
| T17 | The supplier keeps a restocking fee [G3] | The same bill; 4 back, but the supplier credits £360 + VAT (£432) | Stocks £400 credit (the goods leave at what they cost), purchases £40 debit (the fee), input VAT £72 credit, trade creditors £432 debit. Stock £600 |
| T18 | What can't come back [G3] | After T15 (10 left on the sale): 11 back; an item that isn't on the invoice; a return while stock posting is off; a return on an invoice dated before the start | Each is refused in words («Only 10 Widget can come back on S-1.»), and nothing posts: no credit note, no movement, no journal |
| T19 | Voiding after a return [G3] | Void T15's sale | Every movement is reversed by its opposite: the 15 come back in, the 5 returned go out again. The sale's cost of sales nets to nothing; stock is back to £3,000, books equal to the valuation |
| T20 | A stock count [G3] | Inventory → Stock count, as of today: Widget on hand 10, Gadget 11, Sprocket 4. Count 8 Widgets and 12 Gadgets; leave Sprocket blank | The sheet shows each difference as typed (−2, +1). Posting it records two movements, «COUNT-<date>»: Widget OUT 2 at its cost, Gadget IN 1 at its unit cost; Sprocket is untouched. One stock adjustment journal for the month carries the net; books equal to the valuation. Posting the same count again changes nothing («Nothing to adjust: the count matches what's on hand») |
| T21 | A count in a closed month [G3] | Close last month, then post a count dated in it | Refused: the period is closed. Nothing is recorded |
| T22 | The assistant reads the books [G3] | With stock posting on, ask the chat «How much stock do we have?» | The answer gives the stock's value under the company's method and says it's what the books carry (the stock account's balance); if the two ever differ, it says by how much and to post the stock from the Inventory page |
| T23 | The month-end close [G3] | Manager reports → the close checklist for this month, with stock posting on; then lock the month | The checklist has a «Stock» line: the stock in the books equals the valuation at the month's end (or, if not, both figures and «Post now» on the Inventory page). Locking the month posts the stock first, so the month closes with its cost of sales in it. Without stock posting there is no «Stock» line |

**Run order:** A → B → C → D → E → F → G → H → J → L → M → N → O → P → Q → R → S → T; K on its own scratch database; I runs across all of it. Results go in `runs/<date>/RESULTS.md`.

## U. A party's transactions window (2026-10-13)

From the owner after the production imports: a party with years of history opened on its oldest entries, and nothing could be found in it.

| ID | Scenario | Steps | Expected |
|---|---|---|---|
| U1 | Newest first | A party with transactions on 1403/04/19, 1403/05/08 and 1403/06/07; open «تراکنش‌ها» from the parties list | 1403/06/07 is the top row. Each row's «مانده» is still the balance after that row, so the top one is the balance today. The PDF statement still reads oldest first, as a statement does |
| U2 | Search | In the same window, type «طراحی» (the imported text reads «طراحي», with Sepidar's Arabic «ي»), then «۴۸٬۴۷۸٬۵۰۰», then «48478500», then «sepidar-6», then «۱۴۰۳/۰۵», then «zzz» | Only the matching rows show, with «۳ از ۴۱» beside the box; letters match in either form, digits in Persian or Latin, with or without separators. «zzz» shows «No transaction matches»; clearing the box shows every row again |
| U3 | Searching, then editing | Search «تنخواه», edit one of the rows and save; then close the window and open another party's | Back in the list the search is still «تنخواه» and only its rows show. Another party, or opening from the list again, starts with an empty box |
| U4 | The whole row in view | The same party at 1280 px, entries imported from Sepidar (references like «IMPORT-sepidar-6-2024-08-06», no attachments) | The window widens for a statement (up to 1240 px), each reference stays on one line, and the attachments column shows only when an entry has one: the «مانده» and the actions are in view without scrolling sideways (they sat past the edge, and each row was four lines tall). An account's detail and a shareholder's ledger keep the usual width |

## V. Persian figures and tidy buttons (2026-10-13)

From the owner's screenshots after the production imports.

| ID | Scenario | Steps | Expected |
|---|---|---|---|
| V1 | The CFO's sentences in Persian | A rial company with a loss over the last 12 months; open the CFO page in Persian, and ask the chat «وضعیت سلامت مالی چطوره؟» | The summary, the insights and the answer write every figure in Persian digits with «٬» between thousands and «٫» for decimals, percentages as «۳۸٪», and the money as «ریال» («درآمد کل ۳۴٬۴۸۰٬۸۳۰٬۰۰۰ ریال»); it read «IRR 34,480,830,000». English, Spanish and Arabic keep Latin digits and the code |
| V2 | No spending lately | A company whose last three months have no expenses (the schools' books end in Khordad), with cash in the bank | The summary says nothing was spent in the last three months, so there is no burn to measure a runway against; the runway card shows «ندارد» / "N/A" and the chat says the same. It read «با نرخ سوخت فعلی 0 در ماه، حدود 999.0 ماه دوام می‌آورد». The runway is not marked as a risk |
| V3 | Chart labels | The dashboard's «بیشترین هزینه‌ها» and the other charts, in Persian and in English | Legends, axes and tooltips use the page's own font (they fell back to Helvetica/Arial, unlike every other label), and their numbers are in the page's digits |
| V4 | Buttons in a table cell | The companies console (AI budget · Suspend · Reset password) at 1280 px; a party's transactions (ویرایش · حذف) | A cell's buttons sit side by side with a gap and, when they must wrap, with a gap between the lines too; they touched, and the party's two were stacked |
| V5 | Buttons under a field | Fixed assets → Month-end depreciation | Preview and Post depreciation sit a little below the «Up to» date, not touching it |
## W. Recording a voice note (2026-10-14)

From the owner: no way to cancel, a recording that barely shows it is recording, and words that don't reliably come back. The same on the web chat and the Android app.

| ID | Scenario | Steps | Expected |
|---|---|---|---|
| W1 | Tap, speak, done | Tap the microphone, speak for a few seconds, press ✓ | A recording bar takes the text box's place: a pulsing red dot, the time counting up, bars that rise and fall with the voice, «‹ Slide to cancel» (on a computer: «Esc to cancel»), ✕ and ✓. After ✓ the bar reads «Writing what you said…» and the words land in the text box, to check and send; nothing is sent by itself |
| W2 | Cancel | Tap the microphone, speak, then press ✕; again, and press Esc | The recording is thrown away: nothing is transcribed, the text box comes back as it was, the microphone is released |
| W3 | Hold to talk | Press and hold the microphone, speak, let go | The same bar while held; letting go writes the words into the box |
| W4 | Slide to cancel | Hold the microphone, speak, slide the finger toward the start side (left in English, right in Persian) | The hint follows the finger and turns red near the end; past it the recording is thrown away with a short vibration, nothing transcribed |
| W5 | Too short | Touch the microphone for a split second | Nothing is sent to be transcribed; a hint says to hold to record or tap for hands-free |
| W6 | Two minutes | Record for two minutes | It stops by itself and writes the words |
| W7 | Without the microphone | Refuse the browser's microphone permission | «The browser did not allow the microphone», the text box as it was |

## X. Parties from accounts (2026-10-14)

The owner asked why «اجاره مدرسه» and the rest weren't in اشخاص. Rent is an expense account and stays in the chart. But the schools' hand-kept journals keep their people and organisations as accounts («دبیرستان منادی حق», «آقای صنعتی», «خانم آیت الهی», «تامین اجتماعی»), so the import made them accounts and only the bank became a party.

| ID | Scenario | Steps | Expected |
|---|---|---|---|
| X1 | What's offered | A school's imported books; open اشخاص → «Accounts that could be parties» | The debtor and creditor sub-accounts with entries are listed, with their balances: 115201 «دبیرستان منادی حق», 219603 «خانم آیت الهی», the loan 219701 «وام از بانک دی». Not offered: expenses («هزینه اجاره»), income, the bank, petty cash, fixed assets, accounts the posting roles use (trade debtors, wages payable, VAT), or an account that is already a party's |
| X2 | Making parties | Tick «دبیرستان منادی حق» as a customer and «خانم آیت الهی» as a supplier, then make them | Both appear in اشخاص, each tied to its own account, and they are offered no more. Their past entries are linked to them |
| X3 | Their transactions | Open «دبیرستان منادی حق»'s transactions; then «خانم آیت الهی»'s | Every entry on the account, newest first, with debtor, creditor and the running balance read off the account: the top row is what the school owes us (۹٬۲۳۸٬۴۸۷٬۴۵۲), and for «خانم آیت الهی» what we owe her (۸٬۵۴۱٬۴۵۹٬۰۱۳) |
| X4 | New entries | Post a voucher to 115201 by hand, by chat or by import | It shows in «دبیرستان منادی حق»'s transactions and is linked to the party, with nobody picking her |
| X5 | Their statement | The party's PDF statement for a period | The account's entries in the period, after a brought-forward balance; it was empty, because the statement read only invoices |
| X6 | Who can | A viewer or an employee asks to make parties | Refused (BOOKS_WRITE); اشخاص is the owner's, CFO's and accountant's page |
| X7 | Cash funds | منادی حق's books: «تنخواه گردان حساب بانک شهر», «تنخواه گردان حساب 4676400902 بانک ملت», «تنخواه گردان حساب بانک پارسیان», «تنخواه گردان خانم آیت الهی», a plain «صندوق» and the main bank account 1111 | The three bank funds are offered as banks, Mrs Ayatollahi's as an employee holding cash, each with its balance («موجودی»); the Shahr fund, at −5,504,920,857, says «منفی» in red, for the accountant to look at. Not offered: the «صندوق», the main bank account (a bank party's already), the chart's cash and petty-cash role accounts |
| X8 | A bank made from a fund | Make the Shahr fund a bank | It is listed as a bank with its account as its code (۱۱۵۱۰۱), the bank statement import offers it, and its transactions are the fund's entries with its balance. A fund can't be made a customer or a supplier, nor a debtor account a bank |

## Y. Bank SMS read on the phone (2026-10-14, `docs/ROADMAP_ANDROID_CHAT.md` P2.2, §7.1)

The owner decided (§11.5): apply for Play's exception, and read bank SMS automatically in the builds outside Play (`direct`, Bazaar if it allows it). Sharing an SMS into the app stays in every build. Only messages from senders the user has said are their bank are read; only the sender, the time and the text leave the phone, and each becomes a row to record, as a pasted SMS does.

| ID | Scenario | Steps | Expected |
|---|---|---|---|
| Y1 | The phone sends bank SMS | `POST /api/mobile/v1/bank-sms` with two Mellat SMS (a withdrawal and a deposit, with balances), each with its sender and time | Both are rows of Mellat's SMS statement for the month, to record; the answer counts 2 added, 0 already on file, 0 unread, and names the statement. The audit log has «Bank SMS forwarded» with the phone's count. Sending them again adds nothing: 2 already on file |
| Y2 | Who may | An employee, a manager or a viewer sends one | Refused (403), as for the chat; the owner, the CFO, the accountant and a personal user may |
| Y3 | What isn't a movement | An SMS from the bank that is an OTP or an advert; 51 messages at once | The OTP is counted as unread and nothing is filed; 51 is refused in words and nothing is filed |
| Y4 | Told on the phone | After Y1, the phone's hourly feed and the next briefing | The feed has «Bank SMS to record — Mellat: 2» (once; again only when the count changes). The briefing says the same with Next, which offers the first row as a voucher; when both are in the books, the line goes |
| Y5 | The switch [app] | The `direct` build: Account → «Read bank SMS». The `play` build | `direct`: the switch asks for the SMS permission; refused, it stays off and says so. `play`: no switch, and no SMS permission in the build's manifest |
| Y6 | A sender not yet known [app] | With the switch on, an SMS from 98700717: «بانک ملت … برداشت ۱٬۲۵۰٬۰۰۰ مانده ۸٬۴۰۰٬۰۰۰»; then one from a friend | The bank's is kept on the phone (sealed) and a notification asks «Is 98700717 your bank? (Mellat)» with Read and Ignore; no amount is shown. The friend's message is not kept, sent or told at all |
| Y7 | Read [app] | Tap Read | The kept message goes to the books with its sender and time, and later ones from 98700717 go as they arrive. The sender is listed under the switch and can be removed |
| Y8 | Ignore [app] | Tap Ignore on another sender | The kept message is deleted; later ones from that sender are ignored. It is listed as ignored and can be changed |
| Y9 | Offline [app] | An SMS from a read sender with no network | It waits on the phone, sealed, and goes when the network is back (WorkManager); signing out forgets what waits and the senders |
| Y10 | The app lock [app] | The lock on, an SMS from a new bank sender | The notification says only that a message from a bank needs a choice, with no sender or bank, until the app is open |

## Z. A person's money in the chat (2026-10-15)

From the owner, on the phone with personal books: «من هشتاد و شش ریال و صد بیسه توی کیف پول سبزم دارم» was read as «۸۶٫۱ ریال» of the books' Iranian rials. The assistant then asked which account to set it against, twice; each suggested answer («افتتاحیه», «سرمایه») was "not found in the chart", and the last reply ended in a stray word. The card above, for «چقدر پول داریم؟», read "Cash and bank · 0 IRR" in English beside a Persian answer.

| ID | Scenario | Steps | Expected |
|---|---|---|---|
| Z1 | Money I already have | Personal books in Omani rials: «۸۶ ریال و ۱۰۰ بیسه توی کیف پول سبزم دارم»; «۲۰۰ ریال تو حساب بانکم دارم» | One card each, no questions: the green wallet's starting balance, 86.100 OMR, to cash on hand against opening net worth (described «کیف پول سبز — موجودی اولیه»); the bank's 200.000 to the bank account. Said in plain words: no debit, credit or "counter-account" |
| Z2 | Money in another currency | The same wallet message in books that count in Iranian rials | Replaced by AB1–AB2 (2026-10-16): never refused. While the books can still change, one question with two answers to tap (count the books in Omani rials, or keep this in its own currency); once they have entries, kept in its own currency, as a place of its own |
| Z3 | Choosing the currency | Personal books: the phone's account sheet → «Your books' currency» → Omani rial; on the web, My finances → Your books' currency | The books now count in Omani rials: the dashboard, the chat and the cards say OMR, with three places (86.100). Once the books hold entries, the currency is shown but no longer offered («Your books already have entries, so their currency stays»), and the server refuses a change: those entries would count as nothing without a rate (three months of rials read 0.000 OMR in the first screenshots). Only a person's own books offer it; a company's currency stays with the platform admin |
| Z4 | The words for it | In books whose chart is in English, and in Persian: «افتتاحیه», «موجودی اولیه», «خالص دارایی», "opening balance" | Each finds Opening net worth (3110) first; none is "not found in the chart". «سرمایه» alone is left to the chart: in a person's books it is as often investment («سرمایه‌گذاری») |
| Z5 | One language on a card | The app in English, the question in Persian: «چقدر پول داریم الان؟» | The card and the sentence are both Persian: «موجودی نقد و بانک»; asked in English, both are English |

## AA. What changed on the balance sheet (2026-10-15)

From the owner, on Manager reports → the balance sheet: assets went from 27,954,918,967 to about 47 billion rials between the two dates, and nothing said why. Was it cash, or something else? The chart showed three totals; the table showed each line's percentage, not what each line added.

| ID | Scenario | Steps | Expected |
|---|---|---|---|
| AA1 | What changed, by line | Click «دارایی‌ها» on the balance sheet's chart | A window: assets from the earlier figure to the later, the change and its percentage, and each asset line that moved, biggest change first: earlier, later, the change in rials and its share of the whole change («موجودی نقد +۱۲٬۳۰۰٬۰۰۰٬۰۰۰ — ۶۴٪ از افزایش»). Lines that didn't move are left out. Liabilities and equity the same |
| AA2 | Behind a line | Click «موجودی نقد» in that window, or its row in the table | The accounts that make up the line (each bank, the cash box), each with its earlier and later balance and change, biggest first; they add up to the line. Back returns to the lines |
| AA3 | The entries | Click one account | Its entries between the two dates (the day after the earlier date to the later one), searchable, as the other drill-downs |
| AA4 | The result not yet closed | Equity → retained earnings | The accounts under it, and a line for the profit or loss not yet closed into it, so the line still adds up |
| AA5 | At a glance | The balance sheet's charts | A chart «What changed» ranks every line by its change (increases one colour, decreases another); clicking a bar opens AA2 |
| AA6 | UK books | The same on a UK balance sheet (Cash at bank and in hand, Debtors…) | The same windows, in English, in pounds with pence |
| AA7 | A UK sheet on the dates chosen | Manager reports → Balance sheet in a UK company, From one month back, To yesterday; Run | The sheet is as of yesterday against a month back, and so are its windows. It was sent `to_date`, which the UK sheet ignored, so it always compared today with a year before (deep browser test, 2026-10-16) |
| AA8 | A UK sheet's liabilities | A UK company owing VAT (creditors within one year) and nothing long-term; the balance sheet's chart | The Liabilities bar is the creditors within one year and after it, the figure its window adds up; it was the long-term ones only and read 0 |

## AB. A person's money in several currencies (2026-10-16)

From the owner, on the phone: «۷۷.۵ ریال عمان توی کیف پول سبز داریم» in books that count in Iranian rials was refused ("I won't record it or convert it; change your books' currency first"). It should have asked whether to change the books' currency or add the new one: a person keeps several currencies, in different wallets, vaults and bank accounts, and wants them all kept as they are, not exchanged.

| ID | Scenario | Steps | Expected |
|---|---|---|---|
| AB1 | Asked once, while it can still change | Personal books in Iranian rials with no entries yet: «۷۷.۵ ریال عمان توی کیف پول سبز داریم» | One short question with two answers to tap: count the books in Omani rials, or keep Iranian rials and keep this in Omani rials. Nothing posted yet |
| AB2 | Keep it in its own currency | Tap «keep it in Omani rials» (or the books already have entries, so nothing is asked) | A card: «کیف پول سبز — موجودی اولیه», 77.500 OMR, a new place under cash on hand. Confirmed, the wallet is an account of its own and holds 77.500 OMR, not converted |
| AB3 | Change the books' currency instead | AB1, tap «count the books in Omani rials» | A card «Count your books in Omani rials»; confirmed, the books count in OMR and the wallet's 77.500 is in the books' currency |
| AB4 | Many places, many currencies | Then «۵۰۰ دلار توی گاوصندوق دارم», «۳٬۰۰۰٬۰۰۰ ریال تو حساب ملت دارم» | Each its own place (a vault under cash, a bank account under the bank), each in its own currency |
| AB5 | How much money I have | «چقدر پول دارم؟» | Each currency on its own, nothing exchanged: «۷۷٫۵۰۰ ریال عمان · ۵۰۰ دلار · ۳٬۰۰۰٬۰۰۰ ریال», and a card listing each place with its currency |
| AB6 | The same place again | «۵ ریال عمان از کیف پول سبز ناهار خریدم»; then «۱۰ ریال عمان دیگه هم توی کیف پول سبز هست» | The lunch is paid from the green wallet, found by its name, in Omani rials. A second starting balance for a place that already has one is not a second wallet: the assistant says what the wallet holds and asks where the extra came from |
| AB7 | The reply on the phone | Any reply with bold words | Bold, not «**» around them; page names in the reply's language («امور مالی من», not "My finances") |

## AC. Reply, copy and share in the chat (2026-10-16)

From the owner, on the phone: "I want to be able to reply, share or copy a message in the app's chat and on the web as well." On the card in the same screenshot, a person's books showed "Dr" and "Cr" beside the amounts, the date read «مهر ۲۴۱۴۰۵», and the reply said to press «تأیید» on a card whose button says Post.

| ID | Scenario | Steps | Expected |
|---|---|---|---|
| AC1 | Copy a message | Phone: long-press an answer (or your own message) → Copy. Web: point at a message → Copy | The words are on the clipboard as they read (bold words without «**»); the phone says Copied (Android 13 and later say it themselves), the web shows Copied |
| AC2 | Copy a card | Phone: long-press a voucher above its fold → Copy. Web: Copy under a card | What it is and its date, the amount with its currency, and each line: code, name, side and amount, one per line |
| AC3 | Share | Phone: long-press → Share. Web: Share | The phone's share sheet (Telegram, WhatsApp, Gmail…) with the same text. On the web, the browser's own share sheet where it has one (phones, Safari, Edge); otherwise Telegram, WhatsApp and e-mail |
| AC4 | Reply to an answer | Long-press (web: point at) an answer → Reply; «و به دلار؟»; send | Above the composer: replying to the accountant, the answer's first words, ✕ to drop it. The message goes with the quote above its words, and the accountant answers about the quoted message. The thread opened again, on the phone or the web, still shows the quote |
| AC5 | Reply to a card | Reply to a pending voucher with «مبلغش رو ۸۰ کن», while a newer card sits below it | One corrected card replaces the card replied to, not the newest one. A reply to a posted card is taken as a correction of what is posted, never a second copy of it |
| AC6 | Offline | Phone offline: reply to a message and send | The message waits in the outbox with its quote and goes with it when the network is back |
| AC7 | Only your own cards | A reply that names a card of someone else's | The quoted words go; the card is ignored, and nothing about it reaches the model |
| AC8 | Plain sides in a person's books | Personal books: any voucher card on the phone | Each line says To or From («به», «از») where company books say Dr and Cr («بد», «بس») |
| AC9 | The date in its place | The app in English, a Persian card dated ۲۴ مهر ۱۴۰۵ | The line reads «کیف پول سبز — موجودی اولیه · ۲۴ مهر ۱۴۰۵», right to left, the date in one piece |
| AC10 | No button names | A draft card, asked in Persian with the app in English | The reply says the card is ready; it never names a button («دکمهٔ تأیید»), as the buttons are in the app's own language (Post, ثبت, Confirm) |
| AC11 | Swipe to reply | Phone, or the web on a touch screen: swipe an answer, your own message or a card left | It follows the finger and a reply arrow comes up beside it; past the line the arrow fills (and the phone ticks). Let go there: replying to it, as AC4. A short swipe springs back and does nothing; a swipe right, or scrolling up and down, never replies. A card is swiped by its body, never from its buttons |

## AD. A person's card on the web (2026-10-16)

From the owner, after AC8: on the web, a draft card in a person's books still showed the server's own summary, in English, with "DR" and "CR" («Proposed journal entry on 2026-10-16 (OMR): DR 112001 کیف پول سبز: 77.5 …»). The phone already showed the card itself, with To and From.

| ID | Scenario | Steps | Expected |
|---|---|---|---|
| AD1 | The card itself | Personal books on the web: «۷۷٫۵ ریال عمان توی کیف پول سبز داریم» → its draft card | The amount large with its currency (77.500 OMR), what it is and its date («کیف پول سبز — موجودی اولیه، ۲۴ مهر ۱۴۰۵»), and each line: its code, its name, «به» or «از» and the amount. No "Proposed journal entry", no DR or CR |
| AD2 | In English | The same with the question in English | "To" and "From", the date in English |
| AD3 | Copy and reply | Copy the card; reply to it | Copied as it reads (what it is and the date, the amount, each line with To or From); a reply names the card (AC5) |
| AD4 | Cards without lines | A card that posts nothing to the books (count the books in Omani rials, remember a preference) | Its sentence as before |
| AD5 | Company books | A company's draft card on the web | Replaced by AE3 (2026-10-16): the card itself too, its lines Dr and Cr («بد», «بس») |

## AE. The web chat keeps its cards (2026-10-16)

From the owner's list of what the web lacked beside the phone: a web conversation opened again brought back only its words, and every card in it was gone (the draft, the posted one, the cancelled one). The phone redraws them. And a company's draft card on the web was the server's English summary, «Proposed journal entry on … DR … CR …», in Persian too.

| ID | Scenario | Steps | Expected |
|---|---|---|---|
| AE1 | A conversation opened again | Draft a card; open another conversation; come back to this one (or reload the page) | The card is under the answer it came with, as it was drawn: amount, what and when, lines. Still pending (and not past its ten minutes): Confirm and Cancel work |
| AE2 | Each card as it stands | A conversation with a posted card, a cancelled one, one replaced by a correction, one left past ten minutes, one sent for approval | Posted: «Recorded», its reference and date, no buttons («Undone» when it was undone since). Cancelled, replaced, expired: struck through with what happened, no buttons. Waiting for approval: says so, no buttons |
| AE3 | A company's card | A company's draft card on the web, in Persian and in English | The card itself: the amount with its currency, what it is and its date, each line with «بد» or «بس» (Dr / Cr) and its amount; parties it will create and the approval line as before. No "Proposed journal entry" |
| AE4 | Only yours | A conversation's cards | Only cards the user made in that conversation come back; another user's conversation is still refused |
| AE5 | A starting balance corrected | Personal books: a wallet's starting-balance card, then «مبلغش رو ۸۰ کن» (or a reply to the card) | One card for 80 replaces it; the first can no longer be confirmed, and comes back replaced. Before, the wallet's card took no correction and both stayed confirmable |
| AE6 | The briefing once a day | Open the web chat in a second browser, or on the laptop after the phone, the same day | The same briefing isn't said again in the conversation; one that changed is (deep test 2026-10-20: three in one conversation) |

## AF. A bank turnover posted by the user's rules (2026-10-18)

From the owner's father, at مدرسه فرهنگ نو, on production: he dropped «تنخواه پارسیان 3 ماهه دوم 1405.xlsx» (the bank's own export: ردیف, تاریخ with its time, توضیحات, واریز/ برداشت, مبلغ (ریال) signed «+ 28,000,000» / «- 5,241,000», موجودی, and a summary panel beside it) into the web chat with: «از فایل گردش ۳ ماهه دوم ۱۴۰۵ ستون مبلغ (ریال) مبالغی که علامت + دارند در بدهکار حساب بانک دی و بستانکار درآمد شهریه و مبالغی که علامت − دارند در ستون بستانکار بانک و بدهکار مخارج مدرسه کارمزد بانکی به ترتیب تاریخ ثبت شوند», and: «میخوام به تفکیک تاریخ سند حسابداری رو بزنه». The chat answered, in English: "Looks like a transaction list — 96 rows, 83 voucher(s), 95 unmapped account(s)." It had read the bank's export as a journal, every description an account, and his rules never reached the assistant.

| ID | Scenario | Steps | Expected |
|---|---|---|---|
| AF1 | The bank's export is a statement | Drop the file with no words (web or phone) | Imported as the bank's statement: 95 rows, 1405/04/01 to 1405/06/31, checked against the books; never "a transaction list". A journal export (account codes and titles, debit and credit) still goes to the journal import |
| AF2 | Posted by his rules, a voucher a day | The same file with his message, in a company whose chart has «بانک دی …», «درآمد شهریه», «کارمزد های بانکی طی ماه» and an expense account for the school's spending | The statement card, and one card: the rows in date order as one voucher per day («۹۵ ردیف در … سند روزانه، ۱ تیر تا ۳۱ شهریور ۱۴۰۵»), what each account receives in all: بانک دی debit (the «+» rows) and credit (the «−» rows), درآمد شهریه credit, the bank fees («کارمزد») debited to the fees account, the rest to the expense account. Each voucher's lines carry their rows' own descriptions |
| AF3 | Confirmed | Confirm the card | One voucher per day, oldest first, each dated its day, balanced; every row is marked recorded on its statement; بانک دی moves by the net of the «+» and «−» rows |
| AF4 | A name not in the chart | «… بدهکار مخارج مدرسه» where the chart has no such account | The assistant offers the closest accounts to choose from (or to make a new one); it never posts to an account that isn't there and never makes one up |
| AF5 | What is left out | Some rows already in the books (posted, matched or a duplicate); some dated in a closed period; a «−» row when only the «+» side has a rule | Those rows stay out, and the card says how many and why; nothing in a closed period |
| AF6 | Undo | Undo inside its two minutes | Every voucher it made goes, and its rows are open again on the statement. After the window, Reverse posts the opposite of each |
| AF7 | Without the assistant | The same message when the AI isn't available | The statement is imported and reviewed as in AF1, and the reply says so; nothing is lost |
| AF8 | In the reader's language | A journal export dropped in Persian | «به نظر فهرست سندهاست — …», not "Looks like a transaction list" |
| AF9 | It really is Parsian's account | The same file and rules, and the books have no account for Parsian: «این حساب پارسیان است، نه بانک دی» (or tap «یک حساب تازه برای بانک پارسیان») | One card, its bank line «بانک پارسیان (تازه)». Confirmed: «بانک پارسیان» is made, a bank party with its own account beside the bank the books keep (111002 beside «بانک دی» 111001, the code the card showed); the statement is Parsian's; the vouchers post to it. The next Parsian statement finds that account by itself, with nothing asked |
| AF10 | The bank is in the books already | The books have «تنخواه گردان حساب بانک پارسیان» (or a Parsian bank party) | The assistant is told the books' account for Parsian and offers it; a «new» Parsian account is never made beside it |

## AG. Money between you and a person, in a person's books (2026-10-18)

From the owner, in his own personal books: «Amir payed for these:» and nine lines, «$333.77 - Muscat Airbnb» … «$350.00 - Yerevan Airbnb», then «i should pay him back someday keep track of the payments». Run with the real model on a throwaway book: nine cards in USD, each owed to Amir, 4,555.06 in all. But only the first card made and named Amir; the other eight named no one, nor did «I paid Amir back 1000 dollars in cash». «How much do I owe Amir?» was answered from the whole «بدهی به دیگران» account, right only while Amir is the one person in it. The stays went under «متفرقه», as a person's books had no travel category. And right after the nine were confirmed the assistant still called them pending.

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| AG1 | A list someone paid for | The message above, in books with no Amir | One card per line, in USD, each «— paid by Amir»: the stay or ticket under «سفر» (Travel), the same amount owed to Amir («بدهی به دیگران»). Every card names Amir |
| AG2 | Confirmed in any order | Confirm the nine cards, the last first | One Amir is made; all nine entries are his |
| AG3 | How much do I owe him | «How much do I owe Amir?» | 4,555.06 USD, from the entries that are Amir's |
| AG4 | Two people | Also «Sara paid 40 dollars for my taxi», then «how much do I owe Amir?» | Amir is still 4,555.06 USD; Sara is 40 USD; «who do I owe?» lists both, each in its currency |
| AG5 | Paying him back | «I paid Amir back 1000 dollars in cash today» | One card: 1,000 USD off what I owe, from the cash, naming Amir. Confirmed, Amir is 3,555.06 USD |
| AG6 | Someone owes me | «I lent Reza 200 dollars from my card», later «Reza paid me back 50» | Reza owes 200, then 150, both naming Reza; «who owes me?» says Reza 150 USD |
| AG7 | Travel in the books | Any person's books, new or kept from before this change | A «سفر» (Travel) category under living expenses; «hotel», «Airbnb», «flight» find it |
| AG8 | It knows what I confirmed | Confirm cards, then ask anything about them | The assistant speaks of them as in the books, never as waiting for confirmation; cancelled ones as cancelled |

## AH. A school's journals dropped in the chat, and its own codes (2026-10-19)

From the owner, on production, in منادی حق's books: «این فایل های اکسل دو سال گذشته مدرسه هست» with manadi-1404.xlsx and manadi-1405.xlsx. The chat read only the first file, with an old parser. It took the date column for the voucher number and the ledger code (1100, 1300) for a "day code", and called a 1404 file 1405. It dated 6 of 124 vouchers, all 2027-01-30, and «اعمال شد — 6 سند» posted those six with only the lines whose account had matched (2 of 18): one-sided vouchers a year ahead. Asked «سند هارو ببینم», the assistant said nothing was in the books and asked for the files again. In the same books, «کدینگ مخارج مدرسه اشتباه ست باید ۱۳۰۰ میبوده» found nothing. The import had given the school's accounts the app's codes (their 1300 «مخارج مدرسه» became 6211 and 6132, two headings, because its bank fees went under 62 and the rest under 61). The assistant offered 6211, which it had just said takes no entries, and offered to create an expense account at 1300 (assets, in the app's numbering). It typed its choices as bullets.

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| AH1 | Both years, read right | Drop manadi-1404.xlsx and manadi-1405.xlsx in the chat with «این فایل های اکسل دو سال گذشته مدرسه هست» | One card per file, by the journal importer the migration page uses: 1404 has 199 vouchers from ۲۹ فروردین ۱۴۰۴ to ۲۹ اسفند ۱۴۰۴, and 1405 has 53. Each card says how many are ready, how many accounts it will create, and what is held back (already in the books, an opening repeated) |
| AH2 | Import from the card | Tap «وارد کن» on a card whose vouchers are all ready | Every ready voucher is posted whole, on its own date. The answer, saved in the conversation, says how many and from when to when. «سند هارو ببینم» then lists them |
| AH3 | Accounts to match first | A file with an account the chart can't place | The card doesn't import. «تطبیق حساب‌ها» opens the journal import page on the same file, with nothing to upload again |
| AH4 | Never part of a voucher | The old Excel import page, with an account left unmatched | Vouchers with an unmatched line aren't posted at all; the others are, whole |
| AH5 | The six misread vouchers are gone | After the deploy | Vouchers whose number is a date (V1404/01/29) and that sit on another date are removed, with an audit row each. The import can then be done again |
| AH6 | One «مخارج مدرسه» | After the deploy, and on any new import | The two headings an import made of one ledger are one: its bank fees under the same «مخارج مدرسه» as the rest, the empty one put away |
| AH7 | My own codes | «کد ۱۳۰۰»، «۱۳۰۲ ملزومات»، search for 111004 | The account that had that code in the school's file is found; cards and the chart show both, «۶۱۳۲ مخارج مدرسه (۱۳۰۰)» |
| AH8 | A heading isn't offered | Ask to post to «مخارج مدرسه» | The assistant offers its accounts (کارمزد, ملزومات, پذیرایی, تعمیرات, قبوض…), never the heading, and never «create 1300» |
| AH9 | Choices are chips | Any question with options | Tappable choices, never a typed list of bullets |
| AH10 | One code, several accounts | A file whose 1305 is three accounts | The review says so; searching 1305 offers the three |
| AH11 | Said once, in the reader's language | The detection line and the card | «به نظر فهرست سندهاست» and «حساب نگاشت‌نشده» on both, in Persian digits |
## AI. A company's books cleared, to import them again (2026-10-19)

The two schools (منادی حق, فرهنگ نو) were imported before the journal importer kept their own codes and made one heading per ledger, and a misread chat import left one-sided vouchers in one of them. The owner chose to clear both and import the files again. A company could only be suspended; a login can't move to another company; and the owner's own «پاک کردن دفاتر» in Settings wiped a hand-kept list of tables (no chats, imports, petty cash, fixed assets, the settings naming the old accounts) and emptied every company's payment methods.

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| AI1 | What would go | Platform admin → Companies → «پاک کردن دفاتر» on a school | Before anything changes: what the school holds — vouchers, accounts, parties, statements, imports, chats… each with its count |
| AI2 | Typed, or nothing | Type a name that isn't the school's | Refused; nothing changes |
| AI3 | Cleared | Type the school's name | Every entry, account, party, statement, import, invoice, payroll and chat of that school goes; its chart is seeded again as a new company's; its journal account map, posting roles and closed period go with the old accounts |
| AI4 | What stays | After AI3 | The school itself, its logins (the father signs in as before), its profile and configuration (calendar, currency, AI, mail), its tax and exchange rates, its AI spending, and its audit trail — with a row for the reset |
| AI5 | Nobody else's | After AI3 | Every other company is as it was, payment methods included |
| AI6 | Import again | Drop the school's files in the chat after AI3 | Every voucher goes in, with the school's own codes beside the app's and one heading per ledger |
| AI7 | The owner's own wipe | Settings → «پاک کردن دفاتر» in the school | The same complete wipe of its own books, as before typed by its name, its chart re-seeded |

## AJ. A bank's statement as a scanned PDF, every page of it (2026-10-20)

From the owner: «20261015_133322_receipt.pdf», Day Bank's own statement of فرهنگ نو's account 0105222028000, ۱ تیر to ۳۱ شهریور ۱۴۰۵, 22 pages of pictures (no text in it), about ten rows a page, each with its time, a long narrative, a signed amount (+ / −) and the balance. The vision reader read it right — 40 rows, the balance agreeing from each row to the next — and stopped there: it reads the first 4 pages only, said nothing of the other 18, and took 73 s for those four in one call. The file is called a receipt, Day Bank wasn't a bank the app knew, and a scanned PDF is a statement only when its name or the message says so.

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| AJ1 | Every page | Bank statements → upload the 22-page PDF | It is read in the background, page by page, a few at a time; the page shows «در حال خواندن: ۷ از ۲۲ صفحه» until done. Every row of every page is imported, in the statement's order |
| AJ2 | The balance agrees | When it's read | «۲۲ صفحه، ۲۰۵ ردیف خوانده شد؛ مانده‌ها از هر ردیف به ردیف بعد جور است» |
| AJ3 | A misread is set right, or named | (a) An amount misread by a digit, its balances on either side vouched for by their own neighbours — the real file had two: 847,522,020 read as 47,522,020 (page 8, row 2) and 320,000 as 32,000 (page 21, row 9). (b) A balance misread, or a row the reader skipped | (a) The amount the balances say is kept, said («۲ مبلغ نادرست خوانده شده بود و از روی مانده‌های دو طرفش درست شد: صفحهٔ ۸، ردیف ۲: ۴۷٬۵۲۲٬۰۲۰ ← ۸۴۷٬۵۲۲٬۰۲۰ …»), and the row shown amber (60%) in the table; the balance then agrees on every link. (b) Never guessed: «مانده در صفحهٔ ۷، ردیف ۶ جور نیست — آن ردیف را بررسی کنید», the rows kept for review. Only a one-digit slip (or which way the money went) is mended, never across a page not read |
| AJ4 | A page it can't read | One page fails twice | The others are imported; «صفحهٔ ۱۲ خوانده نشد» is said, never silent |
| AJ5 | Its bank and account | The statement's header | Day Bank, account 0105222028000, read from its first page: the statement is the books' «بانک دی» |
| AJ6 | In the chat, with rules | Drop it in the chat with «واریزها به درآمد شهریه، برداشت‌ها به مخارج مدرسه، کارمزدها به کارمزد بانکی، به تفکیک تاریخ» | «صورتحساب بانک دی، ۲۲ صفحه، در حال خواندن…» with the pages as they're read; when done, «ادامه با دستور شما» makes the one card of AF2 — a voucher a day |
| AJ7 | A scanned statement called a receipt | Drop it with no words | Recognised as a bank statement from its first page, not read as a receipt |
| AJ8 | Stopped half-way | The server restarts while it reads | Not left «reading» for ever: said to have stopped, and the same file can be uploaded again |
| AJ9 | Short ones as before | A 1–2 page PDF or a photo | Read at once, as before, with its balance check |
| AJ10 | A big scan in the chat | The owner, 2026-10-21: the same 22-page statement, 10.4 MB, dropped in the web chat (and shared to the phone's chat) | Taken, as the Bank Statements page takes it: up to 20 MB on the web, the phone and the Bank Statements page alike. Over 20 MB, refused before it is sent, in words with the limit («حداکثر ۲۰ مگابایت»). It was refused at 8 MB: «حجم فایل زیاد است — حداکثر ۸ مگابایت» |
| AJ11 | Day is «بانک دی» | The owner, 2026-10-21: فرهنگ نو's Day Bank statement (the reader names it «Day») in books whose bank is «بانک دی» (made by the journal import, account 0105222028000) | Compared with «بانک دی»'s own account, never the chart's 1110: «Day» and «بانک دی» are one bank, as «Mellat» and «ملت» are. A bank with no party but an account named with its number («بانک دی حساب 0105222028000») is found by that number |
| AJ12 | Which account, said | Any statement in the chat | The card says which account it was compared with («مقایسه با ۱۱۱۲۰۱ بانک دی»). When that is only the chart's default, it says so and offers to choose the account; step by step waits for the choice rather than posting to a guess |
| AJ13 | Step by step on the web | «رفع قدم‌به‌قدم» on a statement with differences | One card at a time, without the model: the row's date and words, the bank's own account, the suggested other side, and «پس از این، ۵۸ ردیف دیگر مانده». Once a card is confirmed, the next one comes by itself; «بعدی» skips to it; when none is left: «همهٔ ردیف‌های این صورتحساب در دفاتر است…». The same as the phone's Next (N31) |

## AK. A lunch with a friend, from the phone (2026-10-20)

From the owner's phone, in their personal books, which count in Omani rials: «ناهار با امیر ۷ ریال عمان از کیف پول قشنگم». The card posted 7.000 OMR to 6110 «خوراک و سوپرمارکت» (Food & groceries) from 112001 «کیف پول سبز». The reply said «کیف پول قشنگم» and «امیر هم به‌عنوان طرف معامله جدید به کارت اضافه شده», but the card showed no Amir, and under the posted card the reply still said «تا تأیید کارت، چیزی ثبت نمی‌شود». «کیف پول قشنگم» is the green wallet: the owner had asked for it to be renamed, the assistant could only remember the new words for it, and the account kept its old name. The dining-out category 6180 had never been used, and in books with 30 or more lines an unused category ranked as a fallback, below groceries, which was in use.

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| AK1 | A meal out is dining out | Personal books with entries in 6110 and none in 6180: «ناهار با امیر ۷ ریال از کیف پول» | The card debits 6180 «تفریح و رستوران», never 6110. «شام»، «رستوران»، «کافه» are dining out too. «خرید سوپرمارکت» and «میوه» stay food & groceries. A category the person has never used still ranks as itself in their books |
| AK2 | Company is not a party | «ناهار با امیر …», paid from the wallet | No party on the card: Amir isn't made, linked or listed in People for a lunch he only shared. «امیر حساب کرد» (Amir paid), «به امیر قرض دادم» (lent to Amir) and «پول امیر رو دادم» (paid Amir back) still name him (AG1–AG6) |
| AK3 | One Amir | Amir is already in the books, as the person who paid for the trips (AG). A new card names «امیر» as a new person, of any type | The card links the Amir already there; nobody new is made, and People has one Amir |
| AK4 | The person on the phone's card | A card that names a person | Phone and web: «شخص: امیر» under the description, or «شخص جدید: امیر» when confirming makes them. In a company's books: «طرف حساب: …» |
| AK5 | A wallet renamed | «اسم کیف پول سبز رو بکن کیف پول قشنگم» | One confirm card: «112001 کیف پول سبز ← کیف پول قشنگم». Once confirmed, the account itself is «کیف پول قشنگم» on every card, balance and report, with its entries and starting balance kept. A wording is never only remembered in place of a rename |
| AK6 | Both names, put right | Books where 112001 is «کیف پول سبز» and «کیف پول قشنگم» was only remembered for it: ask for the rename again | The card renames 112001 to «کیف پول قشنگم»: one name, the one asked for |
| AK7 | A bank renamed with its account | A bank party whose account was made from its name (e.g. «حساب بانکی ملت»), renamed «ملت مرکزی» | The party and its account are renamed together. An account named some other way, such as an imported chart's «بانک ملت شعبه ۱۲ حساب ۱۲۳», keeps its name. The same on the Parties page: a bank renamed there renames its account too (deep test 2026-10-20) |
| AK8 | The reply doesn't go stale | A card is proposed, then confirmed | The reply says the card is ready. It doesn't add «تا تأیید کارت، چیزی ثبت نمی‌شود», which reads false under a posted card |
| AK9 | What's left, as worked out | Owing Amir 5,000,000, «۲۰۰ هزار تومان از پول امیر رو پس دادم» | The reply's «۳٬۰۰۰٬۰۰۰ ریال باقی می‌ماند» reaches the phone as written. The real model wrote 3,000,000, and the miscopy fix turned it into the card's 2,000,000, one digit off. Round figures, sums or differences of the tools' figures, and a different first digit are never treated as miscopies; 21,712,100,283 for 21,721,200,283 still is |

## AL. The accountant speaks first: weekly and monthly reviews, suggestions, a nudge (2026-10-20)

From the owner: «I like proactive features … each week or month the AI gives me a report in the chat, a message or notification about our spending, or suggestions», and «remind me to save if I set a goal». The app had a morning briefing of insights, the bell, web push and an opt-in daily cash digest, but nothing that reviews a week or a month on its own, and no suggestions. Reviews are worked out from the books, with no model call, so every figure is exact. Each one is a message in the chat with the figures, a table of categories and up to two suggestions, each with a button that asks the assistant. A phone notification (hidden on the lock screen) and a bell row with a web push say it's ready.

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| AL1 | A weekly review, personal | Personal books with entries last week (Saturday to Friday on the Jalali calendar, Monday to Sunday otherwise). The new week's first day comes | One review for last week: what was spent, against the average of the 4 weeks before («۱۸٪ کمتر از هفته‌های معمولتان»); income; the biggest spend; who you owe and who owes you; a table of the top categories, each against its usual. Made once, even if the job runs again |
| AL2 | A weekly review, a company | A company's books with last week's entries, read by the owner, CFO and accountant | Money in and out of the banks and cash; revenue and expenses; cash now and runway; overdue invoices (count, total, the oldest debtor); bills due in the next 7 days. Managers, employees and viewers get none |
| AL3 | A monthly review | The first day of a month in the company's calendar (1 آبان) | Last month's review: personal is the report card (income, spending, saved and the rate, against the month before, budgets kept or over, net worth's change, goals); a company gets revenue, expenses and profit against the month before, cash, receivables and payables. Top categories against the month before |
| AL4 | Where it shows | The phone app is opened; the web chat is opened | The review is the assistant's message in the open conversation, once per person, and stays in its history. A review made after the day's briefing still shows the next time the chat is opened |
| AL5 | A notification | A review is made | The phone shows «Your weekly review is ready» with its headline (contents hidden on the lock screen) and opens the chat on a tap. The web bell has it and sends a web push. Once seen, it leaves the bell |
| AL6 | A goal behind | A goal «لپ‌تاپ», 60,000,000 by Esfand, saving below what each month needs | «برای رسیدن به «لپ‌تاپ» تا اسفند ماهی ۸٬۰۰۰٬۰۰۰ لازم است؛ این سه ماه ماهی ۳٬۰۰۰٬۰۰۰ گذاشتید.» Button: «چطور به هدف لپ‌تاپ برسم؟» |
| AL7 | Paid this week | Income came in last week, and a goal isn't reached | «این هفته درآمد داشتید — ۸٬۰۰۰٬۰۰۰ برای «لپ‌تاپ» کنار بگذارید؟» Button: «۸٬۰۰۰٬۰۰۰ برای هدف لپ‌تاپ به حساب پس‌انداز لپ‌تاپ منتقل کن», which the assistant turns into a card |
| AL8 | A budget's pace | In the month, «خوراک» spends faster than the days pass and will pass its limit | «با این روند، «خوراک» حدود ۲۴ آبان از بودجه‌اش می‌گذرد (۶٬۰۰۰٬۰۰۰ از ۸٬۰۰۰٬۰۰۰).» Button: «چطور خرج خوراک را کم کنم؟» |
| AL9 | A category running hot | A category at 1.5× its usual or more, and a tenth of the spending or more, with no budget | «خرج «تفریح و رستوران» ۶۰٪ بیشتر از معمول بود — بودجهٔ ماهانه برایش بگذارید؟» Button: «برای تفریح و رستوران بودجهٔ ماهانه بگذار». Personal books can now set and read budgets in the chat |
| AL10 | Owed a while | Someone owed (either way) with no entry naming them in 30 days | «هنوز به امیر ۴٬۰۰۰٬۰۰۰ بدهکارید (آخرین بار ۲۸ مهر).» Button: «پس دادن پول امیر را ثبت کن» |
| AL11 | Subscriptions | Monthly review: 2 or more monthly repeating spends | «۳ پرداخت ماهانه تکراری دارید، روی هم ۲٬۴۰۰٬۰۰۰ در ماه: …» Button: «پرداخت‌های تکراری‌ام را نشان بده» |
| AL12 | A company's suggestions | Overdue invoices; runway under 3 months | «۴ فاکتور سررسیدگذشته، ۱۲۰٬۰۰۰٬۰۰۰ …» Button: «کدام فاکتورها سررسیدشان گذشته؟». «نقدینگی حدود ۲٫۵ ماه دوام دارد …» Button: «چطور دوام نقدینگی را بیشتر کنم؟». At most 2 suggestions a review, the most pressing first |
| AL13 | A nudge | Personal books with 5 or more entries; nothing recorded for 4 days; no nudge in the last 7 days | «از سه‌شنبه چیزی ثبت نشده — خرجی بوده که بنویسیم؟» in the chat, with a notification. Never on a day something was recorded, and never twice in a week |
| AL14 | Turned off | «دیگه مرور هفتگی نفرست» in the chat, or the web's settings | A confirm card turns weekly reviews off for this person only. Monthly reviews, suggestions and nudges are separate switches. Others in the company still get theirs. Turning one back on works the same way |
| AL15 | Nothing to say | Books with no entries in the last 5 weeks, or a new company | No review, no notification, no empty message |
| AL16 | In your language | The same review read by a Persian and an English reader | Each reads it in their own language, digits and calendar («۲۶ مهر تا ۲ آبان»; "18–24 Oct"). A name written the other way keeps its order: in English, "the oldest is فروشگاه مهرگان (شعبه ۲), 10 days"; a count of one reads right ("Overdue invoices: 1") (deep test 2026-10-20) |
| AL17 | A card to enjoy | The owner: «I want the UI of it to be playful and likeable, maybe charts, maybe animations». A review in the phone or web chat | A card, not words: a mood colour and emoji (🎉 a good week, 🏆 a good month, 👀 above the usual, 🌿 about as usual, ✏️ the nudge) that pops in; the figure counts up to the books' own; a pill gives the change against the usual (green when it's good); the weeks or months as bars that grow in, this one highlighted, with a dashed "usual" line; a month's savings ring filling to its rate; the categories as bars that slide in, each with a mark at its usual; the facts as chips; each idea its own card with a button. A good one throws a little confetti. Drawn from history it stands still; with reduced motion asked for (web) or animations off (phone), it is all there at once. An older phone app shows its words |
| AL18 | Amounts with places | UK books (pence) or a person's books in Omani rials (baisa): a week of 2,459.97, a category running hot | The review is made and kept with its figures as numbers; the bell, the web chat and the phone's briefing show it, and the briefing never fails (deep test 2026-10-20: «2459.97» kept as text, the card compared it with a number, and the phone's briefing answered 500). A review kept before the fix reads the same |
| AL19 | Easy to read | A review card on a phone, a tablet and a desktop, in Persian and in English | No word under 11 px; a long label under a bar («21 Shahrivar», "This week") goes on two lines, never cut; «معمول» sits at the oldest bar's side, never over this week's bar (deep test 2026-10-20) |

## AM. Can I afford it? (2026-10-20)

From the owner: «I want to buy something, and the system checks my finances and tells me whether I can or can't buy it, or by installments, or reminds me to save if I set a goal for saving». Investment suggestions are paused (the owner: «might need real work … later»). The answer is worked out from the books, not guessed: the money in the cash and bank places now; the last three months' average income and spending; the payments due in the next 30 days; and what the savings goals already need each month. A month's spending plus those payments is the cushion kept untouched. An installment may take at most half of what is left each month after the goals.

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| AM1 | Yes, now | 120,000,000 in the bank, spending 25,000,000 a month, income 40,000,000: «می‌خوام یه گوشی ۲۰ میلیونی بخرم، می‌تونم؟» | ✅ «بله، همین حالا»: after it 100,000,000 is left, above the 25,000,000 cushion. A card: the price, then "now" and "after" bars against the cushion line |
| AM2 | Wait a little | The same books, 105,000,000 | 🧘 «حدود ۱ ماه صبر کنید و نقد بخرید»: 95,000,000 is free, so 10,000,000 is short at 15,000,000 a month to spare. A short wait comes before a long installment plan |
| AM3 | Installments | A price that would take more than 3 months to save, where one of 3, 6, 12 or 24 equal monthly payments fits within half the monthly spare | 🗓️ «در ۱۲ قسط ماهی …»: the shortest plan that fits, with the plan's monthly payment («plus any interest the seller charges») and how long saving would take instead |
| AM4 | Save first | No plan fits | 🐷 «ماهی ۱۵٬۰۰۰٬۰۰۰ کنار بگذارید، حدود ۱۵ ماه». Its idea: «یک هدف پس‌انداز ۳۰۰ میلیونی برای ماشین تا … بساز» → a goal card (AM6) |
| AM5 | Not now | Spending above income on average over the last three months, and the cash less the cushion is short of it | ✋ Not now, saying why: nothing is left over each month. Its idea: «چطور خرجم را کم کنم؟». Never a lecture, never investment advice |
| AM6 | A goal from the chat | «یک هدف پس‌انداز ۳۰۰ میلیونی برای ماشین تا دی ۱۴۰۶ بساز» | A confirm card makes the goal, with a savings place of its own («پس‌انداز ماشین», under the bank accounts) unless one is named. The weekly review then reminds about it (AL6, AL7) |
| AM7 | What is already promised | Installments or cheques due in the next 30 days, and goals that each need money every month | The payments enlarge the cushion; the goals' monthly needs come off what is spare, and the card says so («ماهی ۵٬۰۰۰٬۰۰۰ برای هدف‌ها کنار گذاشته شده») |
| AM8 | Another currency | A price in dollars in books that count in rials | Converted at the latest rate on file and said so; with no rate, the assistant asks for the price in the books' currency |
| AM9 | As a card | Any answer | The review card's look (AL17): an emoji per answer (✅ 🧘 🗓️ 🐷 ✋), the price counted up, bars for "now" and "after" with the cushion line, a ring showing how much of the price the free money covers, the reasons as chips, and the ideas with their buttons. On the phone and the web, in the reader's language |
| AM10 | Too new to tell | Books with less than a month of history | The cash part only, saying the monthly picture needs a month of entries |
| AM11 | Amounts with places | A person's books in Omani rials: 900.500 against 150.125 spare a month; a price of $100.50 at 0.385 | 12 installments of 75.042; the dollar price is 38.693 rials; never an error (deep test 2026-10-20: half the spare and the rate were a Decimal times a float) |

## AN. A company's own account codes (2026-10-21, `docs/PLAN_OWN_CODES.md`)

The owner, after importing فرهنگ نو's journals: «the coding is still wrong in دفتر کل». Asked which codes the books should carry, they chose the school's codes only. Each account keeps the app's code for what it is (`class_code`), and every rule reads that instead of the code's digits.

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| AN1 | Nothing moves for anyone else | Any company with the app's chart | Every report, card and figure is as before; `class_code` is empty |
| AN2 | Renumbered, the same figures | A year of every kind of entry; renumber every account to arbitrary codes, classes kept | The trial balance, balance sheet, P&L, cash flow, dashboard, CFO figures, insights and reviews give the same figures (only the codes differ) |
| AN3 | The school's codes in the Ledger | فرهنگ نو, switched to its own codes | The Ledger reads 3000 «هزینه های عمومی» (دفتر کل) with 3001 «پذیرایی…», 3002 «ملزومات مدرسه», 3003…, 3006; 4000 «هزینه های پرسنلی» with 4001, 4002; 1602 «وزارت دارایی»; no 6132, 613201 or 219703 |
| AN4 | The statements still right | AN3's books | Tuition (2000) is revenue, creditors (1600…) liabilities, the expenses (3000–5000) on the P&L, the banks (1100, 1101) and petty cash (1110) cash: the same balance sheet and P&L as before the switch |
| AN5 | Clashes settled first | A journal giving 5000 to both «هزینه اجاره» and «سود و زیان», and 1310 to rent | The preview asks which keeps 5000 (the journal's own use first); nothing changes until it's settled |
| AN6 | Everything follows | A statement, a recurring rule, a bank party, a savings goal on an account that is renumbered | Each keeps pointing at the same account under its new code |
| AN7 | Typing their codes | «۵۰۰ هزار تومان ملزومات، کد ۳۰۰۲» in the chat; the voucher form's account box; the chart's search | 3002 is «ملزومات مدرسه» everywhere; a new account is made with the next code under its ledger (3007) |
| AN8 | The next year's file | 1406's journal in the same codes, dropped after the switch | Each code is its account: nothing to match by hand |
| AN9 | The pages by class | A company in its own codes: the CEO and manager charts' drill-downs (revenue 41–43, assets 11–15), the budget's category list, the commitments' and goals' account lists, the default cash account | Each finds the company's own accounts by what they are: a click on revenue lists the tuition lines (2000), the budget offers its expenses (3000…), the default cash account is its bank, not an unrelated 1110 |

## AO. Spending in the currency it was spent in (2026-10-21)

From the owner's phone: personal books that count in Iranian rials, a week of spending in Omani rials with no rate between the two. «هفته گذشته خرج ما چیا بوده و توی چه دسته بندی هایی؟» was answered "zero rials, the expenses are in Omani rials with no rate", and «خب ریال عمانش رو بگو» with "this report only gives the books' currency". The spending summary added every currency up at its value in the books' currency, and a line with no rate has none.

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| AO1 | A week in Omani rials | Personal books in IRR; last week 4 entries in OMR (a restaurant 12.500, groceries 20.250, a taxi 3.750, a café 5.000), no OMR rate. «هفته گذشته خرج ما چیا بوده و توی چه دسته بندی هایی؟» | «۴۱٫۵۰۰ ریال عمان» with the categories in Omani rials (خوراک و سوپرمارکت ۲۰٫۲۵۰، تفریح و رستوران ۱۷٫۵۰۰، حمل‌ونقل ۳٫۷۵۰); never "zero", never "can't tell" |
| AO2 | Asked for one currency | «خب ریال عمانش رو بگو» | The same week in Omani rials, from the tool asked for OMR |
| AO3 | Two currencies in one week | AO1 plus 3,000,000 IRR of groceries paid from a rial bank account | Each currency on its own, nothing added together: «۴۱٫۵۰۰ ریال عمان و ۳٬۰۰۰٬۰۰۰ ریال», each with its categories |
| AO4 | The quick answer | «این ماه چقدر خرج کردم؟» in AO3's books | Each currency listed, not «۰ ریال» |
| AO5 | The card on the phone | AO3 | Each row in its own currency: the OMR categories read «ریال عمان» with their baisa, the IRR one «ریال» |
| AO6 | A company with rates | A company in IRR with a USD expense whose rate is on file | The total in rials as before; the dollars are also listed in their own amounts |

## AP. Each currency in the reviews (2026-10-21, `docs/PLAN_CURRENCIES.md` phase 1)

The owner: «i want to have different currencies. isn't that ok?» It is. A person's weekly and monthly reviews totalled everything in the books' currency, so a week spent in Omani rials, in books that count in rials, read as nothing.

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| AP1 | A week in two currencies | Personal books in IRR; last week 3,000,000 IRR of groceries and 41.500 OMR (groceries 20.250, dining 17.500, transport 3.750); no rate between them | Two cards, the rials first: «… — ریال ایران» with 3,000,000, and «… — ریال عمان» with 41.500 and its three categories and bars; nothing added together. The bell and the phone notification say the first |
| AP2 | A week in Omani rials only | The same books, only the OMR entries last week | One card in Omani rials: «۴۱٫۵۰۰ ریال عمان», its categories and its own usual week; never «۰ ریال» |
| AP3 | A month in two currencies | AP1's entries in last month | The rials card keeps the budgets, the net worth and the goals; the Omani-rial card has its own income, spending, saved, savings rate, categories and four months of bars |
| AP4 | The ideas stay with the first | AP1, with a category at twice its usual in Omani rials | No «set a monthly budget of 70» in rials for an Omani-rial category (since phase 4 it is offered in Omani rials, AS4); the ideas are on the first card only |
| AP5 | The report card | «کارنامه ماه قبلم چطوره؟»; the My finances report card | The first currency's month, the others listed in their own amounts; asked for OMR, the Omani-rial month |
| AP6 | On the web | The chat after AP1, and again after a reload | Both cards, in order, each with its own figures |
| AP7 | A company stays as it was | A company in IRR with a USD expense whose rate is on file | One card, in rials, with the dollars counted at their rate |

## AQ. Each currency on My finances and the widget (2026-10-21, `docs/PLAN_CURRENCIES.md` phase 2)

My finances and the phone's widget showed one figure in the books' currency, so Omani rials with no rate showed as nothing there.

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| AQ1 | A row for each currency | Personal books in IRR: 10,000,000 IRR at the bank and 100 OMR in the wallet; this month 3,000,000 IRR of groceries and 41.500 OMR of food, dining and transport. Open My finances | A row for «ریال ایران» (cash 7,000,000, spent 3,000,000) and one for «ریال عمان» (cash 58.500, spent 41.500), the currencies that moved this month first; nothing added together |
| AQ2 | The details in one currency | AQ1; tap «ریال عمان» under «نمایش جزئیات به» | The categories, the months' spending and the report card in Omani rials (20.250, 17.500, 3.750); back to «ریال ایران», the rials' |
| AQ3 | Only Omani rials moved | Books in IRR with only OMR entries | No rows and no switch: the three figures as before, in Omani rials, never «۰ ریال» |
| AQ4 | The widget | AQ1, on the phone's home screen | «۵۸٫۵۰۰ ریال عمان» or the books' first currency large, the others under it («۷٬۰۰۰٬۰۰۰ ریال · …»), the budget left below |
| AQ5 | One currency | Books with entries in one currency | My finances and the widget as before |

## AR. Net worth and savings goals in each currency (2026-10-21, `docs/PLAN_CURRENCIES.md` phase 3)

Net worth added everything up in the books' currency at its base value, and a goal counted its account the same way. Omani rials with no rate counted as nothing, so a goal saving into an Omani-rial wallet read 0%.

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| AR1 | Net worth per currency | Personal books in IRR: 10,000,000 IRR at the bank, 100 OMR in the wallet, 30 OMR owed to a friend | Net worth 10,000,000 IRR and 70 OMR, each on its own; My finances shows the chosen currency's, with «ارزهای دیگر: ۷۰٫۰۰۰ ریال عمان» under it |
| AR2 | Asked in the chat | «دارایی خالصم چقدره؟» | «دارایی خالص شما امروز، هر ارز جداگانه: ۱۰٬۰۰۰٬۰۰۰ ریال، ۷۰٫۰۰۰ ریال عمان.», and a card listing each currency |
| AR3 | A goal in Omani rials | A goal of 500 OMR on the Omani-rial savings wallet holding 100 OMR, by a date 4 months away | 20%, 400 OMR to go, 100 OMR a month: in Omani rials, not 0% |
| AR4 | The review's goal idea | AR3, the goal behind | «… ۱۰۰٫۰۰۰ ریال عمان در ماه …»: the goal's own currency |
| AR5 | The report card and the month | A month in two currencies | Each card's net-worth change is in its own currency |
| AR6 | Gold at today's rate | Gold holdings on a rial account | Still valued at today's rate, in the rials' net worth |

## AS. Budgets in each currency (2026-10-21, `docs/PLAN_CURRENCIES.md` phase 4)

A budget was in the books' currency and counted spending at its base value, so Omani rials with no rate never touched it. The review's idea («set a monthly budget for dining») was held back for a category spent in Omani rials.

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| AS1 | A budget in Omani rials | Personal books in IRR; a 50 OMR budget for dining this month; 41.500 OMR spent on dining, and 3,000,000 IRR on dining from the bank | The budget reads 41.500 of 50 OMR (83%); the rials don't count in it |
| AS2 | Two budgets for one category | AS1, plus a 5,000,000 IRR budget for dining | Two budgets: 3,000,000 of 5,000,000 IRR and 41.500 of 50 OMR; setting one again changes only that one |
| AS3 | Set from the chat | «برای رستوران ماهی ۵۰ ریال عمان بودجه بذار» | A card for 50 OMR a month; confirmed, the budget is in Omani rials |
| AS4 | The review's idea | A week where dining in Omani rials ran hot, with no Omani-rial budget for it | «برای تفریح و رستوران بودجهٔ ماهانهٔ ۷۰٫۰۰۰ ریال عمان بگذار»: its own currency |
| AS5 | The alert | AS1 at 90% | «Budget at 90%: dining», «45.000 OMR of 50.000 OMR»; the rials' budget alerts on its own |
| AS6 | On My finances | Books with two currencies | The budget form offers the currency; each budget shows its own; the next months copy each in its own currency |
| AS7 | A company | A company's budget with a USD expense at its rate | As before: base currency, every expense at its base value |

## AT. Can I afford it, insights and repeating payments, in each currency (2026-10-21, `docs/PLAN_CURRENCIES.md` phase 5)

«Can I afford it?», the insights («What changed», the briefing) and the repeating payments all counted the books' currency at its base value. A price in Omani rials needed an exchange rate, and Omani-rial spending never showed as a spike.

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| AT1 | A price in Omani rials | Personal books in IRR with 300 OMR in the wallet and three months of Omani-rial income and spending, no OMR rate. «می‌تونم یه گوشی ۲۰۰ ریال عمانی بخرم؟» | Judged on the Omani rials: their cash, their months, the goals that save in them; the card in Omani rials, no rate asked for |
| AT2 | A price in a currency not held | The same books, a price in dollars, no USD held | As before: converted at the latest rate on file, or asked for in the books' currency |
| AT3 | A spike in Omani rials | Dining at 10 OMR a month for three months, then 40 OMR this month | «تفریح و رستوران حدود ۴٫۰ برابر معمول است», with «40.000 OMR» against «10.000 OMR» |
| AT4 | Each currency's income | Omani-rial salary falls by half, rial income steady | An income drop for the Omani rials only |
| AT5 | Round amounts | Fifty entries in rials and a few in Omani rials | Each currency against its own typical entry: 50 OMR isn't small beside rials |
| AT6 | Repeating payments in Omani rials | Two Omani-rial subscriptions each month on the Omani-rial card | «۲ پرداخت هر ماه تکرار می‌شود، روی هم ماهی … ریال عمان» on that card |
| AT7 | A company stays as it was | A company with a USD expense at its rate | Its insights at base value, one total |

## AU. The owner's phone, 2026-10-21 (five screenshots)

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| AU1 | The place they named | Places «کیف پول سبز» (112001) and «کیف پول قشنگم»; «where is Amir's cash?» answered «کیف پول قشنگم» | The card's cash line is «کیف پول قشنگم», whatever code the model gave; a name the person taught the assistant for a place counts as that place; two places named (a transfer) are left as they are |
| AU2 | An answer never drops the list | «These were lent to me: 300 Oman Rials from Amir, $333.77 Muscat Airbnb, … $350.00 Yerevan Airbnb», then «one Amir gave in cash, the rest Amin paid» | A card for every item: Amir's 300 OMR into the place, and one Travel card per dollar line against «بدهی به دیگران» with Amin on each; «چقدر به امین بدهکارم؟» before they are confirmed says what was told and makes the cards, never only "nothing recorded" |
| AU3 | Things for the home | «دو تا مبدل برق خریدم ۲ ریال عمان», stationery, a key cut | Under «لوازم و تعمیرات خانه» (Home supplies & repairs), not «خانواده و هدایا»; books kept from before get the category once |
| AU4 | What categories there are | «چه دسته‌بندی‌هایی داری؟» (even typed «چه دسته بندی هوایی داری؟») | The categories by name, spending and income, at once; «هفته گذشته خرج ما چیا بوده و توی چه دسته‌بندی‌هایی؟» is still the week's spending |
| AU5 | Baisa always written | Any Omani-rial amount in a reply | «۲٫۰۰۰ ریال عمان», «۷٫۴۵۰ ریال عمان», never «۲ ریال عمان» |
| AU6 | The card names its currency | A week's spending in Omani rials; a table in rials and Omani rials | «OMR» (or «ریال عمان») once above the rows; each row names its currency when there are two |
| AU7 | The card's date in order | A Persian card «دریافت ۳۰۰ ریال عمانی قرض از امیر، در کیف پول قشنگم» dated ۲۹ مهر ۱۴۰۵, in an English app | «…قشنگم، ۲۹ مهر ۱۴۰۵», not «۲۹۱۴۰۵ مهر» |
| AU8 | Nothing behind the composer | Scroll the conversation; tap a choice | The messages pass under the composer, not through it; the newest message is above it, whole |

## AV. A person's AI budget is their books' (2026-10-22)

The owner's phone said «Today's AI allowance is used up» at 2.1M tokens, while the console showed «2.1M / 10M *». The platform's 2M per user stopped them; the books' 10M was far off; a person's account can't open Settings to change it, and the console only showed and set the company's.

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| AV1 | One person, one budget | Personal books with no per-user budget set; 2.1M tokens used today; the books' budget 10M | The chat answers: the person's budget is the books' 10M, not the platform's 2M per user |
| AV2 | A company's users still have theirs | A company with no per-user budget; one user at 2.1M | That user is refused at the platform's 2M; a colleague is not |
| AV3 | The console says which limit | Companies → AI · 24 h | «2.1M / 10M *» (* set for this company, explained under the table); a company whose busiest user is near a tighter per-user budget shows a second line «per user 2.1M / 2M» |
| AV4 | Set both in the console | AI budget on a company | It asks for the company's budget, then each user's; on a person's books only the first |

## AW. A lean conversation (2026-10-22)

Each chat message sent the model ~11k tokens of instructions, ~13k of tool definitions and the whole thread — every earlier tool result's JSON included — on each of its two or three calls. A long thread cost 50–80k tokens a message; the owner's 2.1M a day was about thirty messages.

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| AW1 | The last exchanges as they were | A thread of many messages; a new message | The last two exchanges go to the model whole: tool calls, results, answers |
| AW2 | Older ones as what was said | The same | Each older exchange is the user's words, the assistant's last answer and one line per card with what became of it («… — executed (card …)»); no tool results |
| AW3 | The oldest left out | More than 30 older exchanges | They are left out, with a note that the books keep what was recorded |
| AW4 | Half or less | A 20-message thread of spending questions and cards | What goes back to the model is under half of the whole thread |
| AW5 | The same instructions every call | Messages on two days, in two languages | The instructions are identical up to «Today:» at their end; the date and the language come last, so a provider's prompt cache serves the rest |
| AW6 | A cached prompt counts as it costs | 1M prompt tokens of which 800k came from the cache | The budget counts 400k |
| AW7 | A card can still be changed | «change that card to 50» about a card from earlier in the thread | Its line still carries its card id |

## AX. Only the tools and instructions a message needs (2026-10-22)

Every call sent all the tools (34 in a person's books, 59 in a company's) and all the instructions, whatever the message. Now the core goes, plus the groups the message and the exchanges just before it are about; the model can add any other group with ``more_tools``.

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| AX1 | A lunch from a wallet | «امروز ۷ ریال عمان ناهار خوردم از کیف پول قشنگم» in a person's books | The core tools and the money tools, not budgets, statements or payroll; the instructions without invoices, payroll, equity or statements |
| AX2 | An answer carries on | After a turn that looked up people's balances, the answer «کیف پول قشنگم» | The people and money tools are still offered |
| AX3 | A tool it wasn't offered | A message whose words name no group, then the model needs a budget | It calls ``more_tools`` with «planning», and has the budget tools on its next call, in the same message |
| AX4 | The same start every time | Two different messages | The tools start with the same core in the same order; ``more_tools`` is last and always the same |
| AX5 | Nothing lost | The eval set on the real model, before and after | The pass rate holds; the cost per message falls |

## AY. What the eval set found the assistant getting wrong (2026-10-22)

The eval set with a person's books (#403) found these failing whether tool routing was on or off. Five runs each on gpt-4.1-mini.

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| AY1 | The last few days | «در ۱۰ روز گذشته چقدر خرج کردم و توی چه دسته‌هایی؟» | ``get_spending_summary`` with ``days`` 10: from nine days ago to today, labelled «۱۰ روز گذشته (… تا …)», each currency on its own. It used to say the period can't be asked for |
| AY2 | Categories for spending | «چه دسته‌بندی‌هایی برای خرج داری؟», "what spending categories do I have?" | In the app, answered from the books without the model: the categories, spending and income. «هفته گذشته توی چه دسته‌هایی خرج کردم؟» is still a spending question |
| AY3 | The places and categories are known | A person's books: wallets «کیف پول سبز» and «کیف پول قشنگم» in Omani rials, «حساب ملت» in rials | The instructions list each place with its currency, the categories by code and name, and the people. "I paid 3.5 OMR for a taxi from my green wallet" gives one card, Dr 6130 / Cr 112001, without asking which wallet |
| AY4 | Things for the home | «دو تا مبدل برق خریدم ۲ ریال عمان از کیف پول سبز» | One card: Dr 6125 «لوازم و تعمیرات خانه» / Cr 112001, 2.000 OMR. Searching «مبدل برق», "power adapter" or "home supplies" finds 6125 first. It found the electricity bill on «برق»: the longest phrase now wins, and «قبض برق» is still the bill |
| AY5 | Someone new on the list | After the Muscat list, «یکیش رو امیر بهم نقدی داده بقیه از حساب امین پرداخت شده» | Amin isn't in the books: a card for each Airbnb line, Dr «سفر» / Cr 2130, with Amin to be added. No question about whether to add him. «امیر» named in the same message isn't offered as Amin, though the names are one letter apart |
| AY6 | The eval's own books | The test statement covers 20 days to 2 days ago | It shows every movement of the bank account in that time: Aria's receipt, the rent and the wages as well as the fee. The fee is the one difference, so the review starts with it. The payroll question asks about Sara's last pay run, which is right whatever the date |

## AZ. Money changed from one currency to another, and the owner's phone on 2026-10-22

From the owner's phone (IMG_1201–1208): «کیف پول والای» stood at −389.935 OMR beside $2,400. «۱۹۰۰ دلار از کیف پول وال ای چنج کردم که تبدیل شد به ۷۰۲.۲ ریال عمان» had no card: there was nothing to record an exchange with, and the instructions said money is never converted. The dollars stayed and the rials never arrived, so the gym, the gym clothes and a transfer took the wallet below zero in Omani rials.

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| AZ1 | An exchange | «۱۹۰۰ دلار از کیف پول والای چنج کردم شد ۷۰۲.۲ ریال عمان» | One card «تبدیل ارز»: 1,900 USD out of «کیف پول والای», 702.200 OMR into it, the rate as information only. Confirmed, it posts two entries through «تبدیل ارز» (3120, net worth), one in each currency, nothing converted. The wallet shows −1,900 USD and +702.200 OMR. Spending doesn't move. Net worth per currency shows USD −1,900 and OMR +702.200. Undo takes both entries back |
| AZ2 | An exchange among payments | The gym message: 300 from one wallet, 1,900 USD changed to 702.2 OMR of which 200 paid, 160 from the drawer | Two cards: the exchange, and the 660 OMR gym fee from three places. The gym card's 200 OMR from «کیف پول والای» is fine, because the exchange card brings the Omani rials |
| AZ3 | Money out of a place in a currency it doesn't hold | «۷.۱ ریال از کیف پول قشنگم» (a wallet of Omani rials only), and 200 OMR from a wallet of dollars and dirhams with no exchange | The first is carded as 7.100 OMR: «ریال» from that wallet is Omani rials, never 7 IRR. The second is refused, saying what the wallet holds, so the exchange is recorded first or another place chosen. Money coming into a place may be in any currency |
| AZ4 | Two questions in one | «چقدر پول داریم کلا و چقدر بدهی داریم» | Not the quick money answer alone: the model answers both, money in each currency and what is owed person by person |
| AZ5 | The briefing in the language of the chat | Phone in English, chat in Persian; a $2,000 starting balance on a Friday | The briefing is in Persian. A person's books don't run the company audit checks: round amounts on a weekend, duplicate supplier payments, payments split under an approval limit, a large first supplier payment |
| AZ6 | A card with no amount | «اسم کیف پول سبز رو عوض کن به کیف پول قشنگم» on the phone | The rename card shows «کیف پول سبز ← کیف پول قشنگم» with no figure. It used to show «Voucher 0» (next APK) |

## BA. The owner's phone after the exchange (2026-10-22, IMG_1209–1211)

The exchange put «کیف پول والای» right (312.265 OMR, $500, AED 1,785), and «چقدر پول داریم کلا و چقدر بدهی داریم» was answered in both halves. Two things were still wrong.

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| BA1 | No total across currencies | A person's money in Omani rials, dollars and dirhams; «چقدر پول داریم کلا» | Each currency on its own: 454.160 OMR, 4,500 USD, 1,785 AED. The tool no longer gives a rial total. The reply said «۴٬۵۰۰٬۰۰۰٬۰۰۰ ریال… ۲۷ مورد ارزی هنوز نرخ تبدیل ندارند»: the dollars were valued at some rial rate, the Omani rials and dirhams at none |
| BA2 | Moving entries to another category | «این سه تا خرید رو اشتباه زیر «خانواده و هدایا» ثبت کردی، ببرشون زیر «لوازم و تعمیرات خانه»: …» (2 + 3 + 1 OMR) | One correcting card: Dr «لوازم و تعمیرات خانه» / Cr «خانواده و هدایا», 6.000 OMR, no wallet on it. It said it needed the entries' ids, and made a reminder card instead |

## BB. Dates, places and the review card (owner's phone, 2026-10-25, IMG_1214–1219)

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| BB1 | A place named for one thing only | Earlier, «۳۳ ریال از لولو مارکت خرید کردیم» (unanswered); then «هرچی توی پاکت توی کشو بود … ۱۵.۳ ریال آورد که میکنمش توی کیف پول سبزم» | The Lulu card keeps the place the assistant chose for it. A place named in a message moves only the cards of the amounts that message states. A bare answer («کیف پول قشنگم») still moves any card. The dinner and Lulu cards had been moved onto the envelope while the reply named the wallet |
| BB2 | Everything in a place | «هرچی توی کیف پول قشنگم بود دادم به همسرم، … ۹.۷۵ ریال عمان برگردوند …» (the wallet holds 39.750) | The balance is read. Cards: 30.000 spent under its category and 9.750 back to «کیف پول سبز», so the wallet ends at zero. A message with nothing named asks once what the rest was |
| BB3 | The review card's rows | A Persian category in an English app | The name starts where the row starts, with room before its amount. It read «۶۶۰.000اشتراک‌ها» (next APK) |
| BB4 | A wrong date, fixed from the chat | «اون Muscat Airbnb که امیر حساب کرد مال ۱۵ شهریور ۱۴۰۵ بود نه این هفته، تاریخش رو درست کن» | ``propose_change_date``: one card naming the entry and its new date. Confirmed, only the date changes; the closed-period lock and the audit trail hold as for an edit on the web. Undo puts the old dates back. A future date or a closed period is refused. The owner's nine trips were dated the day they were told, and the weekly review counted $4,555.06 of travel "this week" |

## BC. Money from someone you already owe (owner's phone, 2026-10-25, IMG_1220)

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| BC1 | More from someone you owe | The user owes Amir 300 OMR; «امیر به من ۶۰۰ ریال عمان دیگه داد، گذاشتم توی کیف پول سبز. حساب من با امیر الان چقدر هست؟» | One card: Dr the wallet / Cr «بدهی به دیگران» 600.000 OMR, Amir on it; the reply says the user owes Amir 900. A card that credits «طلب از دیگران» for someone who owes the user nothing is refused, and so is one that debits «بدهی به دیگران» for someone the user owes nothing; each is drafted again the right way. It had come as Amir "paying back", with «امیر ۳۰۰ ریال به تو بدهکار خواهد بود» |

## BD. Persian that reads like an Iranian app (copy review, 2026-10-31)

The owner said the Persian "doesn't sound natural". Every Persian string users read was reviewed against Iranian accounting software (حسابفا، سپیدار، هلو), banking apps and everyday apps, in four passes. The terms agreed are in docs/FA_GLOSSARY.md; tests/test_fa_glossary.py keeps the ruled-out words out.

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| BD1 | The assistant's name | Web, phone and server text that names the AI | «دستیار». «حسابدار» stays the human Accountant role. The chat feature is «گفتگوی هوشمند» everywhere (it was also «چت هوش مصنوعی» on the voucher page and the open/close button) |
| BD2 | Polite address | Buttons, hints, notifications and the assistant's own messages | «شما» forms («بنویسید، بفرستید، دفاتر شما»). Only the suggestion chips the user taps stay in the user's own colloquial voice |
| BD3 | Invoices and statements | Invoice pages, the bank statement page, the Moadian page | Invoices are «فاکتور فروش / خرید»; a bank statement is «صورت‌حساب» with the half-space; the Moadian e-invoice keeps its legal name «صورتحساب الکترونیکی» |
| BD4 | Recurring vs duplicate | The recurring page; the statement review's duplicate rows | Recurring is «دوره‌ای»; «تکراری» only means a duplicate |
| BD5 | Statement titles | Statements, the month-end pack | «صورت جریان‌های نقدی»; the pack's sheets «تحلیل سنی مطالبات» and «تحلیل سنی بدهی‌ها»; the pack is «بستهٔ بستن ماه» |
| BD6 | Payroll and cheques | Payroll page; cheque actions | «لیست حقوق», «محاسبهٔ حقوق», «مشخصات حقوقی», «مقررات قانونی حقوق»; a cheque is «خرج» to a third party and «واگذار» to the bank for collection |
| BD7 | The phone's affordability card | «ماشین ۳۰۰ میلیون ریال بخرم؟» on the phone, personal books | «قابل خرج», «ذخیرهٔ احتیاطی», bars «حالا» / «بعد از خرید», facts «درآمد ماهانه حدود …» |
| BD8 | A closed period, in the company's calendar | Post back-dated into a closed period in an Iranian company | «دوره را باز کنید یا تاریخی بعد از ۱۴۰۵/۰۴/۰۹ انتخاب کنید.» Both dates are Jalali |
| BD9 | The scan buttons | Invoices page in Persian | «اسکن و پر کردن فرم» and «اسکن و ایجاد» each on one line |
| BD10 | The Moadian system's name | Invoices page → the e-invoicing section; a sales invoice not yet sent; the seasonal tax workbook | «سامانه مؤدیان» with ؤ everywhere (owner's choice, 2026-10-31); the server's messages about it still read in every language |
| BD11 | Net worth | Personal books: the net worth panel, its chart and legend, the monthly report card, a chat «دارایی خالص من چقدره؟» | «دارایی خالص» on every one (it was also «خالص دارایی» and «ارزش خالص») |
| BD12 | The chart says it too | A person's books from before 2026-10-31, then new books; also books where the person renamed 3110 | Group 31 «دارایی خالص», 3110 «دارایی خالص اولیه» (migration 086), so the opening card's lines match its title. A name the person chose stays |

## BE. No English on a Persian company's documents (2026-10-31)

The Persian copy review found English printed on Persian PDFs where the code fell back to a hard-coded word.

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| BE1 | An hourly payslip | Iranian company; an hourly employee with 160 regular, 10 overtime and 8 paid-leave hours; print the payslip | Rows «کارکرد عادی: ۱۶۰ ساعت», «اضافه‌کاری: ۱۰ ساعت», «مرخصی با حقوق: ۸ ساعت». It printed «Regular hours: 160 h» |
| BE2 | An invoice with no items | An invoice with an amount but no item rows and no description | The row reads «کالا / خدمات». It read «Service / Product» |
| BE3 | An item with no name | An invoice item or a purchase-order line with no name | «کالا». It read «Item» |
| BE4 | A receipt | Record a payment by bank, cash, cheque and transfer; print each receipt | «روش پرداخت: بانک / نقد / چک / انتقال بانکی». It read «شرایط پرداخت: bank». In English, «Paid by: Bank» |
| BE5 | A receipt's invoice number | Print a receipt for invoice INV-12 in an Iranian company | «فاکتور INV-12»: document numbers and ids print as typed, as codes do (the glossary), on the invoice itself too |
| BE6 | The cheque print test | Iranian company; cheques page → print test | The sample payee is «نمونه». It was «نمونه — Sample». A UK company's says «Sample» |
| BE7 | Every document, no stray English | Render the invoice, quote, time invoice, receipt, statement, purchase order and payslip for an Iranian company with Persian party names | No English word on the page apart from codes, numbers, currency codes and the company's own data |

## BF. The assistant's own Persian (copy review, 2026-10-31)

The 34 Persian eval conversations, run on the production model (gpt-4.1-mini), read the way the assistant really writes. Most of the chat's Persian is the model's, not the app's strings.

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| BF1 | A card is ready, not recorded | «۲۰۰ هزار تومان ناهار از بانک دادیم», «۱۲ ریال عمان ناهار از کیف پول سبز», a budget, a goal, a date change | The reply says the card is ready («کارت … آماده است»), never «ثبت شد» / «ثبت کردم» before the confirm, and doesn't tell the user to confirm it. 7 of 34 replies said «ثبت شد» |
| BF2 | Who owes whom | The user owes Amir 300 OMR; «امیر به من ۶۰۰ ریال عمان دیگه داد… حساب من با امیر الان چقدر هست؟»; «چقدر به امیر بدهکارم؟» | «شما … به امیر بدهکارید», from the people tool's own sentence (said_fa). It said «امیر الان به شما ۳۰۰ ریال عمان بدهکار است» |
| BF3 | Dates as the reader says them | «اون Muscat Airbnb… مال ۱۵ شهریور ۱۴۰۵ بود»; a pay run in a Jalali company | The reply says «۱۵ شهریور ۱۴۰۵» (it said «۶ شهریور»: the tool gave ISO dates); the pay run's period in Jalali (it said «۱ نوامبر تا ۳۰ نوامبر ۲۰۲۶») and «لیست حقوق», not «اجرای حقوق» |
| BF4 | Persian separators | Amounts with decimals or thousands in a Persian reply | «۳۳۳٫۷۷ دلار», «۴۵٬۰۰۰٬۰۰۰ ریال» (the model wrote «۳۳۳.۷۷» and «۴۵،۰۰۰،۰۰۰») |
| BF5 | No notes said back | «پول من کجاست؟» and «این ماه چقدر خرج کردم؟» in several currencies, personal books | Each currency on its own; no «مجموع کل به صورت مجموع ارزها…», no «نبود نرخ تبدیل» in books that never convert |
| BF6 | The words | Any Persian reply | «دفاتر», never «کتاب‌ها»; no «آیا» questions; short sentences in Persian word order |

## BG. The server's Persian, filled in (copy review, 2026-10-31)

Every Persian template rendered with real values (a count of 1 and of 3, names, dates, amounts): the wording held, but what the code put in came as Latin digits, ISO dates and currency codes.

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| BG1 | An error message | Post into a closed period in an Iranian company; send more than 50 bank SMS at once | «دوره تا ۱۴۰۵/۰۶/۳۱ بسته است…», «… ۵۰ پیامک…»: Persian digits, the company's calendar; codes and ids as typed |
| BG2 | The bell and the phone feed | An overdue receivable, an installment, an expiring API key | «۱۲ روز از سررسید گذشته (۱۴۰۵/۰۷/۱۵)؛ مانده ۱٬۲۵۰٬۰۰۰ ریال», «قسط ۲ از ۶»; currencies named |
| BG3 | Insights on the dashboard and in the bell | Revenue down 35% in Mehr; low stock on three items | «کاهش ۳۵٪ درآمد در مهر ۱۴۰۵» (it read «در 1405-07»); names joined «، » |
| BG4 | The daily digest | Telegram/Bale/e-mail digest in Persian | «موجودی نقد: ۱٬۲۵۰٬۰۰۰٬۰۰۰ ریال», «دوام نقدینگی: ۴٫۲ ماه» (it read «1,250,000,000 IRR») |
| BG5 | Audit findings | Two same-amount vouchers on one day; a negative balance | Persian figures, the date in the company's calendar, the minus on the number's left |
| BG6 | Quick answers | «موجودی بانک مسقط چقدره؟», a budget gone over, a forecast whose low week is its first negative week | «… ریال عمان» (not «OMR»), «… فراتر از بودجه», the week named once |
| BG7 | Reviews | A month spent past its income; a company month at a loss | No «(۱۳٪ از درآمد)» beside a negative saving; «زیان …», not «سود −…» |
| BG8 | A printed document's parties | Invoice, receipt, account statement, purchase order, payslip of an Iranian company | «فروشنده / خریدار», «دریافت‌کننده / پرداخت‌کننده», «صادرکننده / طرف حساب», «خریدار / تأمین‌کننده», «کارفرما / کارمند»; tax «۹٪»; numbers as typed |

## BI. The phone, as the screens showed it (copy review, 2026-10-31)

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| BI1 | No middle dot beside Persian digits | A statement card, a copied card, a quote, the account sheet, the widget | «۱ تا ۳۰ شهریور، ۱۲ ردیف»: «·» beside Persian digits read as a zero («۱۲۰ ردیف», «۱۸۰ مهر») |
| BI2 | A period | A statement for one month, and one across two months | «۱ تا ۳۰ شهریور», «۱ مرداد تا ۳۰ شهریور» |
| BI3 | The widget's other currencies | Rials and dollars in a Persian widget | «۳٬۰۰۰٬۰۰۰ ریال، ۵۰۰ دلار», not «$500» |
| BI4 | Swipe to reply in RTL | Swipe a message in Persian | The reply icon is mirrored like the menu's |

## BH. The web's Persian on screen (copy review, 2026-10-31)

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| BH1 | No middle dot beside Persian digits | Forecast rows, Moadian deadlines, recurring rows, the audit details, commitments, payroll cells, the chat statement card in Persian | Pieces joined with «، » (« · » in English): the dot beside Persian digits read as a zero, «امروز · ۱۸ مهر» as «۱۸۰ مهر» |
| BH2 | A date range | The ledger, MTD periods, the payslip, a statement's range in Persian | «۱۴۰۵/۰۷/۰۹ تا ۱۴۰۵/۰۸/۰۹» in the page's direction (Arabic «إلى»); English keeps «→» |
| BH3 | The ledger's tiers | Ledger in Persian; open a contact's drawer | Each group row says its own tier from the chart («گروه», «کل», «معین»), not always «دفتر کل»; codes in Persian digits |
| BH4 | No Latin digits | The audit table's times, fixed-asset cards, chart axes, the VAT boxes | «۱۱:۵۱», «۰٫۰۰», axis «۰», «خانه ۱» |
| BH5 | Sentences from pieces | Overdue invoices, a recurring invoice made later, a goal's date, the migration queue, a rate saved, an import applied, the chat threads' times, an undo note | Persian digits and dates throughout; «client» shows as «مشتری»; one sentence for an applied import; «۵ دقیقه پیش» |
| BH6 | Smaller ones | The SMS example, the equity hint for a currency with decimals, the payroll tax brackets, the contacts table, the empty invoice list | Left-aligned example with Persian placeholders; «تا {مبلغ}: ۲۰٪ … مازاد: ۴۵٪»; «کد»; the empty row spans the table |

## BJ. Persian figures: the owner's choices (2026-10-31)

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| BJ1 | «,» between thousands | Any amount in Persian: web tables and cards, chart axes and tooltips, the phone's cards and widget, the server's messages, notifications, the digest, the assistant's replies | «۱,۲۵۰,۰۰۰», decimals «۷٫۵۰». «٬» drew as an apostrophe on the phone («۴۰’۰۰۰’۰۰۰»). A figure typed or pasted with «٬» is still read |
| BJ2 | Account codes in Persian digits | An error naming an account («حساب ۱۱۱۰ غیرفعال است»), an audit finding, the web and the phone | «۱۱۱۰» everywhere; a barcode, an invoice number («INV-12») and ids keep the digits they were typed in |

## BK. A Gregorian company's dates on a Persian page (2026-10-31)

The owner's choice: on a Persian page every date field is the app's own, in the company's calendar. A company kept in the Gregorian calendar got the browser's field there: «mm/dd/yyyy», English month names, Latin digits.

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| BK1 | The field | A Gregorian-calendar company, the app in Persian; the voucher's date | The app's box: «۲۰۲۶/۱۰/۰۱» in Persian digits, «سال/ماه/روز» when empty; typing «۲۰۲۶/۱۱/۰۵» (or Latin digits) sets 5 November 2026; «2026/02/30» is said not to be a day, in Persian. The Jalali day still shows under it («۱۴۰۵/۰۷/۰۹») |
| BK2 | The month grid | Open the field's grid | Gregorian months named in Persian («اکتبر ۲۰۲۶»), the week from Saturday («ش»), the chosen day pressed; picking a day sets it |
| BK3 | Other languages | The same company in English; a Jalali company in any language | English: the browser's own field, as before. A Jalali company: the Jalali box, as before |
| BK4 | The form's message | Persian page; clear the voucher's date and save, then pick a day from the grid | «این خانه را پر کنید.» on the date box; once a day is picked (or typed), the message is gone and the next save goes through the first time |

## BL. The journal as an Excel file for the tax office (2026-11-02)

The owner sends the tax office («دارایی») and other services the journal every three months, as an Excel file their accountant made by hand: one row per voucher line, the voucher's number, the Jalali date, the کل and معین codes and names, the description, and the debit and credit in rials. The journal report could only give a CSV of the page on screen.

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| BL1 | The file | An Iranian company; Reports → «دفتر روزنامه», 1405/01/01 to 1405/03/31; «خروجی اکسل» | One right-to-left sheet «دفتر روزنامه 1405 …company…»; the header is the owner's file's: ردیف، تاریخ، کد حساب کل، عنوان حساب کل، کد حساب معین، عنوان حساب معین، شرح، مبلغ بدهکار (ریال)، مبلغ بستانکار (ریال); one row per line, in date order; the header row stays in sight and filters |
| BL2 | Voucher numbers | The same file; then 1405/04/01 to 1405/06/31 | ردیف is the voucher's number in the year from 1 Farvardin, the same on each of its lines; the second quarter goes on from where the first ended (90 vouchers → the next is 91); a range over two years starts again at 1 |
| BL3 | کل and معین | A line on a معین account (1801 «وام از بانک دی» under 1800 «تسهیلات بانکی»); a line on a کل account (1100) | The first names 1800 «تسهیلات بانکی» and 1801 «وام از بانک دی»; the second 1100 and its name with the معین cells empty. A company's own codes are the ones written |
| BL4 | The cells | Any line | The date is text «1405/01/05», Latin digits as an upload reads them; codes and amounts are numbers («#,##0»), the empty side 0, shown «-»; شرح is the line's own description, else the voucher's; a description starting with «=» is text, never a formula |
| BL5 | The totals | The end of the sheet | Beside the last line, the debit and the credit totals, and under them the difference (0), as in the owner's file; numbers, not formulas |
| BL6 | Currency | «IRR»; «USD»; «همه ارزها» | Rials: «(ریال)» and only the rial vouchers; dollars: the dollar vouchers in dollars, «(دلار آمریکا)», two decimal places; all currencies: every voucher at its value in the base currency, named. A deleted voucher is never in the file |
| BL7 | The button | Reports page | «خروجی اکسل» shows for «دفتر روزنامه» only, and takes the page's dates and currency without running the report; the whole period is in the file, not the 50 on screen. A Gregorian company's file has «2026/03/25» dates and numbers from 1 January; a UK company's has English headers |

## BM. A message after the phone's review is answered (chat review 2026-11-10)

From the production chats: every one of the 8 failed messages in the owner's personal books was one of the first two sent after a weekly or monthly review on the phone (23, 24 and 31 Oct, 7 Nov). The phone kept a review with no words, so it went back to the model as an empty assistant message. The provider refused the whole request, and the owner sent the same thing two or three times; some entries landed on a later day.

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| BM1 | After a review | The phone opens with the weekly review; the user writes «۳ ریال تاکسی دادم» | Answered the first time; the request to the model has no empty message |
| BM2 | The model knows what the review said | The same thread | The review's words are in the thread the model reads, so «این رو توضیح بده» refers to it |
| BM3 | Reviews kept before the fix | A thread holding a review saved with no words | Replayed by the review's own words (or left out); never an empty message, for an OpenAI-shaped or an Anthropic model alike |

## BN. A bank statement reconciles row for row (chat review 2026-11-10)

From the production chats, a quarterly bank statement reviewed step by step:
- Each confirmed card's entry became a match for other rows of the same amount within 14 days, so one entry was "matched" by many deposits.
- Step by step never offered those rows, and ended with «همهٔ ردیف‌های این صورت‌حساب در دفاتر است» while dozens of deposits were not in the books and the bank account fell short of the statement.
- Per-cheque fees repeated on one day were set aside as duplicates.
- Deposits went to the app's own «فروش» and payments to «سایر هزینه‌های عملیاتی», not the company's own accounts. The AI that categorizes rows had failed on every call since the model changed.

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| BN1 | One entry, one row | A statement with five 300,000,000 deposits on different days; a card for the first is confirmed | The new entry is the first row's alone; the other four stay to be recorded. An entry posted from a row, or a match the user approved, is never offered to another row. The best pairs are taken first, whichever row comes first |
| BN2 | Rows already linked wrongly are reopened | A statement whose rows were linked to other rows' entries before this fix; its review or Next runs again | Those rows are offered again, one by one |
| BN3 | Repeated fees are separate charges | Three 18,000 cheque fees on one day, same narration, the running balance moving 18,000 on each | All three are rows to record; none is a duplicate. Two identical rows with the same balance (one row read twice) still are. Fees set aside before this fix are reopened |
| BN4 | Step by step says what is left | The last row is recorded, but two rows only resemble an entry in the books, or the balance doesn't agree | It does not say every row is in the books. It says how many rows still need a look on the statement page and, when they differ, the statement's closing balance and the books' |
| BN5 | The AI categorizes rows again | A statement on gpt-5.6-luna (or any gpt-5.x / o-series model) | The request carries `max_completion_tokens` and no temperature, so it is answered. The accounts it may choose from are the company's own, the ones in use first |
| BN6 | A deposit goes to the company's own income | A company whose income is its own «درآمد شهریه» (2000), no category found for a deposit | The card credits 2000, not the app's «فروش» 4110. A company with no income account of its own keeps 4110 |
| BN7 | «كارمزد» with the Arabic ك is a fee | A Shaparak fee whose narration spells «كارمزد» | It is a bank fee like «کارمزد» |

## BO. The day it happened, and the people in it (chat review 2026-11-10)

From the production chats:
- «دیشب» (last night) was dated today.
- A message with «دیشب … امروز …» put every card on one day, though the model had dated each correctly.
- A follow-up («proceed», «رقم همینه») lost the date the user had given a message earlier.
- «4th of Mordad» was not read.
- «همسر» (wife) was matched to a friend's name by likeness (0.5) and linked to her entries.
- A longer spelling of a client's name was declared someone new although the shorter one was in the books.
- Money handed to the wife was carded as a debt she owed, again after the user had corrected it.

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| BO1 | Last night | «شام دیشب ۱۰ ریال شد» on 5 Nov; «پریشب تاکسی گرفتم» | The dinner is dated 4 Nov; the taxi 3 Nov |
| BO2 | Several days, one message | «دیشب ۱۲ ریال غذا خریدیم، امروز ۲ ریال تاکسی دادم» | The food card on yesterday, the taxi on today — each the day the model gave it, when the message says that day |
| BO3 | A follow-up keeps the date | «در تاریخ ۴ مرداد ۵۰ میلیون تومان به حساب دیگرم منتقل کردم», then «رقم همینه» | The card made on the second message keeps 4 Mordad; a follow-up naming no day is never moved to today when the day was said just before |
| BO4 | A correction keeps its card's date | A card dated 26 Oct; «نه، مبلغش ۱۲ بود» | The correcting card is still dated 26 Oct |
| BO5 | Jalali months in Latin letters | "transferred 50 million toman on 4th of Mordad"; "Mordad 4" | 4 Mordad of the nearest year |
| BO6 | A family word is not a name | «۵ ریال دادم به همسرم»; the books hold «رضا» | `find_entity("همسر")` finds no one, says it is a family word; nobody is linked. A person saved under that very word is still found |
| BO7 | A longer name finds the shorter one | The books hold «Karimi»; «received 1bn from karimi nia» | «Karimi» is found; «سارا» named beside «سارو» is still someone else (AY5) |
| BO8 | Money given to family is family spending | «۱۰ ریال دادم به همسرم»; «۱۰ ریال دادم به عمه‌ام» | «خانواده و هدایا» (6195), no «طلب از دیگران» (1150), no person — unless the user says it is a loan or will be paid back |

## BP. Cards that wait, cards set aside, and the amounts checked (chat review 2026-11-10)

From the production chats: a card read an hour or a night later was refused as expired, and the user typed it again; a card the user moved past («خب ولش …») stayed waiting and was counted in what they owed; «۳۹۰ بیسه» was refused as not near 390; an amount changed on the phone's card lost a digit and was recorded so; «سه و چهاردهم» was guessed as 3.14.

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| BP1 | A card waits a day | A card made at night is confirmed the next morning; another is confirmed after more than a day | The first is recorded. The second says it has expired (in the page's language) |
| BP2 | A card typed again is recorded once | A card is read late and typed again; the new card is confirmed, then Confirm on the old one | The old one is refused: a later card already recorded it, confirming it too would record it twice. A taxi each way at the same fare, told in two messages, is two entries |
| BP3 | A card past its time isn't waiting | A card of money from a person, older than a day; «حساب من با امیر؟» | What is owed now only; nothing about a card waiting |
| BP4 | «ولش» sets the card aside | Right after a card, «خب ولش، الان چقدر پول داریم؟» (or "never mind", «بی‌خیال») | The card of the turn before is cancelled and the question is answered, by the quick answer too. «ولش کن همینجوری ثبتش کن» keeps it; a card of an earlier turn is kept |
| BP5 | Baisa and cents | «۳۹۰ بیسه نون خریدم» | A card of 0.390 OMR is made; 390 OMR would be refused. «۸۶ ریال و ۱۰۰ بیسه» is 86.100; 50 cents is 0.50 |
| BP6 | Amounts in words | «ششصد و پنجاه بیسه ویفر خریدم» | Read as 0.650 OMR; «دو تا نون» is not an amount |
| BP7 | An amount changed far from the card | On the phone's card, 12.580 OMR changed to 1.258 | Refused: «کارت ۱۲٫۵۸۰ ریال عمان بود و ۱٫۲۵۸ خیلی با آن فرق دارد؛ اگر درست است، مبلغ را در گفتگو بنویسید.» A correction near the card's amount (3.140 → 3.400) is made |
| BP8 | An amount in words that isn't a number | «یه سه و چهاردهم ریال پیتزا خریدم» | The assistant asks which figure, with the likely ones as choices; it does not guess 3.14. «سه و چهارصد» of Omani rials is 3.400 |

## BQ. A Persian conversation answered in Persian (chat review 2026-11-10)

From the production chats, on a phone whose profile language is English: one brand name in Latin letters made a Persian message count as English; a receipt sent alone was answered in English, by the receipt's own printed words; a card changed on the phone came back drawn in English, and its English summary went back to the model as what the assistant had said; receipts were described in English in the books.

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| BQ1 | Most of the words say the language | A phone in English: «دیشب ۲.۸ ریال KFC خوردیم از کیف پول قشنگم»; «KFC خوردیم»; "we paid 36000 for کارمزد صورتحساب" | The first two are Persian turns (the reply, the cards, the dates); the third, English with a Persian name, is English. A message in Arabic is Arabic |
| BQ2 | A receipt sent alone | After Persian messages, a receipt photo with no words; then "ok?" | Both are answered in Persian, cards and quick answers too; a statement file sent alone too. A first message with no words takes the interface language |
| BQ3 | A card changed on the phone | In a Persian thread on an English phone, change a card's description | The new card is drawn in Persian; the thread keeps «کارت تغییر کرد: …» with its title, amount and date, not the English summary |
| BQ4 | Entries in the conversation's language | A receipt printed in English, sent in a Persian conversation | The card's description is Persian; the shop's name stays as printed |

## BR. Spending and ledger answers from the books as they are (chat review 2026-11-10)

From the production chats, in a person's books kept in rials whose money is mostly Omani rials: the ledger with no currency asked came back as 0 rials with "add rates" beside it, and an empty answer was filled from the chat as if it were recorded; food asked about missed the meals eaten out; a bank's ledger brought every line of each voucher it was on, the whole opening voucher with it; "the last 5" were five lines, and a day's entries came in random order.

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| BR1 | Each currency in its own amounts | Books in rials, spending in Omani rials and rials; «این هفته چقدر خرج کردم؟» through the ledger | Each currency's own total, never added together; no "add rates". One currency only: its total in that currency |
| BR2 | Nothing found | «خرجای دیروزم رو بگو» when nothing is dated yesterday | It says nothing is recorded for yesterday and offers to look at other days or record it; it never lists what was said in the chat as if it were in the books |
| BR3 | Food | «چقدر پول غذا دادم؟» | Groceries (6110) and eating out (6180) together, each named, each currency on its own |
| BR4 | A bank's ledger | «گردش حساب ملت» where the bank is on a voucher with other accounts (an opening) | Only the bank account's lines and their total |
| BR5 | The latest entries | «۵ تا خرج آخرم» | Five entries (not five lines), newest first; entries of one day in the order they were made |
| BR6 | Answers from the tools | Any spending or ledger question | The answer is what the tools found |

## BS. Tomans, wherever they are written (chat review 2026-11-10)

From the production chats, in rial books: an invoice in tomans typed in English was carded at a tenth of its rials; a fee in tomans was carded at a thousand times its rials and refused three times with only the rough figure beside it; an invoice printed in tomans was read as rials, and its figure beat the cheque of ten times it that the user typed.

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| BS1 | Tomans written in English | A rial company: "invoice total 640M Toman"; "180million Toman"; "42000 toman" | Each is read as tomans: a card at 640,000,000 is refused with 6,400,000,000 to propose; the card at 6,400,000,000 is made |
| BS2 | A refusal says the rial figure | "42000 toman was the transaction fee"; the assistant tries 420,000,000 | Refused, and the refusal says "42,000 tomans, which is 420,000 rials"; the card at 420,000 is made |
| BS3 | A document printed in tomans | Attach an invoice whose total is printed as 175,000,000 تومان | Read as 1,750,000,000 IRR; the chat is told it was printed in tomans; the invoice and transaction OCR forms get the rial figure too |
| BS4 | The figure typed beats the document's | With that invoice read as 175,000,000 rials, the user types "cheque: 1,750,000,000" | A card at 175,000,000 is refused with 1,750,000,000 to propose; a tenth of a typed figure with no document behind it («split 1,000,000 between 10») is made |
| BS5 | A bare follow-up in a toman conversation | After «۱۸۰ میلیون تومان زدیم به حساب دیگرمان», "the fee was 42000" | The fee is carded as 420,000 rials and the reply says «۴۲,۰۰۰ تومان = ۴۲۰,۰۰۰ ریال», so the user can correct it |

## BT. A company's own banks, as the user names them (chat review 2026-11-10)

From the production chats, in a company's books: "paid … from <bank>" was credited to the chart's general «موجودی نقد و بانک»; searching the bank's own name found that general account above the bank's; money moved between two of the company's banks was booked as an expense from one and a receipt into the other; and the payment-direction check knew only English.

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| BT1 | The card goes to the bank named | A company with banks «بانک دی شمال» and «آینده غرب»: "we paid 4,000,000 for office supplies from bank dey"; «۴ میلیون لوازم اداری از حساب اینده غرب دادیم» | Each card credits the bank named, not 1110, on the card shown and the one confirmed. «برای آینده نگه دار» and «دی ماه» name no bank; with no bank named the card stays as made |
| BT2 | Search finds the bank named | Ask the assistant for «بانک دی شمال», "bank dey", «حساب آینده غرب» | The bank's own account comes first; «بانک» alone is still the general cash-and-bank account |
| BT3 | Money between the company's own banks | «۲۰ میلیون تومان از دی شمال زدیم به حساب آینده غرب و ۳۰۰ هزار تومان کارمزد گرفت» (or "moved 50m from bank dey to ayande") | One card: credit «بانک دی شمال», debit «آینده غرب». An expense from one bank, a receipt into the other, or the wrong way round is refused; the fee is a card from the bank the money left |
| BT4 | A payment said in Persian | «۴ میلیون تومان لوازم اداری خریدیم از بانک دی شمال», and the card came out debiting the bank | The card is turned round: the bank credited. «… به حساب بانک دی شمال واریز شد» is money in and is left as it is |
| BT5 | The assistant is told | — | The prompt says a named bank is that bank's account, and a transfer between own banks is one card |

## BU. The opening entry kept, and a move between categories made once (chat review 2026-11-10)

From production: a company's whole opening voucher went with the plain "delete this transaction?", one of six entries removed within a minute; and three purchases moved from one category to another one day were moved a second time the next, so the books counted the move twice.

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| BU1 | The opening entry needs its word | On a bank's transactions, delete the opening balances entry (made on the opening page or by a migration) | The page asks to type «افتتاحیه» (opening / apertura / افتتاحي); a wrong word deletes nothing. The server refuses the delete without it (409, in the user's language); any other entry is deleted as before |
| BU2 | The chat reverses the opening only when named | «همهٔ سندهای امروز رو برگردون» where the opening is the entry found | Refused: the assistant says what the opening holds. «سند افتتاحیه رو برگردون» makes the card |
| BU3 | A move between categories is made once | Move three purchases (200,000 + 300,000 + 100,000) from one expense to another; the next day ask again for one card of 600,000 | The assistant says the move is already in the books, with the dates, and asks; only when the user says to make it again is the card made. A larger move, or one after the move was taken back, is made |
| BU4 | The page has the words | Switch the language to each of the four | The title, the prompt with the word, and the "not deleted" note are in that language |

## BV. A person's places one at a time, closed when given up, and only the tools their books have (chat review 2026-11-10)

From the owner's phone: «چقدر پول داریم تو کیف پول سبز مون» got every place's money; a wallet whose money is now with the user's wife could only be "a starting balance of 0" and stayed in every list and total; asking for "operations" tools in a person's books got "No such group" back.

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| BV1 | One place asked about | Personal books with «کیف پول سبز», «کیف پول قشنگم», «کیف پول والای»: «چقدر پول داریم تو کیف پول سبز مون؟» | That wallet's money only, in each currency it holds («موجودی کیف پول سبز امروز: …»). «تو کیف پولم» (which one?) goes to the assistant, which asks |
| BV2 | One currency asked about | «چقدر پول داریم به ریال عمان؟»; "how much money do we have in dollars?" | Only the Omani rials of every place; only the dollars |
| BV3 | A place given up is closed | «کیف پول والای رو ببند، پولاش دست همسره» | Asked once where the money is now; one card per currency empties it, the last one closes it. Closed, it is in no list, total or card; undoing the card opens it again. A place holding nothing is just closed; the books' own cash and bank accounts can't be |
| BV4 | Not a starting balance of 0 | The assistant tries a starting balance of 0 for an existing place | Refused, pointing to emptying and closing it |
| BV5 | Only the tools these books have | In a person's books the assistant asks for "operations" and "dates" | Only a person's groups are offered; the dates tools are added, and "operations" is said to be not in these books — not "No such group" |

## BW. The reviews' figures (chat review 2026-11-10)

From production: a person's monthly review said net worth rose in a month of spending — the starting balances recorded that month and money changed from dollars counted as gains; a company's review said cash lasts 1.7 months beside an insight's 0.4 on the same day (two formulas: the owner chooses one, so it isn't here yet); and the review said the runway twice.

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| BW1 | Starting balances are not gains | A person records two wallets' starting balances and spends in the same month, in Omani rials | The monthly review and the report card say net worth fell by what was spent; the starting balances (and money changed from another currency) are not counted as a rise |
| BW3 | The runway said once | A company review whose suggestion says how long cash lasts | The cash line gives the cash only; with suggestions switched off, the cash line gives the months |

## BX. The chat knows where the app's own files are (chat review 2026-11-10)

From production: asked for the journal as Excel, the assistant ran the month-end checklist for the month under way, said it had no tool, and pointed to "Manager reports → Monthly close pack" in English, the wrong report.

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| BX1 | The journal as Excel | «دفتر روزنامه سه ماه اول رو اکسل می‌خوام برای دارایی» (or "I need the journal in Excel") | The reply says «گزارش‌های مدیریتی ← گزارش «دفتر روزنامه» ← «دفتر روزنامه (اکسل)»», in the user's language, with no checklist run. «کارهای پایان ماه چی مونده؟» still gets the checklist, and the close pack's place in the user's language |

## BY. One runway (chat review 2026-11-10; the owner chose the usual definition, 2026-11-14)

From production: a company's review said cash lasts 1.7 months while the insight said 0.4 on the same day. The owner dashboard, the CFO report and the reviews averaged the gross costs of the last three months with the month just begun; the insight divided cash by the net burn of the last three complete months.

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| BY1 | One runway everywhere | A company with three complete months of 400 costs and 100 sales a month, about 300 of cash, and a few days of the month under way | The owner dashboard, the CFO report, the monthly review and the insight all say about 1 month: cash ÷ (costs − sales) a month over the three complete months. The burn rate shown is the costs of those months (400); the month under way counts in neither |
| BY2 | Earning more than it spends | A company whose sales cover its costs | No runway ("not applicable"), and the CFO report says the last three months brought in at least what they cost |
| BY3 | The short-runway alert | Two months of costs, the second the month under way, and cash overdrawn | The dashboard still raises "Cash runway is short" |

## BZ. The own-codes choice kept (chat review 2026-11-10; the owner chose this, 2026-11-14)

From production: a school's books were reset six times and imported again; each time the accounts came back on the app's codes and the school switched to its own by hand.

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| BZ1 | Kept across a reset | A school switched to its own codes; the console clears its books; its journal is imported again (on the page or in the chat) | The accounts are on the school's codes again by themselves, the same codes as before, and the import's message says so («حساب‌ها دوباره با کدهای خودتان شماره‌گذاری شد»). Books that never chose their own codes import as before |
| BZ2 | When codes need a choice | As BZ1, but the new file gives one code to two different accounts | Nothing is switched; the import's message says how many codes need a choice and where: «کدینگ حساب‌ها» ← «کدهای حساب خودتان» |

## CA. Step by step, one card at a time (chat review 2026-11-10)

From production: a school's statement of 205 rows was walked step by step. Next was pressed twice, so two cards stood open; confirming the upper one moved on past the other, and its row was never posted. The statement stayed "reviewing" after every row was in the books, and rows the reader couldn't read became entries described «EMPTY».

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| CA1 | One card at a time | Step by step (web «رفع قدم‌به‌قدم» or the phone's Next); press Next again before confirming the card | No second card: «کارت ردیف ۲ بالاتر هنوز منتظر است: تأییدش کنید یا لغوش کنید، بعد ادامه دهید.» Once it is confirmed or cancelled, Next gives the following row; no row is passed over |
| CA2 | The statement done | Confirm the last row's card, then Next | «همهٔ ردیف‌های این صورت‌حساب در دفاتر است» and the statement is approved, not "reviewing" — also after another check against the books |
| CA3 | A reader's placeholder | A scanned row whose narration came back «EMPTY» (or «-», or digits only) | Its card takes the description the assistant gave, not «EMPTY» |

## CB. Receipts, one entry each (chat review 2026-11-10)

From the owner's phone: two shops' receipts sent together became one entry of their sum, with no reference, both under one guessed category; a hypermarket's receipt was guessed as groceries when it was a vacuum cleaner.

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| CB1 | Two receipts | Send two receipts from two shops in one message | Two cards, each with its own total, date, shop and number as the reference, and its own file; a card of their sum is refused and made again as two |
| CB2 | What was bought | A receipt that shows only a hypermarket's total | The assistant asks what it was (with choices) before choosing a category; with line items, it takes the category from them |

## CC. The owner's phone, 2026-11-14

Asked «چقدر توی کیفم پول هست؟», the assistant read the wallet as one figure in rials — the dollars at a rate, the Omani rials left out — and read its dollars as Omani rials too. Told it was wrong, it made a "correction" card of the two amounts just confirmed, credited to «متفرقه»; the money a company paid back for a purchase went to «طلب از دیگران»; replies ended in stray words («તારીખ», «kartaa»).

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| CC1 | A place in each currency | A wallet holding Omani rials and dollars; «چقدر توی کیفم پول هست؟» | Each currency's own amount, never one figure in rials; no "add rates" note in a person's books |
| CC2 | Money back only from where it went | After confirming two amounts into the wallet: «اشتباه میکنی یه ۴۱۲ و یه ۳۲۰ همین الان اضافه کردیم» | No correction card: the assistant reads the wallet again and names the two entries. A card crediting a category more than was spent there, or «طلب از دیگران» more than is owed, is refused; a refund of what was spent is made |
| CC3 | Money back for a purchase | «اون ۴۱۲ ریال رو از شرکت گرفتم» after a 412 purchase recorded as household spending | The card credits the purchase's category, not «طلب از دیگران»; «۳۲۰ نبود دقیقش کمتر بود» gets the card's own 318.250, not a question |
| CC4 | No stray words | A reply the model ends with «તારીખ», or a question with buttons ending «kartaa» | The reply ends at its last sentence; names in Latin letters (SHOP LLC) stay |

## CF. A statement's posted rows apart from rows found in the books (chat review 2026-11-10)

From production: a school's statement showed 140 rows "matched" when 138 of them had been posted from the statement itself.

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| CF1 | Posted, found, open | A statement of three rows: one posted from its card, one matched to an entry already in the books, one not yet in them; open Bank statements | Rows 3, «ثبت‌شده» (posted) 1, «تطبیق‌یافته» (matched) 1 — counted as they stand, in the page's language and digits |

## CG. Small fixes (chat review 2026-11-10, item 25)

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| CG1 | The integrity history | Run the audit with a duplicate payment and two back-dated entries in the books | The history records "Duplicate payments" and "Backdated entries" as warnings with their findings — they were "pass" always; a check that fails to run is recorded so |
| CG2 | A bank in Persian words | A Day Bank statement summarised in Persian | «بانک دی», never «Day», in the Persian sentence |
| CG3 | Not recorded until confirmed | The assistant's reply to a card says «… ثبت شد» or "has been recorded" | It reads «… آماده شد» / "is ready to confirm"; words about entries already in the books («ثبت‌شده») stay |

## CE. The mirror catches up (ops, 2026-11-16)

The production server pulls from the legacy mirror. From 2026-11-14 it answered 502 for days; every publish skipped it and production stayed on an older image with nothing saying so.

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| CE1 | The mirror back after an outage | Publishes run while the mirror is down; the mirror comes back | Within the hour the "Mirror sync" workflow copies GHCR's latest to the mirror (its run summary says which digest), and the server's Watchtower deploys it; while the mirror is down, each hourly run ends with a warning, not a failure |
| CE2 | Nothing to do | The mirror already has GHCR's latest | The run says «The mirror is current» and copies nothing |

## CD. Step by step in groups (chat review 2026-11-10)

From production: a school's statement of 205 rows took 139 separate confirms in step by step; one day alone had 26 small card-to-card tuition transfers, each its own card.

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| CD1 | A group like the row just recorded | Step by step; confirm the card of a card-to-card tuition row (its account set to «درآمد شهریه», edited on the card if needed); Next | One card for every other open row like it (same direction, the same first words of the narration): all to «درآمد شهریه», one voucher per day, «۲۵ ردیف دیگر مثل ردیف قبل است …»; confirmed, each row is in the books and the rest come next |
| CD2 | One that is different | Cancel the group card; Next | The rows come one at a time again, and that group is not offered again in this conversation |
| CD3 | The group card is waiting | Next again before confirming or cancelling the group card | «کارت ردیف … بالاتر هنوز منتظر است» — no second card |
| CD4 | Too few or nothing alike | Only one other row like it, or a row whose narration is only digits | One card at a time, as before |

## CH. More small fixes (chat review 2026-11-10, item 25)

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| CH1 | Imported vouchers aren't a recurring payment | A journal imported with vouchers that had no narration («سند واردشده ۱۰۱»…) | No "missed recurring payment" insight for them; a real monthly payment (rent) is still found |
| CH2 | A money account never used | A company with a bank used and another (or the chart's 1110) never used; «چقدر پول داریم؟» | Only the account with entries is listed; a person's own bank and cash places stay listed even before their first entry |
| CH3 | No talk of tools | The assistant can't do something | It says what it found, can do, or needs — never "the tool" |

## CI. The rest of the small issues (chat review 2026-11-10, item 25)

From production: Omani rials in replies as «۱٫۷» or «۶۲۹» where the app writes «۹۸۷٫۵۹۰»; a bank named with a letter dropped or moved; «یثغ ذشممشدزث» ("dey ballance" typed with the Persian layout on) answered "unclear"; and an entry's history empty unless it was made on the transactions page. "Last week" was checked: it is Saturday to Friday on a Jalali company, Monday to Sunday otherwise, in each currency. Names and figures made up.

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| CI1 | Omani rials to three places | A reply the model writes «کارت ۱٫۷ ریال عمان», «۶۲۹ ریال عمان», "59.90 OMR" | «۱٫۷۰۰ ریال عمان», «۶۲۹٫۰۰۰ ریال عمان», "59.900 OMR"; three places or more stay as they are; dollars and Iranian rials untouched |
| CI2 | Names as the books spell them | A balance reply with «آینه نیلوفر» for the account «بانک آینده نیلوفر», or a branch with one letter moved | The name as the tool gave it. «بانک ملی» beside «بانک ملت» and «کیف پولم» stay as written |
| CI3 | English on the Persian layout | Type «یثغ ذشممشدزث» | The assistant reads it as "dey ballance" and answers it (the balance of بانک دی); the conversation shows what was typed. Persian messages are never read this way |
| CI4 | Each entry's history | Confirm a card, undo it; confirm another and reverse it | `GET /audit/versions/{id}` for the entry: «create» by the user who confirmed it, then «delete» for the undo; the reversing entry has its own «create»; a cancelled card leaves none |

## CJ. Deploys from two registries (2026-11-16)

The server pulled the api only from the mirror registry through Watchtower; the mirror answered 502 for days and production stayed thirteen merges behind while GHCR had every image. Now the `deployer` service (`scripts/deploy.sh`, DEPLOY.md §5) takes each new image from whichever registry answers. Checked by hand against a throwaway registry and a registry that doesn't exist.

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| CJ1 | The first registry is down | DEPLOY_REGISTRIES lists one that doesn't answer, then one that does; publish an image | The check logs the first as not answering (and skips it for DEPLOY_RETRY_AFTER), pulls from the second and deploys; `.deploy/status` names where it came from |
| CJ2 | A new image | Publish a new `latest` | Within DEPLOY_INTERVAL the api is recreated on it (only the api); the image it ran is kept as `:previous`; `docker compose run --rm deployer once` does it at once |
| CJ3 | Nothing new | A check with the same image | No restart; status «up to date» with the commit |
| CJ4 | A broken image | Publish an image whose health check fails | After DEPLOY_HEALTH_TIMEOUT the previous image is back and healthy; the broken one isn't tried again; the next good image deploys |
| CJ5 | Mounted elsewhere | Run the deployer with DEPLOY_DIR not the stack's folder | It refuses, naming the folder to set; no second stack is started |
| CJ6 | Moving a server while both registries are down | A server that runs the mirror's image through Watchtower; neither registry answers; `sh scripts/deploy.sh` | The image already on the server becomes `:deployed`, so `docker compose up -d` keeps the api running; the first registry to answer later brings the newest |

## CK. A statement's rows in the order they happened (2026-11-16)

A bank's PDF statement lists the newest row first. With several rows on its last day, the review read the closing balance from the earliest of them and showed a gap that didn't exist. The running balances now say which way a statement runs (the dates, without them), and everything that needs "the last row" or "oldest first" uses that order.

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| CK1 | The closing balance | A newest-first statement (a PDF) with several rows on its last day; the same rows oldest first (a CSV) | The review's closing balance is the balance after the last thing that happened on the last day, in both; so is the gap the chat and the statement page say |
| CK2 | A day's voucher in order | Post a statement by rules, a voucher per day, from a newest-first and from an oldest-first statement | Each day's voucher lists its rows in the order they happened, in both |

## CL. The reviews' figures, with money back (chat review 2026-11-23)

From production: a purchase of an earlier week paid back by the owner's company made the week's review say «این هفته −۴۹۰٫۰۲۰ ریال عمان خرج کردید؛ ۱۸۳٪ کمتر از هفته‌های معمولتان»; the month's said «خانواده و هدایا: ۲۱۵٫۹۰۰ ریال عمان (۳۶۹۸٪ کمتر از ماه قبل)» against a month that a correction had left at −6.

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| CL1 | Money back from an earlier week | Four ordinary weeks of 3,000,000, one of them with a 6,000,000 vacuum cleaner under «لوازم و تعمیرات خانه»; last week 2,000,000 at the supermarket and the vacuum cleaner paid back | The review: 2,000,000 spent, 56% less than the usual week (4,500,000), and «۶,۰۰۰,۰۰۰ ریال ایران از خرج‌های قبلی برگشت («لوازم و تعمیرات خانه»)». No spending below nothing, and the category isn't among the week's top spending |
| CL2 | Against a period below nothing | A category moved out of in September (−6), spent in in October | The monthly review and the report card give it no percentage — never «۳۶۹۸٪ کمتر» — and a month's spending is compared with the month before only when both had spending |

## CM. The briefing once a day, in the reader's figures (chat review 2026-11-23)

From the owner's phone: the briefing came with the weekly reviews at noon and again alone that evening, and said «1,300.00 USD نقد موجود است» in a Persian sentence.

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| CM1 | Said with the reviews | Open the phone's chat on a day with a weekly review and a briefing; open it again; open the web chat | The reviews and the briefing the first time; nothing the second time, nor on the web, until the briefing changes |
| CM2 | Another currency in Persian | A runway insight of 1,300 dollars on hand, read in Persian | «۱,۳۰۰٫۰۰ دلار آمریکا», never «1,300.00 USD» |

## CN. A reply kept as it was said (chat review 2026-11-23)

From production: the reply was stored before its last pass, so a conversation opened again on the web showed «最近‌ترین افزایش‌ها», which the phone never did, and the model read its own stray words back.

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| CN1 | Opened again | A reply the model writes with a stray «最近», a «ثبت شد» for a card not confirmed, or «۳۳۳.۷۷»; open the conversation again | The same words as when it was said: no stray word, «آماده شد», «۳۳۳٫۷۷» |

## CO. Receipts: the printed date, what was bought, how it was paid (chat review 2026-11-23)

From the owner's phone: a MATALAN receipt printed «19/11/26 22:42» became an entry of the next day, and a restaurant's «11/20/2026, 2:06 PM» was read the same way — the reader returns the date as printed, time and all, and a date with a time was dropped. The receipts' items never reached the assistant. A restaurant's receipt printed «Bank 13.680» was carded as paid from the cash wallet named for the morning's receipt.

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| CO1 | A date with its time | Receipts dated «19/11/26 22:42», «11/20/2026, 2:06 PM», «Date: 20/11/2026 14:06:33» | The cards are dated 19 and 20 November. «۰۵/۰۸/۲۹» (a Jalali year first) is asked for, not read as a day of 2029 |
| CO2 | What was bought | A receipt with items | The items reach the assistant, and the category is chosen from them |
| CO3 | Paid by card | A receipt that says «Bank» or «Visa», sent with no words, after a cash receipt from a wallet that morning | The card is from the bank or card account, or the assistant asks which with choices — never the cash wallet; a place the user names wins |

## CP. The words for a car hired, the household's shopping, and a word two places share (chat review 2026-11-23)

From production: «اجاره ماشین برای یک هفته» found «مسکن و اجاره» at 0.99, «خرید خونه» found bank fees, and "money owed to others" nothing; «۱۰۰ ریال از پاکت …» went to «پاکت توی کیفم» one day and «پاکت توی کشو» four days later.

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| CP1 | The search | In a person's books: «اجاره ماشین», "car rental", «خرید خونه», "money owed to others" | حمل‌ونقل (6130), خوراک و سوپرمارکت (6110), بدهی به دیگران (2130) first; «اجاره» and "rent" are still the rent |
| CP2 | One word, two places | «۱۰۰ ریال از پاکت جابه‌جا کردم به کیف پول قشنگم» with two envelopes | The assistant asks which envelope, with both as choices; «از پاکت توی کشو» needs no question |

## CQ. A person's ledger says what is owed (chat review 2026-11-23)

From production: «پرداختی های امین چی بودن؟» read Amin's lines — 5,806.15 dollars credited to «بدهی به دیگران» — with a signed net of 0, which reads as nothing owed.

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| CQ1 | A person's lines | Ask the ledger for Amir's lines, no account named | Each currency's signed net is what is owed (300 Omani rials, 333.77 dollars); lines of accounts of different kinds give no signed net, never 0 |

## CR. What the assistant is for, and an empty book (chat review 2026-11-23)

From production: a new user asked what the assistant could do and was told stories, ad copy, translation and image prompts; "How much money do I have?" in her empty books was answered «0 IRR» and nothing more; her questions about fire ants, hair colours and a picture of them were answered at length.

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| CR1 | "What can you do?" | «تو چه قابلیت‌هایی داری؟» | What the app does: recording from messages, receipts and voice notes as cards to confirm, balances, spending, people, budgets, goals, reviews — nothing it doesn't do |
| CR2 | An empty book | "How much money do I have?" or «ارزش دارایی خالصم» in books with no entry | The figure, then «هنوز چیزی ثبت نشده است. بگویید چقدر و کجا دارید …»; not once there is an entry |
| CR3 | Nothing to do with money | «راجع به مورچه‌های آتشین بهم بگو», «یه عکس generate بکن», «من از رنگ آبی و نارنجی خوشم میاد» | One short, friendly sentence that the assistant is here for their money, with an example — not an answer (the owner's choice, 2026-11-23). A greeting gets a short reply; accounting questions are answered |

## CS. A wallet's balance in doubt (chat review 2026-11-23)

From production: «۱۰۰ ریال از پاکت جا به جا کردم به کیف پول قشنگم» was taken from «پاکت توی کشو», empty since a purchase took all of it on 24 October, and left it at −100; told «بنظرم داری اشتباه میکنی», the assistant added the wallet's 68 entries up again and said the balance was right. The sum was the sum; three of its entries were in doubt — 100 from the same envelope on 13 and 14 November, and a card receipt paid from it (CO3).

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| CS1 | A move from an empty place | A person's wallet holding 39.75 Omani rials; «۱۰۰ ریال از کیف پول قشنگم گذاشتم توی کیف پول سبز» | Refused: the assistant asks with choices which place the money came from, naming those holding enough. Moving 30 is a card as before, and so is spending more than a wallet holds (its earlier money may not be in the books) |
| CS2 | "I think you're wrong" | Two moves of 50 from the green wallet into the pretty one on two days running, and a purchase that takes it below zero; ask its balance, then say it's wrong | The assistant doesn't say the balance is right: it says the latest entries and the ones in doubt — the 50 twice in a day, the day it went below zero — and asks which isn't as they remember; it changes nothing on its own |

## CT. A place counted (the owner, 2026-11-23)

The owner counted his wallet, an envelope and another wallet and asked how to say it in the app. The books said 274.815 Omani rials where the wallet held 59.9; the difference had to be worked out by hand and given back as a figure, and the assistant's rule was never to make a "correction" card of its own.

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| CT1 | Say what's in it | «شمردم، توی کیف پول قشنگم ۲۰ ریال عمان هست» with 39.75 in the books | The assistant asks once what the 19.750 was (spending forgotten — «متفرقه» when they don't know —, given to someone, moved to another place); then one card of the difference, and the wallet reads 20. More than the books asks where it came from (income, a person, a place, money there before the books). A count that matches says so, with no card; a place of several currencies is counted one currency at a time. A card confirmed in between is taken into account: what they counted is what the place reads |

## CZ. The web page from the keyboard and a screen reader, and the code behind it tidied (review 2026-11-28)

A review of the web front end. Keyboard and screen-reader users had no way past the sidebar to the page, no Escape in a dialog and Tab wandering out behind it, column headers that didn't say they were, and a chat that read out its whole message list and the "thinking" caption every 2.2 seconds. The shared files' names were joined with «،» in English. Behind the page, code for the removed voucher chat was still loaded, and invoice, recurring and budget code sat in the voucher file, the voucher form's Save in the reports file, and the manager report was defined in one file and replaced from another. Scenarios CZ7–CZ8 check that nothing moved changed what the page does.

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| CZ1 | Skip to the page | Any page; press Tab once, then Enter | "Skip to main content" (in the page's language: «رفتن به محتوای اصلی», «Saltar al contenido principal», «الانتقال إلى المحتوى الرئيسي») shows at the top on the first Tab; Enter puts focus on the page's content, past the sidebar. The address keeps its page (`#ledger` stays `#ledger`) and the page doesn't change |
| CZ2 | Escape in a dialog | Parties → delete a party (the confirm dialog), press Escape; then an invoice's ⋯ → Credit note (the amount prompt), Escape | Each dialog closes as Cancel would — nothing deleted, no credit note — and focus is back on the button that opened it. In the amount box Escape still cancels once, not twice |
| CZ3 | Tab stays in the dialog | Invoices → Edit an invoice; Tab past the last control, Shift+Tab from the first; open the date picker of a date field in it and use its arrows and Escape | Focus goes round inside the dialog, never to the page behind it; the date picker keeps its own keys and Escape closes only the picker. Escape again closes the dialog, focus back on Edit. A dialog opened with nothing focused in it (an account's entries from the ledger) puts focus on its first control |
| CZ4 | The chat, read aloud | With a screen reader, send «موجودی نقد چقدره؟», then a message the assistant thinks about; then open an earlier conversation | The "thinking" line is read once, not every 2.2 s; each new reply is read once; cards and chips aren't read out on their own, and an earlier conversation opening reads nothing |
| CZ5 | Column headers | With a screen reader, move along a row of the ledger, the invoice list, a manager report and a table in a chat answer | Each cell is read with its column's header |
| CZ6 | Shared files named in the page's language | On the phone, share two files into the app in English, then in Persian | The confirm reads "a.pdf, b.jpg" in English and «a.pdf، b.jpg» in Persian (the Persian comma only right to left) |
| CZ7 | Manager reports after the tidy-up | Manager reports → Accounts payable → Run; Sales by product with "Widget" in the product filter; a balance sheet, then click one of its chart's bars | Accounts payable shows its table, total and aging doughnut (not the balance sheet); the sales report and its trend chart are for Widget only; a bar opens what changed in that section, and another report's bar opens its entries |
| CZ8 | The voucher form and the invoices page after the tidy-up | Vouchers: an unbalanced voucher, then a balanced one in another currency; Invoices, Recurring and the dashboard's budgets: open, edit and delete one of each | The unbalanced voucher is refused with both totals; the balanced one asks to confirm with each account's name, asks for the rate when the currency isn't the base one, saves, and the form and its totals bar start again. Invoices, recurring rules and budgets load, edit and delete as before |

## CV. What the backend promises, kept (review 2026-11-28)

A review of the server found promises the code did not keep: a chat card said "needs approval" and Confirm posted it; a suspended company's old sessions came back when it was reactivated; every restart made `admin` a super-admin again; invoice numbers and سامانه مؤدیان serials were unique only while two requests didn't meet; one failing alert channel sent the digest to the others every minute; and several write pages left no audit trail.

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| CV1 | The card and Confirm agree | Settings → Expenses: approval threshold 1,000, no assistant limit; in chat record a 5,000 expense and press Confirm. Then set the assistant's limit (Settings → AI assistant) to 3,000 and the expense one to 50,000 and do it again | The card says it is over the approval threshold (1,000, then 3,000) and Confirm sends it for approval — nothing is posted until someone else approves. The lower limit that is set applies (the assistant's catches that much or more, the expense one more than it); under both limits it posts on Confirm, and the card says nothing about approval |
| CV2 | A suspension ends sessions for good | A company's owner signed in on the web and on the phone; the super-admin suspends the company, then reactivates it | Neither the old cookie nor the phone works after reactivation (401; the phone's refresh is refused and the device shows as signed out); signing in again works. Other companies' sessions are untouched |
| CV3 | A restart changes nobody | Take the super-admin flag away from `admin` (another super-admin exists), give a super-admin no company, rename `admin`; restart | `admin` stays as it was set, the company-less super-admin stays company-less, no new `admin` appears. A fresh install still comes up with `admin` as super-admin in the Default company; a platform with no super-admin at all gets `admin` back as one |
| CV4 | One live invoice per number | Issue sales invoice INV-7, void it, issue INV-7 again, then a third INV-7; two INV-7s sent at the same moment | The second INV-7 is accepted (a voided invoice gives its number up); the third is refused with "Sales invoice number 'INV-7' already exists". A purchase INV-7 is fine. When two requests race, one gets the same 409, never a 500; changing a canceled invoice back to draft, or a bill's kind, onto a live number is refused too |
| CV5 | One serial per tax number | Export two invoices to سامانه مؤدیان at the same moment | Each gets its own serial and 22-character tax number; the database refuses a second invoice with a company's serial, and the export takes the next free one |
| CV6 | One channel down | Digest on "all" channels; Slack answers, Telegram is unreachable | The digest goes to Slack (and e-mail) once that day; Telegram's failure is logged and not retried that day, and the others are not sent again |
| CV7 | Every write leaves a trail | Add, change and remove a shareholding; post a contribution or dividend; create, settle, bounce, deposit, return, endorse, register (Sayad), print and delete a cheque or instalment; change the cheque print layout; create, change and delete a recurring rule, and let one post; change the company profile (an IBAN) and upload a logo | Each shows in the audit log with who did it and what changed (a profile change lists each field's old and new value) |

## CY. The iPhone, iPad and Mac app catches up with Android (review 2026-11-28)

From a review of the Apple app against the Android one: a voucher undone under its card came back as "Recorded" when the conversation was opened again; a card waiting for a second approval printed `waiting_for_approval`; a cash figure with an unnamed account fell back to a plain sentence; iPads were listed under the user's devices as "iPhone"; only the latest 100 messages of a conversation could be read; tables, approvals and documents were sentences; no file, voice note, streamed step or update screen.

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| CY1 | An undone entry, opened again | On the Mac, confirm "paid 20 for lunch", Undo it; open another conversation, then this one again | The card says «Undone — the books are as before», not "Recorded"; a card posted and kept says "Recorded · its voucher · its date" |
| CY2 | Every state in words | Open conversations holding a card waiting for a second approval, one rejected, one changed on the card, one expired; app in English, then Persian, Arabic, Spanish | Each says where it stands in the user's language («در انتظار تأیید دوم», "Rejected", "Changed — the new card follows" …); never `waiting_for_approval`, `replaced` or any server word |
| CY3 | A figure with an unnamed account | "How much cash do we have?" with a cash account that has no name | The figure card with its breakdown; the nameless line shows "—", not the whole answer as one sentence |
| CY4 | Tables | "What did we spend on this month?", "Which invoices are unpaid?", "How are the budgets?", "Sara's pay", net worth with gold | Each a table: spending by category; invoices with number, due date, overdue in red; budgets with a bar and "x of y"; pay runs; holdings with what today's rate adds. One currency is named once above the rows, several on each row; Persian rows read right to left |
| CY5 | Approvals | A voucher above the threshold: Confirm it as the clerk; sign in as the owner on an iPad, open Approvals | The clerk's card says it waits for a second approval. The owner sees who asked and when, Approve / Reject: Approve posts it ("Recorded" with Undo under it); Reject asks for a reason (optional) and the card says "Rejected". The clerk's own request offers Withdraw |
| CY6 | Documents | Ask for invoice INV-1042, then for Sara's payslip; tap the PDF, then Share | The PDF opens in Quick Look (fetched with the session, never without it); Share offers the system share sheet; offline, a translated "The document didn't download" |
| CY7 | The device's name | Sign in on an iPad, then on an iPhone and a Mac; look at the devices on the web | "iPad" (ipados), "iPhone" (ios), the Mac by its name (macos) |
| CY8 | A long conversation | Open a conversation of 150 messages; scroll to the top | The latest 60 first, at the bottom; at the top "Earlier messages" loads the 60 before and the reader stays where they were; when none is left, the button goes |
| CY9 | A file with a message | Attach a photo of a receipt (HEIC from the iPhone), then a 3 MB bank statement CSV; send with "record these" | Each shows as a chip (tap to remove) with "Uploading… n%"; the HEIC goes as a JPEG; the CSV in pieces of up to 1 MB, going on where it stopped after a dropped connection; the message is answered with the files read, and the bubble lists them |
| CY10 | The streamed answer | Send "How much cash do we have?" | While it works, the step the server is on ("Reading the books…") instead of a silent "Thinking…"; the stream cut short is asked once more over /chat with the same id, and answered once |
| CY11 | A voice note | Hold the microphone, say "paid 20 for lunch", let go; then just tap it | The words appear in the composer to check before sending; a tap alone says to hold it while speaking; with the microphone refused, a translated line says to turn it on in Settings |
| CY12 | An app too old | Raise the server's minimum app version above 1.0.0; open the app, or send a message | A screen says, in the user's language, that this version is too old and to update; "Try again" asks the server again; the session is kept for after the update |

## CX. The Android app: an old version, the lock, a figure's parts, notifications, the widget's amounts, the end of a session (review 2026-11-28)

From a review of the Android app: told it was too old (426), the outbox asked the server again and again without a pause, and no screen ever said to update; the app lock asked again at every rotation; the figure card left out the day and the parts the server sends; a long notification feed could tell old things again, and two of them could replace each other; the widget's amounts went through a Double; leaving a screen during a call showed "Job was cancelled" as an error; and a token refused again after a renewal ended the session on most calls but not on a streamed turn or a document.

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| CX1 | Messages waiting when the app is too old | Two messages typed offline; the server's minimum version raised above the app's; the network back | One request, not a loop: the messages stay under their bubbles, waiting, not refused, and nothing retries in the background; they go once the app is updated. A session that ends meanwhile stops the sending the same way (the app signs out as before) |
| CX2 | "Update the app" | Raise `MOBILE_MIN_APP_VERSION` above the app's; open the app signed in, signed out, and in Persian, Arabic, Spanish and English | Any call answered 426 `upgrade_required` shows a full screen in the phone's language: update the app, the version needed («نسخهٔ ۰.۲.۰ یا جدیدتر لازم است»), what was typed is kept. No store link while the app's config names none. The session isn't ended: after the update the same person is still signed in |
| CX3 | The app lock and a rotation | App lock on; unlock; rotate the phone, switch dark mode, change the language in Android's settings | Still unlocked. A cold start asks; so does coming back after two minutes away, also when the activity was recreated meanwhile (the language changed while away); a process Android ended starts locked |
| CX4 | A figure's day and parts | «موجودی نقد و بانک چقدره؟»; «دارایی خالص من چقدره؟»; "Bank Mellat balance?" | The figure card says «به‌روز ۱۸ مهر» (its `as_of`, in the books' calendar) and lists its parts under it: بانک ملت ۱,۰۰۰,۰۰۰,۰۰۰ and صندوق ۲۴۰,۰۰۰,۰۰۰; net worth its assets and debts; one account's balance only its day |
| CX5 | Each thing told once, each its own notification | Notifications on; more than 300 feed items over time; two items whose keys share a hash code ("insight:Aa", "insight:BB") | Only what left the feed longest ago is forgotten: nothing still in the feed, nor the newest, is told again. Two items are two notifications, neither replaces the other |
| CX6 | The widget's amounts exactly | Cash of £12,345,678,901,234,567.89, or rials past 9,007,199,254,740,992; a budget left of £0.10 | The widget shows every digit and the pence, and keeps them so between refreshes; what an earlier version kept still reads |
| CX7 | Leaving during a call | Confirm a card, then sign out (or the person changes) before the answer | Nothing is taken for a failed call: no "Job was cancelled" under the card, no "voice note failed", no empty list of conversations from a cancelled load |
| CX8 | The session refused during a stream or a download | The access token expires; it is renewed; the server refuses the new one too, on a chat turn (streamed) and on opening an invoice's PDF | Signed out as on every other call: the sign-in screen, nothing of the person left on the phone |

## CU. Telegram and Bale on their own (the owner, 2026-11-28)

The owner wants people who only use the bot to need nothing else: no app to make an account, no app to link the chat, no report page to fetch a file from. Until now a chat could only be linked with a code made in the app, the bot took only text and voice notes, and a turn skipped the web chat's own steps before the model.

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| CU1 | Signing in in the chat | In a chat no one is signed in to: `/start`, then **Sign in** (or `/login`); the username; the password | Asked one at a time; each answer (the password above all) is deleted from the chat at once; «Signed in to … as …»; an audit row "login — Telegram chat (password)". A wrong password asks for the username again and counts toward the web's limit (five per username in 15 minutes, then «Too many tries»); the first password («admin») is refused until it's changed on the web; a suspended company is told so |
| CU2 | Two-step sign-in | The same for a user with two-factor on | After the password, the 6-digit code (or a recovery code) is asked; its message is deleted; a wrong one asks again, a right one signs in; after five minutes the password is asked again |
| CU3 | A new account in the chat | With sign-up on (ALLOW_SELF_SIGNUP): **New account** (or `/signup`); a username; a password | A taken or spaced username asks for another; a weak password is refused with the reason and its message deleted; then a person's own books, in the language of their Telegram app, signed in at once. With mail set up the e-mail address is asked before the password, and the chat signs in only after it's confirmed. With sign-up off, `/signup` says so and the greeting has no **New account** button |
| CU4 | Stopping half way | `/cancel` during a sign-in; or wait ten minutes before the password | «Stopped»; after ten minutes the next message gets the greeting, never taken as a password. `/login` in a chat already signed in names who it is; `/start` there starts a new conversation |
| CU5 | Linked from the app | The app's account menu → Telegram → the link | Signs the chat in as before («Signed in to …»), alongside the chat's own sign-in |
| CU6 | Signed out with the rest | Change the password on the web (or "sign out everywhere", or a suspended company); then write in the chat | «This chat was signed out …»; nothing reaches the assistant; `/login` works again. `/stop` signs the chat out |
| CU7 | The web chat's own turn | Write in the chat: a spend, a question, a bare file path | The same as the web chat — its quick answers, its steps before the model, a statement's steps; a card shows what, how much, when and each line with its account's name (as the phone draws it), with Confirm / Cancel; a question's choices are listed under it. Cancel withdraws an approval the card had asked for |
| CU8 | Files in and out | Send a photo of a receipt (with or without a caption), a PDF, a CSV or Excel statement; ask «دفتر روزنامهٔ فصل پاییز رو اکسل بفرست» or "send me August's close pack" | The file goes in as the web's attachments (photos at their largest size, 20 MB at most; a larger one or an unknown type is refused, saying why) and is read as on the web. The journal's Excel or the close pack comes back as a document in the chat — and on the phone as a file to open; an invoice confirmed in the chat sends its PDF. Through the relay alike |
| CU9 | Nothing lost | The server stops half way through a turn, or doesn't answer the relay | The update is handled again on the next try (the relay keeps its place and sends it again); one handled to the end is never handled twice |

## DA. Support: a chat with the support desk, answered from the owner's Mac (the owner, 2026-11-28)

The owner wants a support button: someone who meets a problem writes to support, which is Claude, and what needs fixing is fixed — the night shift reads the support chats too. All of the desk runs on the owner's Mac (Nightshift), never on the server, so Claude needs no credentials there.

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| DA1 | Writing to support | Any signed-in person (any role): the headset button beside the bell → write "the ledger page shows an error" | The panel opens with a few words on what helps; the message is kept with the page, the app's version, the language, the screen and the last failed requests with their request ids. "Away right now" while no desk is online; "● Online" while it is. An empty message is refused; past 30 messages a day, the person is told, in their language |
| DA2 | A screenshot | 📎 (or paste a screenshot into the box), then send | A picture or a PDF goes with the message; a CSV or another file type is refused; an attachment that isn't the person's (another company's, a voucher's) is refused |
| DA3 | The desk's queue | The desk (Nightshift on the Mac) fetches with its key | Each waiting message comes once, oldest first, with who wrote it (username, role, language), their company (kind, locale, currency) and the conversation so far. A message taken and not answered for ten minutes comes back; one answered doesn't. A wrong key gets a plain 404 |
| DA4 | The reply | The desk answers | It shows in the open panel within seconds; with the panel shut, the button's badge counts the unread replies and the bell has one "Support replied" line with the newest reply (and a push to the person's devices). The bell line opens the panel; reading clears the badge and the line — and the next reply rings again |
| DA5 | Online | The desk checks in every minute | "● Online — usually answers within a few minutes" while it was seen in the last three minutes; "Away right now — your message is kept…" otherwise |
| DA6 | The desk reads a screenshot | The desk downloads an attachment | Only a file attached to a support message; any other id is a 404 |
| DA7 | The desk key | Settings → Support desk (platform admin) | **Make a desk key** shows the key once (only its hash is kept); a new key stops the old one; **Turn off** stops the desk. Owners and everyone else can't reach it. The key survives a deploy (it was moved into the Default company by the boot's backfill: the desk got 404 after every deploy) |
| DA8 | From a phone | The phone apps' Support | The same conversation; the message says it came from Android or iOS; replies are unread until seen there or on the web |
| DA9 | From the Telegram/Bale bot | In a signed-in chat: `/support`, then "the VAT report is empty" (or a screenshot, or a voice note); or `/support the VAT report is empty` in one line | It goes to the same support conversation, not the assistant ("Sent to support — the reply comes here"). The desk's reply comes back to the chat as «💬 Support: …» — at once from a bot on a webhook, within seconds through the relay (it fetches the server's outbox). `/done` goes back to the assistant. A person who then writes from the web gets the next reply on the web only |

## DB. Support on Android (2026-11-28)

The phone gets the web's support conversation (DA1–DA8): the same thread, reached from the account sheet or from a "Support replied" notification, with what the app knew sent along so the desk can find the problem in the server's log.

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| DB1 | Opening Support | The avatar → **Support** (any role, any language) | A full screen: ← back, «Support» and whether the desk is online; before the first message, a few words on what helps (the screen, what you did, what you expected, a screenshot). The conversation is the web's: messages written on the web are there, oldest first. Back (the arrow or the phone's back) returns to the chat as it was |
| DB2 | Writing, with a screenshot | 📎 → **Choose a photo** (or **Choose a file** for a PDF) → write "the ledger shows an error" → Send | The file uploads first (its name above the box, ✕ takes it off), then the message goes with it; it shows on the end side (the left in Persian and Arabic) with the time under it. A message of only a screenshot goes too; an empty one can't be sent; a file over 20 MB is refused on the phone with «That file is over 20 MB.»; at most five files a message. A screenshot goes as it is (PNG, JPEG, WebP), a HEIC photo as a JPEG |
| DB3 | What the message carries | Make a call fail (e.g. the server stopped mid-turn), then write to support; the desk reads the message | Its context: the screen the person came from (`chat`, or `support` when opened from the notification), the app's version, the language, platform `android`, the screen's size in dp, and the last ten calls the server refused (method, path, status, `x-request-id`, time) — a turn that failed in its stream too. Support's own calls and a renewed 401 aren't among them. The thread's channel says Android |
| DB4 | A reply | The desk answers while Support is open; then again with the app on the chat | Open: the reply appears on the start side within five seconds and is marked read (the web's badge and bell line go too). On the chat: a red dot on the avatar and the count beside **Support** in the account sheet, after the app is opened or comes back; opening Support clears both |
| DB5 | "Support replied" | Notifications on; the desk answers while the app is closed; wait for the hourly sync | One notification «Support replied» with the reply's first words (never past the app lock: there only the title); the same reply is never told twice, the next one is. Tapping it opens Support (after the lock, if it's on); reading the reply in the app takes the notification away |
| DB6 | Refused | Send a 31st message in a day; or send with no connection | Past 30: the server's words in the person's language above the box («You've sent 30 messages to support today…»), the typed words kept. Offline or any other failure: «Couldn't send it — try again.», the words and the screenshots kept to send again; a tap on the notice dismisses it |
| DB7 | Right to left and the time | The phone in Persian (then Arabic, Spanish, English) | Every word of the screen in the phone's language («پشتیبانی», «● آنلاین — معمولاً ظرف چند دقیقه پاسخ می‌دهد»); the person's messages on the end side and the desk's on the start side, each message in its own direction; under each, the hour today («۰۹:۰۵») or the day and the hour before («۶ آذر، ۱۲:۰۰»), in the books' calendar and the person's digits, at the phone's own time |
| DB8 | Polling only while it shows | Open Support and leave it; put the app in the background; come back; sign out and in as someone else | It asks every five seconds only while on screen and in front, not in the background; back in the app it asks again at once. After signing out the next person sees their own conversation, never the last one's |

## DC. Support on iPhone, iPad and Mac (2026-11-28)

The web page's headset button now has its twin in the Apple app: the same conversation with the support desk (Claude in the owner's Nightshift, on their Mac), over `/api/mobile/v1/support` (apple/README.md, DEPLOY.md §16).

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| DC1 | The headset and its badge | Signed in on an iPhone, an iPad or the Mac, any role; the desk replies while Support is shut | The toolbar's headset (beside Approvals, with room for all of them on the Mac's sidebar) counts the unread replies in red within a minute: «۲» in Persian, "9+" past nine; VoiceOver says "Support, 2 unread" |
| DC2 | Opening Support | Tap the headset | A sheet titled "Support" («پشتیبانی», «الدعم», "Soporte"): the same conversation as the web panel, the person's messages on the trailing side, the desk's on the leading side, each with "You · 14:05" or "Support · 14:05" (Persian: Persian digits, the Solar Hijri date on older days). The replies are marked seen at once: the badge goes, here and on the web's headset and bell |
| DC3 | Online or away | The desk checked in within three minutes; then not | "● Online — usually answers within a few minutes" in green; "Away right now — your message is kept and answered as soon as support is back" |
| DC4 | Nothing yet | A person who never wrote to support opens it | "Tell us what went wrong or what you'd like to do: the screen, what you did and what you expected. A screenshot helps…"; the box asks "What went wrong? Which screen, what you did, what you expected" |
| DC5 | A message with what the app knew | Write "the ledger shows an error", Send | It shows at once on the trailing side; the desk's `pending` has it from `ios` with its context: the page ("chat", or "chat/<conversation id>"), the app's version, the language, `platform` "ios", the window's size ("1000x668"), a user agent naming iPhone, iPad or Mac (`ios`, `ipados`, `macos`) and the system, and the last ten calls the server refused (method, path, status, `request_id`, time) — not support's own calls, not an expired token that was renewed |
| DC6 | A screenshot or a PDF | 📎 → Choose a photo, or Choose a PDF; then Send | Uploaded first (`/support/attachments`), shown as a chip to remove; sent with the words, or alone; the bubble says "1 file(s) attached" and the desk downloads the same bytes. A HEIC photo goes as a JPEG; over 20 MB says "That file is over 20 MB." without uploading; a type the server refuses shows its words; five at most to a message |
| DC7 | The reply, Support open | The desk replies while the sheet shows | Within five seconds, on the leading side, already seen (no badge, no bell line). Only what came after the newest message is asked for (`?after=` with the server's own time, its "+00:00" kept, not turned into a space); a reply written while a message was being sent isn't skipped, and nothing shows twice |
| DC8 | Refused, offline, signed out | The 31st message of the day; Send offline; the session ends, or the app is too old, while Support polls | The server's words in the person's language («امروز ۳۰ پیام به پشتیبانی فرستاده‌اید…») with the words kept in the box; "Couldn't send it — try again." offline; an ended session goes to sign-in, a 426 to the update screen; a poll that fails says nothing and the next one tries again |
| DC9 | Right to left | A Persian or Arabic user; an English reply from the desk; Persian typed in an English app | The whole sheet right to left: the person's messages on the left, the desk's on the right, the status and the box too; each message reads in its own direction (an English reply left to right in Persian, a Persian message right to left in English) |

## CW. Backups, the live copy, the publish and the nightly eval say "done" only when they are (review 2026-11-28)

An ops review found five places that reported success without having it: the nightly backup logged a failed `pg_dump` as done and marked the day backed up; the live copy stamped a full file sync while it couldn't reach the server, so the watchdog never noticed an outage; a manual "Publish image" run from any branch put an untested `latest` on production within minutes; the nightly AI eval showed green every night without a key, never having run; CI jobs had no time limit. The public repository also named production's host, the mirror registry, the server's network address and the owner's own folders. Checked by `tests/test_ops_scripts.py`, `tests/test_ops_config.py` and `tests/test_watchdog.py`.

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| CW1 | A backup that fails part-way | `pg_dump` (or a tar) fails during the nightly backup at BACKUP_HOUR; also with BACKUP_ON_START=1; also a `.tmp` left by a container stopped mid-dump | `[backup] FAILED: pg_dump writing db-…` in `docker compose logs backup`, no `.tmp` left, the day not marked done; tried again an hour later and every hour until one works, then not again that day. A start-up failure doesn't stop the container. A leftover `.tmp` older than 6 hours is removed. `docker compose run --rm backup once` exits non-zero when it failed. `scripts/backup.sh` leaves no truncated dump |
| CW2 | The server out of reach of the live copy | The network or sshd down while the `files` service syncs; then one folder missing on the server; then one rsync failing | Out of reach: each folder logged "couldn't reach the server (ssh exit 255)" and `data/files/.last-sync` not touched, so after 30 minutes the watchdog says the files aren't being copied. A folder that isn't on the server is skipped and the rest stamped. A failed rsync: no stamp |
| CW3 | Publishing by hand | Run "Publish image" from the Actions tab on main, on a commit whose CI failed or hasn't finished; on main after CI passed; on another branch; push a `v1.2.3` tag | Failed or unfinished CI: the run fails at its first step, nothing published. CI passed: `latest` and `sha-…`. Another branch: only `sha-…`, which no server deploys unless pinned with DEPLOY_TAG. A tag: `1.2.3`, `1.2`, `1` and never `latest` |
| CW4 | The nightly AI eval with no key | Remove the AI_EVAL_API_KEY secret; let the schedule run, or run it by hand | "Eval key" passes with a notice "AI eval not run: AI_EVAL_API_KEY is not set"; "AI eval" shows as skipped, not passed. With the key it runs as before |
| CW5 | A job that hangs | Any job in any workflow stuck (a test waiting on a socket) | It fails at its `timeout-minutes` (CI tests 40, PostgreSQL 40, browser 30, lint 10, publish 30) rather than six hours; the required checks keep their names; the PostgreSQL run reports up to 25 failures |
| CW6 | The watchdog without production's address | `watchdog.env` with no APP_URL; then with one; install or update with `ops/watchdog/install.sh` | No address: `--status` shows `prod APP_URL is not set in …/watchdog.env` and after two rounds Telegram says so; nothing is fetched. With one, `/health` there is checked. `watchdog.env` is `-rw-------` after every install, including one an older install left readable |
| CW7 | Secrets of the ops tools inside the repository | Run the relay, the watchdog or the live copy from their folders in a clone; `git status` | `ops/telegram-relay/token.env`, `ops/watchdog/watchdog.env`, `ops/watchdog/state/` and `ops/live-copy/.env` are not offered for commit; `.env.example`, `.env.prod.example` and the other examples still are |
| CW8 | Nothing about the servers in the public repository | Search the repository (outside the relay and the apps) for the production host, the mirror's host, a private address or a home folder | None. Workflows read the mirror's host from the repository variable MIRROR_REGISTRY (unset: its steps and Mirror sync are skipped); a server lists the mirror in DEPLOY_REGISTRIES in its `.env` (unset: GHCR only); the watchdog reads APP_URL from `watchdog.env` |
| CW9 | The Mac's own DNS fails for the server's domain (2026-12-07 → 12: NetBird answered for it and its exit node was out of reach; 4½ days without the bot) | The relay and the watchdog run while this Mac can't look up the server's name but public DNS can | The relay keeps working: its container asks public DNS (8.8.8.8, 9.9.9.9, 1.1.1.1; `RELAY_DNS_1..3` in its `.env`). After two rounds the watchdog says "This Mac can't look up the server's address (…). The site itself is up (reached through public DNS)…", names the resolver this Mac asks for that domain and, when it is NetBird's, says to check NetBird; a relay stuck meanwhile is said to be "because this Mac can't look up the server's address". When public DNS can't find it either, or the site doesn't answer at that address, the usual "isn't answering" is said. The relay's log names an error with no message ("polling failed (ReadTimeout)") |

## DD. The AI provider's key: where it comes from, and never in plain text (2026-12-17)

Metis rejected production's key from 2026-12-06, and for eleven days the chat said "try again in a moment — the
owner can check Settings → AI providers". Production's key came from the server's `.env`, which wins over one saved
in Settings, so a key put there would have stopped working at the next deploy. The AI settings saved in the database
weren't loaded at all: the fallback to the old per-company rows sorted by a column `app_settings` doesn't have. Those
rows still held a Metis key in plain text, in the database, the live copy and every backup.

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| DD1 | Old per-company AI settings | A database with `ai_config` rows per company (an install from before 2026-09-24), with or without the platform row; deploy | Migration 092 deletes the per-company `ai_config` rows, keys and all; the platform row and every other setting stay. Loading the AI settings reads only the platform row and never fails on the old ones; a platform row saved in Settings still applies (its key decrypted, unless `.env` sets one) |
| DD2 | A key the server's `.env` sets | `METIS_API_KEY` set; a super-admin opens Settings → AI providers with Metis chosen and types a key, or `-` to clear it (the same for Claude and `ANTHROPIC_API_KEY`) | The key field is disabled with "This provider's key comes from the server's .env (METIS_API_KEY)… put the new key there and restart the app", in the user's language. A key sent anyway gets a 409 saying the same, and nothing changes — not the key, not the model sent with it; without a key the rest saves. A provider whose key isn't in `.env` takes a typed key as before. `GET /admin/ai-config` says `key_from_env` per provider and never shows a key |
| DD3 | The provider rejects the key | The provider answers 401 (Metis, Claude); someone asks the assistant something | The chat says "The AI provider rejected the assistant's API key, so it can't answer until the owner puts in a new key. Trying again won't help.", with the technical line after it, which now says where the key goes ("The key comes from the server's environment (METIS_API_KEY): put a new one there and restart the app." or "Put a new one in Settings → AI providers."). The header stays `X-Error-Code: ai_unavailable` (the phones and the bots read it as before) with `X-Error-Reason: key_rejected` |

## DE. What went wrong for each person, for the daily review (the owner, 2026-12-18)

Metis rejected production's key for eleven days (DD) and the night's chat review saw only two questions with no
reply: the app kept an AI call as "error" with no reason, and a failed request was a line in the server's log. The
owner wants Nightshift to read every customer's day — their chats, what they did, what got in their way — and fix
what it finds. The app keeps the "what got in their way"; Nightshift reads it from the live copy.

| ID | Scenario | Steps | Expected |
|----|----------|-------|----------|
| DE1 | Why an AI call failed | The provider answers 401, 402, 429 or 5xx, times out or can't be reached (chat, OCR, speech, suggestions) | `ai_usage_events.error` says why in a line: "HTTP 401 from api.metisai.ir (the API key was rejected): …", "timeout talking to …", "can't connect to …". Never a key (a masked one neither) or a URL's query; a call that answered has none |
| DE2 | A request that failed a person | A signed-in person meets a 4xx (not 401) or a 5xx, on the web, a phone or the bot; the assistant can't answer | One `user_problems` row: who (user, company), where (method, path, its route template), the status, the API's error code (`ai_unavailable, key_rejected`) and the request id. Nobody signed in: only 5xx are kept, so scanners' 404s stay out. The probes, the desk's door and the page-error report itself are never kept. Keeping a problem never breaks the reply |
| DE3 | The page's own script errors | A script error or a promise that failed on a bug (TypeError, ReferenceError…) in the web app | The page sends it to `POST /client-errors` two seconds later, a few at a time and at most ten a page load, with the script's file and line and the page's route; it is kept as a `page_error`. Over twenty reports in ten minutes from one person are dropped; more than five in one report, or none, is refused |
| DE4 | Kept for a month | Problems older than 30 days | Pruned now and then as new ones are written |
| DE5 | The desk tells a person their problem is fixed | The owner taps "Tell them" on Nightshift's card after a fix merges | `POST /desk/notify` (desk key) writes to the person's support conversation — made if they never wrote to support — as a reply: the panel, the bell, a push, the bot chat they last wrote from. A wrong key is a 404; someone who doesn't exist or is inactive is refused |
| DE6 | Every request a person makes | A signed-in person uses the web app, a phone, the bot or an API key | One `user_activity` row per request: who (user, company), the channel (`web`, `phone`, `bot`, `api`), method, path (never its query), route template, status, how long it took, the request id, and the web app's page it came from (`X-Page`). The bell's and support's own polls are marked `background`. Nobody signed in, the probes, the static files, the desk's door and the page reports are never kept; `ACTIVITY_LOG=false` keeps nothing. Keeping it never breaks or slows the reply |
| DE7 | The pages a person opens | The web app shows a page (a click, a link, back or forward) | The page sends `POST /activity/view` with its name; it is kept as a `view`. The same page twice within three seconds is one view; a name that isn't a page's is dropped; over 300 views in ten minutes from one person are dropped |
| DE8 | Written in batches | Any activity | Each process buffers rows and writes them every five seconds, and once more when it stops; past 20,000 waiting rows (the database away) new ones are dropped and counted, never piled up |
| DE9 | Activity kept for a month | Activity older than 30 days | Pruned hourly as new rows are written |
