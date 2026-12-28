
    let _acctDetailLines = [];
    let _acctDetailMeta = {};
    async function openAccountDetail(accountCode) {
      const modal = document.getElementById('account-modal');
      const body = document.getElementById('account-modal-body');
      const title = document.getElementById('account-modal-title');
      title.textContent = localCode(accountCode) + ' — ' + t('loading');
      body.innerHTML = '<p class="empty-state">' + t('loading') + '</p>';
      modal.querySelector('.modal-card').classList.remove('modal-wide');
      modal.style.display = 'flex';
      try {
        const res = await fetch(API + '/reports/accounts/' + encodeURIComponent(accountCode) + '/detail');
        if (!res.ok) throw new Error(res.statusText);
        const data = await res.json();
        _acctDetailLines = data.lines || [];
        _acctDetailMeta = { code: data.account_code, name: data.account_name, debit_turnover: data.debit_turnover, credit_turnover: data.credit_turnover, debit_balance: data.debit_balance, credit_balance: data.credit_balance };
        title.textContent = localCode(data.account_code) + ' — ' + data.account_name;
        // the parent and the account each by its own tier on the chart, both codes in the page's digits: it
        // said «دفتر کل: ۱۱ — … · دفتر معین: 1110» whatever the chart said (Persian copy review, 2026-10-31)
        const levels = data.parent_code ? await accountLevels() : {};
        const kolLine = data.parent_code
          ? `<p style="margin:0 0 0.6rem;color:var(--text-muted);font-size:0.84rem;">${escapeHtml(accountLevelLabel(levels, data.parent_code) || t('ledgerKol'))}: <strong>${escapeHtml(localCode(data.parent_code))} — ${escapeHtml(data.parent_name || '')}</strong>${escapeHtml(partSep())}${escapeHtml(accountLevelLabel(levels, data.account_code) || t('ledgerMoin'))}: <strong>${escapeHtml(localCode(data.account_code))}</strong></p>`
          : '';
        body.innerHTML = `
          ${kolLine}
          <div class="detail-summary">
            <div><span>${t('fieldTotalDebit')}</span><strong>${formatAmount(data.debit_turnover)}</strong></div>
            <div><span>${t('fieldTotalCredit')}</span><strong>${formatAmount(data.credit_turnover)}</strong></div>
            <div><span>${t('fieldDebitBalance')}</span><strong>${formatAmount(data.debit_balance)}</strong></div>
            <div><span>${t('fieldCreditBalance')}</span><strong>${formatAmount(data.credit_balance)}</strong></div>
          </div>
          <div style="display:flex;gap:0.5rem;flex-wrap:wrap;margin-bottom:0.75rem;align-items:center;">
            <input type="text" id="acct-detail-search" placeholder="${t('placeholderSearchCodeName')}" style="flex:1;min-width:180px;padding:0.4rem 0.6rem;font-size:0.85rem;">
            <button type="button" class="btn btn-secondary btn-sm" data-action="export-acct-detail" data-format="csv">CSV</button>
            <button type="button" class="btn btn-secondary btn-sm" data-action="export-acct-detail" data-format="pdf">PDF</button>
          </div>
          <div id="acct-detail-table-wrap" style="max-height:400px;overflow:auto;"></div>
        `;
        _renderAcctDetailTable(_acctDetailLines);
        document.getElementById('acct-detail-search').oninput = (e) => {
          const q = e.target.value.trim().toLowerCase();
          if (!q) { _renderAcctDetailTable(_acctDetailLines); return; }
          _renderAcctDetailTable(_acctDetailLines.filter(l =>
            (l.transaction_date || '').toLowerCase().includes(q) ||
            (l.reference || '').toLowerCase().includes(q) ||
            (l.description || '').toLowerCase().includes(q) ||
            (l.line_description || '').toLowerCase().includes(q)
          ));
        };
      } catch (err) {
        body.innerHTML = '<p class="empty-state">' + escapeHtml(t('acctDetailLoadError')) + '</p>';
      }
    }

    function _renderAcctDetailTable(lines) {
      const wrap = document.getElementById('acct-detail-table-wrap');
      if (!lines.length) { wrap.innerHTML = '<p style="color:var(--text-muted);padding:0.5rem;">' + t('noDataYet') + '</p>'; return; }
      wrap.innerHTML = `<table class="detail-table"><thead><tr>
        <th scope="col">${t('labelDate')}</th><th scope="col">${t('labelReference')}</th><th scope="col">${t('labelDescription')}</th>
        <th scope="col" class="num">${t('tableDebit')}</th><th scope="col" class="num">${t('tableCredit')}</th><th scope="col">${t('tableLineDescription')}</th>
      </tr></thead><tbody>${lines.map(l => `<tr>
        <td>${escapeHtml(formatDisplayDate(l.transaction_date))}</td>
        <td>${escapeHtml(l.reference || '—')}</td>
        <td>${escapeHtml(l.description || '—')}</td>
        <td class="num">${formatAmount(l.debit)}</td>
        <td class="num">${formatAmount(l.credit)}</td>
        <td>${escapeHtml(l.line_description || '—')}</td>
      </tr>`).join('')}</tbody></table>`;
    }

    function _exportAcctDetail(format) {
      const search = (document.getElementById('acct-detail-search')?.value || '').trim().toLowerCase();
      let lines = _acctDetailLines;
      if (search) lines = lines.filter(l => (l.transaction_date||'').toLowerCase().includes(search)||(l.reference||'').toLowerCase().includes(search)||(l.description||'').toLowerCase().includes(search)||(l.line_description||'').toLowerCase().includes(search));
      const m = _acctDetailMeta;
      if (format === 'csv') {
        let csv = `Account,${m.code} - ${m.name}\nDebit Turnover,${m.debit_turnover}\nCredit Turnover,${m.credit_turnover}\n\nDate,Reference,Description,Debit,Credit,Line Description\n`;
        lines.forEach(l => { csv += `${l.transaction_date},"${(l.reference||'').replace(/"/g,'""')}","${(l.description||'').replace(/"/g,'""')}",${l.debit},${l.credit},"${(l.line_description||'').replace(/"/g,'""')}"\n`; });
        downloadTextFile(`account_${m.code}.csv`, csv, 'text/csv');
      } else {
        const w = window.open('', '_blank');
        if (!w) { showAlert(t('allowPopupsPdf'), true); return; }
        w.document.write(`<html lang="${document.documentElement.lang}" dir="${document.documentElement.dir || 'ltr'}"><head><title>${escapeHtml(tf('printAccountTitle', { code: localCode(m.code) }))}</title><style>body{font-family:sans-serif;padding:20px}table{width:100%;border-collapse:collapse;font-size:12px}th,td{border:1px solid #ccc;padding:6px 8px;text-align:start}.num{text-align:end}h2{margin:0 0 4px}p{margin:2px 0;font-size:13px}</style></head><body>
          <h2>${escapeHtml(localCode(m.code))} — ${escapeHtml(m.name)}</h2>
          <p>${escapeHtml(t('fieldTotalDebit'))}: ${formatAmount(m.debit_turnover)} | ${escapeHtml(t('fieldTotalCredit'))}: ${formatAmount(m.credit_turnover)}</p>
          <p>${escapeHtml(t('fieldDebitBalance'))}: ${formatAmount(m.debit_balance)} | ${escapeHtml(t('fieldCreditBalance'))}: ${formatAmount(m.credit_balance)}</p>
          <table><thead><tr><th scope="col">${escapeHtml(t('labelDate'))}</th><th scope="col">${escapeHtml(t('labelReference'))}</th><th scope="col">${escapeHtml(t('labelDescription'))}</th><th scope="col" class="num">${escapeHtml(t('tableDebit'))}</th><th scope="col" class="num">${escapeHtml(t('tableCredit'))}</th><th scope="col">${escapeHtml(t('tableLineDescription'))}</th></tr></thead><tbody>
          ${lines.map(l=>`<tr><td>${escapeHtml(formatDisplayDate(l.transaction_date))}</td><td>${escapeHtml(l.reference||'')}</td><td>${escapeHtml(l.description||'')}</td><td class="num">${formatAmount(l.debit)}</td><td class="num">${formatAmount(l.credit)}</td><td>${escapeHtml(l.line_description||'')}</td></tr>`).join('')}
          </tbody></table></body></html>`);
        w.document.close();
        setTimeout(() => w.print(), 300);
      }
    }

    document.getElementById('account-modal-close').onclick = () => {
      document.getElementById('account-modal').style.display = 'none';
    };
    document.getElementById('account-modal').onclick = (e) => {
      if (e.target.id === 'account-modal') e.target.style.display = 'none';
    };

    // The chart's own debtor and creditor accounts that could be parties (scenarios X1–X6):
    // a hand-kept journal keeps its people as accounts, so the import made no parties of them.
    let _paRows = [];
    async function loadPartyAccounts() {
      const box = document.getElementById('party-accounts');
      if (!box) return;
      try {
        const res = await fetch(API + '/entities/account-candidates');
        _paRows = res.ok ? ((await res.json()).accounts || []) : [];
      } catch (_) { _paRows = []; }
      box.hidden = !_paRows.length;
      if (!_paRows.length) { document.getElementById('party-accounts-tbody').innerHTML = ''; return; }
      document.getElementById('party-accounts-summary').textContent = tf('paSummary', { n: formatNum(_paRows.length) });
      const types = [['client', 'labelClient'], ['supplier', 'labelSupplier'], ['employee', 'optionEmployee'], ['shareholder', 'labelShareholder']];
      // a cash fund becomes a bank or a person holding cash (scenarios X7, X8)
      const fundTypes = [['bank', 'labelBank'], ['employee', 'optionEmployee']];
      const says = (a) => a.side === 'cash' ? (a.balance < 0 ? 'paOverdrawn' : 'paHeld')
        : a.balance === 0 ? 'paSettled' : (a.side === 'receivable') === (a.balance > 0) ? 'paOwesUs' : 'paWeOwe';
      document.getElementById('party-accounts-tbody').innerHTML = _paRows.map((a) => `<tr>
          <td><input type="checkbox" class="pa-pick" data-id="${escapeHtml(a.account_id)}" aria-label="${escapeHtml(a.name)}"></td>
          <td>${escapeHtml(localCode(a.code))}</td>
          <td dir="auto">${escapeHtml(a.name)}</td>
          <td dir="auto">${escapeHtml(a.group || '—')}</td>
          <td class="num"><span class="nowrap">${escapeHtml(formatAmount(Math.abs(a.balance)))}</span>
            <div class="fc-note${says(a) === 'paOverdrawn' ? ' pa-overdrawn' : ''}">${escapeHtml(t(says(a)))}</div></td>
          <td><select class="pa-type" data-id="${escapeHtml(a.account_id)}" aria-label="${escapeHtml(t('labelType'))}">${(a.side === 'cash' ? fundTypes : types).map(([v, k]) =>
            `<option value="${v}"${v === a.suggested_type ? ' selected' : ''}>${escapeHtml(t(k))}</option>`).join('')}</select></td>
        </tr>`).join('');
      document.getElementById('pa-all').checked = false;
      document.getElementById('pa-msg').textContent = '';
    }
    (function wirePartyAccounts() {
      const all = document.getElementById('pa-all');
      if (!all) return;
      all.addEventListener('change', () => {
        document.querySelectorAll('#party-accounts-tbody .pa-pick').forEach((cb) => { cb.checked = all.checked; });
      });
      document.getElementById('pa-make').addEventListener('click', async () => {
        const msg = document.getElementById('pa-msg');
        const picks = [...document.querySelectorAll('#party-accounts-tbody .pa-pick:checked')].map((cb) => ({
          account_id: cb.dataset.id,
          type: document.querySelector('#party-accounts-tbody .pa-type[data-id="' + CSS.escape(cb.dataset.id) + '"]').value,
        }));
        if (!picks.length) { msg.textContent = t('paPickOne'); return; }
        const btn = document.getElementById('pa-make');
        btn.disabled = true;
        try {
          const res = await fetch(API + '/entities/from-accounts', {
            method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ accounts: picks }),
          });
          const data = await res.json().catch(() => ({}));
          if (!res.ok) { msg.textContent = typeof data.detail === 'string' ? data.detail : t('paFailed'); return; }
          showAlert(tf('paMade', { n: formatNum((data.created || []).length) }));
          await loadEntities();
        } catch (_) {
          msg.textContent = t('paFailed');
        } finally {
          btn.disabled = false;
        }
      });
    })();

    async function loadEntities(highlightId) {
      if (!onPage('entities')) return;    // reloads when it opens (loadPageData)
      loadPartyAccounts();
      // Also bound directly as an event listener — ignore Event arguments.
      if (typeof highlightId !== 'string' && typeof highlightId !== 'number') highlightId = null;
      const tbody = document.getElementById('entities-tbody');
      try {
        const filterType = document.getElementById('entity-filter-type').value;
        const searchTerm = document.getElementById('entity-search').value.trim();
        const params = new URLSearchParams();
        if (filterType) params.set('type', filterType);
        if (searchTerm) params.set('search', searchTerm);
        const qs = params.toString();
        const res = await fetch(API + '/entities' + (qs ? '?' + qs : ''));
        const list = await res.json();
        tbody.innerHTML = '';
        if (!list.length) {
          tbody.innerHTML = '<tr><td colspan="5" class="empty-state">' + escapeHtml(t('entitiesEmpty')) + '</td></tr>';
          return;
        }
        list.forEach(e => {
          const tr = document.createElement('tr');
          tr.dataset.entityId = e.id;
          tr.innerHTML = `
            <td>${escapeHtml(enumLabel('entType_', e.type))}</td>
            <td>${escapeHtml(e.name)}</td>
            <td>${escapeHtml(e.code ? localCode(e.code) : e.account_code ? localCode(e.account_code) : '—')}</td>
            <td><div class="cell-actions">
              <button type="button" class="btn btn-secondary btn-sm edit-entity" data-entity-id="${e.id}" data-entity-type="${escapeHtml(e.type)}" data-entity-name="${escapeHtml(e.name)}" data-entity-code="${escapeHtml(e.code || '')}">${escapeHtml(t('btnEdit'))}</button>
              <button type="button" class="btn btn-danger btn-sm delete-entity" data-entity-id="${e.id}" data-entity-name="${escapeHtml(e.name)}">${escapeHtml(t('btnDelete'))}</button>
            </div></td>
            <td><button type="button" class="btn btn-secondary btn-sm view-entity-txns" data-entity-id="${e.id}" data-entity-name="${escapeHtml(e.name)}" data-entity-type="${escapeHtml(e.type || '')}">${escapeHtml(t('entTxViewBtn'))}</button></td>
          `;
          tbody.appendChild(tr);
        });
        if (highlightId) flashRow(tbody.querySelector('tr[data-entity-id="' + CSS.escape(String(highlightId)) + '"]'));
      } catch (err) {
        tbody.innerHTML = '<tr><td colspan="5" class="empty-state">' + escapeHtml(t('entitiesLoadError')) + '</td></tr>';
      }
    }
    // Entity filter and search
    document.getElementById('entity-filter-type').addEventListener('change', loadEntities);
    let _entitySearchTimer;
    document.getElementById('entity-search').addEventListener('input', () => {
      clearTimeout(_entitySearchTimer);
      _entitySearchTimer = setTimeout(loadEntities, 300);
    });

    document.getElementById('entities-tbody').addEventListener('click', (e) => {
      const btn = e.target.closest('.view-entity-txns');
      if (btn) {
        entityTxQuery = '';            // opened from the list: a clean search (an edit's return keeps it)
        openEntityTransactions(btn.dataset.entityId, btn.dataset.entityName || '', btn.dataset.entityType || '');
      }
      const editBtn = e.target.closest('.edit-entity');
      if (editBtn) editEntity(editBtn);
      const delBtn = e.target.closest('.delete-entity');
      if (delBtn) deleteEntity(delBtn);
    });

    // A VAT-registered UK company with no business address saved: every VAT invoice it
    // issues lacks the supplier address, whichever route issued it (#128).
    async function renderUkAddressWarning() {
      const box = document.getElementById('inv-uk-address-warning');
      if (!box) return;
      let missing = false;
      try {
        const res = await fetch(API + '/tax/uk/settings');
        missing = res.ok && !!(await res.json()).missing_business_address;
      } catch (_) { missing = false; }
      box.textContent = missing ? t('invUkNoAddressWarning') : '';
      box.hidden = !missing;
    }

    // ═══════ Invoices list ═══════
    let _invoicesCache = [];
    async function loadInvoices(highlightId) {
      if (!onPage('invoices')) return;    // reloads when it opens (loadPageData)
      if (typeof highlightId !== 'string' && typeof highlightId !== 'number') highlightId = null;
      loadTaxRates();
      renderUkAddressWarning();
      try {
        const res = await fetch(API + '/invoices');
        const list = await res.json();
        _invoicesCache = list || [];
        invoicesTbody.innerHTML = '';
        if (!list.length) {
          // across all eight columns: it stopped short of «تاریخ سررسید» and «عملیات» (Persian copy review, 2026-10-31)
          invoicesTbody.innerHTML = '<tr><td colspan="8" class="empty-state">' + escapeHtml(t('noInvoicesYet')) + '</td></tr>';
          return;
        }
        list.forEach(i => {
          const status = String(i.status || '').toLowerCase();
          const isPaid = status === 'paid';
          const settled = isPaid || status === 'canceled' || status === 'credited';
          // a credit note may go against a paid invoice too (a return after payment),
          // up to what is left to credit; never a draft, void or cancelled one
          const credited = Number(i.credited || 0);
          const canCredit = !['draft', 'canceled', 'voided'].includes(status) && credited < Number(i.amount || 0);
          const ownCredit = Number(i.credit_available || 0), partyCredit = Number(i.party_credit || 0);
          const ccy = (i.currency || 'IRR').toUpperCase();
          const paid = Number(i.amount_paid || 0);
          const balance = (i.balance_due != null) ? Number(i.balance_due) : Number(i.amount || 0);
          const taxTotal = Number(i.tax_total || 0);
          const subtotal = Number(i.subtotal || i.amount || 0);
          const taxLine = taxTotal > 0
            ? `<div style="font-size:0.72rem;color:var(--text-muted);">${t('invSubtotal')}: ${formatMoney(subtotal, ccy)} + ${t('invTax')}: ${formatMoney(taxTotal, ccy)}</div>`
            : '';
          const tr = document.createElement('tr');
          tr.dataset.invoiceId = i.id;
          tr.innerHTML = `
            <td class="nowrap"><bdi>${escapeHtml(i.number)}</bdi></td>
            <td>${escapeHtml(t(i.kind === 'purchase' ? 'optionPurchase' : 'optionSales'))}</td>
            <td>${escapeHtml(invoiceStatusLabel(i.status))}</td>
            <td>${formatMoney(i.amount, ccy)}${String(ccy).toUpperCase() !== String(baseCurrencyCode() || '').toUpperCase() ? ` <span class="ccy-badge ccy-${escapeHtml(ccy)}">${escapeHtml(ccy)}</span>` : ''}${taxLine}${credited > 0 ? `<div style="font-size:0.72rem;color:var(--text-muted);">${escapeHtml(tf('invCreditedLine', { amount: formatMoney(credited, ccy) }))}</div>` : ''}</td>
            <td>${formatMoney(paid, ccy)}${ownCredit > 0 ? '<div style="font-size:0.72rem;color:var(--text-muted);">' + escapeHtml(tf(i.kind === 'purchase' ? 'invCreditFromSupplier' : 'invCreditToCustomer', { amount: formatMoney(ownCredit, ccy) })) + '</div>' : ''}</td>
            <td><strong>${formatMoney(balance, ccy)}</strong></td>
            <td>${escapeHtml(formatDisplayDate(i.due_date))}</td>
            <td class="row-actions">
              <button type="button" class="btn btn-primary btn-sm inv-payment" data-id="${i.id}" ${settled || balance <= 0 ? 'disabled' : ''}>${escapeHtml(t('invAddPayment'))}</button>
              <button type="button" class="btn btn-secondary btn-sm inv-edit" data-id="${i.id}" data-status="${escapeHtml(i.status)}">${escapeHtml(t('btnEdit') || 'Edit')}</button>
              <a class="btn btn-secondary btn-sm" href="${escapeHtml(i.pdf_url || ('/invoices/' + i.id + '/pdf'))}" target="_blank" style="text-decoration:none;">PDF</a>
              <details class="row-menu">
                <summary class="btn btn-secondary btn-sm" aria-label="${escapeHtml(t('moreActions'))}" title="${escapeHtml(t('moreActions'))}">⋯</summary>
                <div class="row-menu-list">
                  <button type="button" class="btn btn-secondary btn-sm inv-credit-note" data-id="${i.id}" ${canCredit ? '' : 'disabled'}>${escapeHtml(t('invCreditNote'))}</button>
                  ${ownCredit > 0 ? `<button type="button" class="btn btn-secondary btn-sm inv-refund-credit" data-id="${i.id}">${escapeHtml(t('invRefundCredit'))}</button>` : ''}
                  ${partyCredit > 0 && balance > 0 && !settled ? `<button type="button" class="btn btn-secondary btn-sm inv-use-credit" data-id="${i.id}">${escapeHtml(tf('invUseCredit', { amount: formatMoney(partyCredit, ccy) }))}</button>` : ''}
                  <button type="button" class="btn btn-secondary btn-sm inv-timeline" data-id="${i.id}">${escapeHtml(t('invHistory'))}</button>
                  ${(i.kind === 'sales' && ['issued', 'partially_paid', 'paid'].includes(status)) ? `<button type="button" class="btn btn-secondary btn-sm inv-email" data-id="${i.id}" data-number="${escapeHtml(i.number)}" data-entity="${escapeHtml(i.entity_id || '')}">${escapeHtml(t('invEmail'))}</button>` : ''}
                  <button type="button" class="btn btn-danger btn-sm inv-void" data-id="${i.id}" data-number="${escapeHtml(i.number)}" ${(i.status === 'voided' || i.status === 'canceled') ? 'disabled' : ''}>${escapeHtml(t('invVoid'))}</button>
                  <button type="button" class="btn btn-danger btn-sm inv-del" data-id="${i.id}">${escapeHtml(t('btnDelete') || 'Delete')}</button>
                </div>
              </details>
            </td>
          `;
          invoicesTbody.appendChild(tr);
        });
        if (highlightId) flashRow(invoicesTbody.querySelector('tr[data-invoice-id="' + CSS.escape(String(highlightId)) + '"]'));
      } catch (err) {
        invoicesTbody.innerHTML = '<tr><td colspan="8" class="empty-state">' + escapeHtml(t('invLoadError')) + '</td></tr>';
      }
      // Quotes and recurring invoices live on the same page (further down this file).
      if (!highlightId && typeof loadQuotes === 'function') loadQuotes();
      if (!highlightId && typeof loadRecurringInvoices === 'function') loadRecurringInvoices();
    }

    invoicesTbody.addEventListener('click', async (e) => {
      const mailBtn = e.target.closest('.inv-email');
      if (mailBtn) {
        let to = '';
        if (mailBtn.dataset.entity) {
          try {
            const r = await fetch(API + '/entities/' + encodeURIComponent(mailBtn.dataset.entity));
            if (r.ok) to = (await r.json()).email || '';
          } catch (_) {}
        }
        const addr = await uiPrompt({
          title: tf('invEmailTitle', { n: mailBtn.dataset.number }),
          message: t('invEmailPrompt'), value: to, placeholder: 'billing@example.com', confirmLabel: t('invEmailSend'),
        });
        if (addr === null || addr === undefined) return;
        mailBtn.disabled = true;
        try {
          const res = await fetch(API + '/invoices/' + encodeURIComponent(mailBtn.dataset.id) + '/send', {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ to: String(addr).trim() || null }),
          });
          const data = await readJsonSafe(res);
          if (!res.ok) { showAlert((data && typeof data.detail === 'string') ? data.detail : t('invEmailFailed'), true); return; }
          showAlert(tf('invEmailSent', { to: data.to_address }));
        } catch (_) { showAlert(t('invEmailFailed'), true); }
        finally { mailBtn.disabled = false; }
        return;
      }
      const tlBtn = e.target.closest('.inv-timeline');
      if (tlBtn) {
        try {
          const res = await fetch(API + '/invoices/' + encodeURIComponent(tlBtn.dataset.id) + '/timeline');
          const data = await res.json().catch(() => ([]));
          if (!res.ok) { showAlert(t('msgTimelineFailed'), true); return; }
          const lines = (data || []).map(x => invTimelineLine(x)).join('\n');
          await uiConfirm({ title: t('invoiceTimelineTitle'), message: lines || t('noTimelineEvents'), confirmLabel: t('btnClose'), hideCancel: true });
        } catch (err) { showAlert(t('msgConnectionError') + err.message, true); }
      }
      const editBtn = e.target.closest('.inv-edit');
      if (editBtn) {
        openInvoiceEditModal(editBtn.dataset.id);
      }
      const payBtn = e.target.closest('.inv-payment');
      if (payBtn && !payBtn.disabled) {
        const id = payBtn.dataset.id;
        const inv = _invoicesCache.find((x) => String(x.id) === String(id)) || {};
        let balance = (inv.balance_due != null) ? inv.balance_due : inv.amount;
        // the customer's (or supplier's) credit settles first, if they want — no money moves
        if (Number(inv.party_credit || 0) > 0 && balance > 0) {
          const use = await uiConfirm({
            title: t('invAddPayment'),
            message: tf(inv.kind === 'purchase' ? 'invUseSupplierCreditAsk' : 'invUseCustomerCreditAsk',
                        { amount: formatMoney(Math.min(inv.party_credit, balance), inv.currency) }),
            confirmLabel: t('invUseCreditBtn'), cancelLabel: t('invPayWithMoney'),
          });
          if (use) {
            const used = await invApplyCredit(id);
            if (!used) return;
            balance = Math.max(0, balance - Number(used.amount || 0));
            if (balance <= 0) return;
          }
        }
        const raw = await uiPrompt({
          title: t('invAddPayment'),
          message: tf('invPaymentAmountPrompt', { balance: formatAmount(balance || 0), currency: (inv.currency || '') }),
          type: 'number',
          value: String(balance || ''),
        });
        if (raw == null) return;
        const amount = parseMoney(raw);              // pence kept (parseInt cut them)
        if (!amount || amount <= 0) { showAlert(t('invAmountInvalid'), true); return; }
        try {
          const res = await fetch(API + '/invoices/' + encodeURIComponent(id) + '/payments', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ amount }),
          });
          const data = await res.json().catch(() => ({}));
          if (!res.ok) { showAlert(data.detail || t('invPaymentError'), true); return; }
          // a foreign invoice paid at another rate than it was booked at (roadmap §4.6)
          const fx = Number(data.realised_fx || 0);
          showAlert(fx ? t('invPaymentRecorded') + ' ' + tf(fx > 0 ? 'invRealisedGain' : 'invRealisedLoss',
            { amount: formatAmount(Math.abs(fx)), currency: data.base_currency || '' }) : t('invPaymentRecorded'));
          loadInvoices(id);
          loadLedger();
          loadOwnerDashboard();
        } catch (err) { showAlert(t('msgConnectionError') + err.message, true); }
        return;
      }
      const cnBtn = e.target.closest('.inv-credit-note');
      if (cnBtn && !cnBtn.disabled) {
        const id = cnBtn.dataset.id;
        const inv = _invoicesCache.find((x) => String(x.id) === String(id)) || {};
        // goods coming back with it, when the invoice moved stock (phase G3)
        const back = await cnPickReturns({ ...inv, id });
        if (back == null) return;
        const raw = await uiPrompt({
          title: t('invCreditNote'),
          message: t(back.returns.length ? 'invCreditNoteAmountForGoods' : 'invCreditNoteAmountPrompt'),
          type: 'number',
          value: back.amount ? String(back.amount) : '',
        });
        if (raw == null) return;
        const amount = parseMoney(raw);
        if (!amount || amount <= 0) { showAlert(t('invAmountInvalid'), true); return; }
        const reason = await uiPrompt({ title: t('invCreditNote'), message: t('invCreditNoteReasonPrompt'), type: 'text', value: '' });
        if (reason == null) return;
        // on a paid invoice the credit goes beyond what is still owed: that part
        // is the customer's credit (or what the supplier owes us)
        const owed = Number(inv.balance_due != null ? inv.balance_due : inv.amount) || 0;
        const excess = Math.max(0, amount - owed);
        let refund = false;
        if (excess > 0) {
          refund = await uiConfirm({
            title: t('invCreditNote'),
            message: tf(inv.kind === 'purchase' ? 'invSupplierCreditAsk' : 'invCustomerCreditAsk',
                        { amount: formatMoney(excess, inv.currency) }),
            confirmLabel: t('invRefundNow'), cancelLabel: t('invKeepAsCredit'),
          });
        }
        try {
          const res = await fetch(API + '/invoices/' + encodeURIComponent(id) + '/credit-notes', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ amount, reason: reason || null, refund, returns: back.returns }),
          });
          const data = await res.json().catch(() => ({}));
          if (!res.ok) { showAlert(data.detail || t('invCreditNoteError'), true); return; }
          showAlert(excess > 0
            ? tf(refund ? 'invCreditNoteRefunded' : 'invCreditNoteKept', { amount: formatMoney(excess, inv.currency) })
            : t('invCreditNoteRecorded'));
          loadInvoices(id);
          loadLedger();
          loadOwnerDashboard();
        } catch (err) { showAlert(t('msgConnectionError') + err.message, true); }
        return;
      }
      const refundBtn = e.target.closest('.inv-refund-credit');
      if (refundBtn) {
        const id = refundBtn.dataset.id;
        const inv = _invoicesCache.find((x) => String(x.id) === String(id)) || {};
        const left = Number(inv.credit_available || 0);
        const raw = await uiPrompt({
          title: t('invRefundCredit'),
          message: tf(inv.kind === 'purchase' ? 'invRefundSupplierPrompt' : 'invRefundCustomerPrompt', { amount: formatMoney(left, inv.currency) }),
          type: 'number', value: String(left), confirmLabel: t('invRefundCredit'),
        });
        if (raw == null) return;
        const amount = parseMoney(raw);
        if (!amount || amount <= 0) { showAlert(t('invAmountInvalid'), true); return; }
        try {
          const res = await fetch(API + '/invoices/' + encodeURIComponent(id) + '/refund-credit', {
            method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ amount }),
          });
          const data = await res.json().catch(() => ({}));
          if (!res.ok) { showAlert(data.detail || t('invRefundFailed'), true); return; }
          showAlert(tf('invRefundDone', { amount: formatMoney(amount, inv.currency) }));
          loadInvoices(id);
          loadLedger();
        } catch (err) { showAlert(t('msgConnectionError') + err.message, true); }
        return;
      }
      const useBtn = e.target.closest('.inv-use-credit');
      if (useBtn) {
        if (await invApplyCredit(useBtn.dataset.id)) return;
        return;
      }
      const voidBtn = e.target.closest('.inv-void');
      if (voidBtn && !voidBtn.disabled) {
        const id = voidBtn.dataset.id;
        if (!(await uiConfirm({ message: tf('confirmVoidInvoice', { number: voidBtn.dataset.number || '' }), confirmLabel: t('invVoid'), danger: true }))) return;
        try {
          const res = await fetch(API + '/invoices/' + encodeURIComponent(id) + '/void', { method: 'POST' });
          const data = await res.json().catch(() => ({}));
          if (!res.ok) { showAlert(data.detail || t('invVoidError'), true); return; }
          showAlert(t('invVoidRecorded'));
          loadInvoices(id);
          loadLedger();
          loadOwnerDashboard();
        } catch (err) { showAlert(t('msgConnectionError') + err.message, true); }
        return;
      }
      const delBtn = e.target.closest('.inv-del');
      if (delBtn) {
        if (!(await uiConfirm({ message: t('confirmDeleteInvoice'), confirmLabel: t('btnDelete'), danger: true }))) return;
        try {
          const res = await fetch(API + '/invoices/' + encodeURIComponent(delBtn.dataset.id), { method: 'DELETE' });
          if (!res.ok) {
            const data = await res.json().catch(() => ({}));
            showAlert(data.detail || t('msgInvoiceDeleteError'), true);
            return;
          }
          showAlert(t('msgInvoiceDeleted'));
          loadInvoices();
          loadOwnerDashboard();
        } catch (err) { showAlert(t('msgConnectionError') + err.message, true); }
      }
    });

    // Invoice edit: load the record into the modal form and PATCH on save.
    let _editingInvoiceId = null;
    function openInvoiceEditModal(id) {
      const inv = _invoicesCache.find((x) => String(x.id) === String(id));
      if (!inv) { showAlert(t('msgInvoiceEditError'), true); return; }
      _editingInvoiceId = inv.id;
      document.getElementById('invoice-edit-number').value = inv.number || '';
      // a status the money sets (partly paid, credited) shows as it is but isn't a
      // choice: the select had no such option, read "", and saving sent status ""
      const stSel = document.getElementById('invoice-edit-status');
      const st = String(inv.status || 'issued').toLowerCase();
      stSel.querySelectorAll('option[data-derived]').forEach(o => o.remove());
      if (![...stSel.options].some(o => o.value === st)) {
        const o = document.createElement('option');
        o.value = st; o.textContent = invoiceStatusLabel(st); o.dataset.derived = '1'; o.disabled = true;
        stSel.appendChild(o);
      }
      stSel.value = st;
      stSel.dataset.original = st;
      document.getElementById('invoice-edit-amount').value = inv.amount != null ? String(inv.amount) : '0';
      const ccySel = document.getElementById('invoice-edit-currency');
      const ccy = String(inv.currency || 'IRR').toUpperCase();
      if ([...ccySel.options].some((o) => o.value === ccy)) ccySel.value = ccy;
      document.getElementById('invoice-edit-issue').value = inv.issue_date || '';
      document.getElementById('invoice-edit-due').value = inv.due_date || '';
      document.getElementById('invoice-edit-scheduled').value = inv.scheduled_payment_date || '';
      document.getElementById('invoice-edit-desc').value = inv.description || '';
      document.getElementById('invoice-edit-modal').style.display = 'flex';
    }

    async function saveInvoiceEdit() {
      if (!_editingInvoiceId) return;
      const number = document.getElementById('invoice-edit-number').value.trim();
      const issue_date = document.getElementById('invoice-edit-issue').value;
      const due_date = document.getElementById('invoice-edit-due').value;
      if (!number || !issue_date || !due_date) {
        showAlert(t('msgInvoiceHeaderRequired'), true);
        return;
      }
      const payload = {
        number,
        // only when the user chose another (JSON drops undefined)
        status: (() => { const sel = document.getElementById('invoice-edit-status');
                         return sel.value && sel.value !== sel.dataset.original ? sel.value : undefined; })(),
        amount: parseMoney(document.getElementById('invoice-edit-amount').value),
        currency: document.getElementById('invoice-edit-currency').value,
        issue_date,
        due_date,
        scheduled_payment_date: document.getElementById('invoice-edit-scheduled').value || null,
        description: document.getElementById('invoice-edit-desc').value.trim() || null,
      };
      const saveBtn = document.getElementById('invoice-edit-save');
      saveBtn.disabled = true;
      try {
        const res = await fetch(API + '/invoices/' + encodeURIComponent(_editingInvoiceId), {
          method: 'PATCH',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload),
        });
        const data = await res.json().catch(() => ({}));
        if (!res.ok) { showAlert(data.detail || t('msgInvoiceEditError'), true); return; }
        document.getElementById('invoice-edit-modal').style.display = 'none';
        showAlert(t('msgInvoiceUpdated'));
        loadInvoices();
        loadOwnerDashboard();
      } catch (err) {
        showAlert(t('msgConnectionError') + err.message, true);
      } finally {
        saveBtn.disabled = false;
      }
    }
    document.getElementById('invoice-edit-save').addEventListener('click', saveInvoiceEdit);
    document.getElementById('invoice-edit-cancel').addEventListener('click', () => {
      document.getElementById('invoice-edit-modal').style.display = 'none';
    });
    document.getElementById('invoice-edit-close').addEventListener('click', () => {
      document.getElementById('invoice-edit-modal').style.display = 'none';
    });
    document.getElementById('invoice-edit-modal').addEventListener('click', (e) => {
      if (e.target.id === 'invoice-edit-modal') e.target.style.display = 'none';
    });

    async function loadRecurringRules(highlightId) {
      if (!onPage('recurring')) return;
      if (typeof highlightId !== 'string' && typeof highlightId !== 'number') highlightId = null;
      try {
        const res = await fetch(API + '/recurring');
        const list = await res.json();
        recurringTbody.innerHTML = '';
        if (!list.length) {
          recurringTbody.innerHTML = '<tr><td colspan="10" class="empty-state">' + escapeHtml(t('recurringEmpty')) + '</td></tr>';
          return;
        }
        list.forEach(r => {
          const tr = document.createElement('tr');
          tr.dataset.ruleId = r.id;
          const paused = r.status === 'paused';
          tr.innerHTML = `
            <td>${escapeHtml(r.name)}</td>
            <td>${escapeHtml(({ payment: t('recDirPayment'), receipt: t('recDirReceipt') })[r.direction] || r.direction)}</td>
            <td>${escapeHtml(enumLabel('freq_', r.frequency))}</td>
            <td>${r.amount == null ? '—' : formatAmount(r.amount)}</td>
            <td>${escapeHtml(r.bank_account_code ? localCode(r.bank_account_code) : (r.bank_name || '—'))}</td>
            <td>${escapeHtml(r.counter_account_code ? localCode(r.counter_account_code) : '—')}</td>
            <td>${escapeHtml(formatDisplayDate(r.next_run_date))}</td>
            <td>${r.auto_post ? '✓' : '—'}</td>
            <td>${escapeHtml(enumLabel('riStatus_', r.status))}</td>
            <td>
              <button type="button" class="btn btn-secondary btn-sm recurring-pause" data-id="${r.id}" data-paused="${paused ? '1' : ''}">${paused ? '▶' : '⏸'}</button>
              <button type="button" class="btn btn-danger btn-sm recurring-del" data-id="${r.id}">${escapeHtml(t('btnDelete'))}</button>
            </td>
          `;
          recurringTbody.appendChild(tr);
        });
        recurringTbody.querySelectorAll('.recurring-pause').forEach(b => b.addEventListener('click', async () => {
          await fetch(API + '/recurring/' + b.dataset.id, {
            method: 'PATCH', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ status: b.dataset.paused ? 'active' : 'paused' }),
          }).catch(() => {});
          loadRecurringRules();
        }));
        if (highlightId) flashRow(recurringTbody.querySelector('tr[data-rule-id="' + CSS.escape(String(highlightId)) + '"]'));
      } catch (err) {
        recurringTbody.innerHTML = '<tr><td colspan="10" class="empty-state">' + escapeHtml(t('recurringLoadError')) + '</td></tr>';
      }
    }

    recurringTbody.addEventListener('click', async (e) => {
      const delBtn = e.target.closest('.recurring-del');
      if (!delBtn) return;
      if (!(await uiConfirm({ message: t('confirmDeleteRecurring'), confirmLabel: t('btnDelete'), danger: true }))) return;
      try {
        const res = await fetch(API + '/recurring/' + encodeURIComponent(delBtn.dataset.id), { method: 'DELETE' });
        if (!res.ok) {
          const data = await res.json().catch(() => ({}));
          showAlert(data.detail || t('msgRecurringDeleteError'), true);
          return;
        }
        showAlert(t('msgRecurringDeleted'));
        loadRecurringRules();
      } catch (err) { showAlert(t('msgConnectionError') + err.message, true); }
    });

    // Entity edit: load the record into the modal form (no chained prompts).
    // Billing/official-invoice identity fields editable alongside type/name/code.
    const _ENT_BILLING = ['legal_name','tax_id','economic_code','national_id','province','city',
                          'postal_code','email','phone','payment_terms','address',
                          'bank_name','account_holder','account_number','iban','sort_code'];
    let _editingEntityId = null;
    async function editEntity(btn) {
      _editingEntityId = btn.dataset.entityId;
      document.getElementById('entity-edit-type').value = (btn.dataset.entityType || 'client').trim();
      document.getElementById('entity-edit-name').value = (btn.dataset.entityName || '').trim();
      document.getElementById('entity-edit-code').value = (btn.dataset.entityCode || '').trim();
      _ENT_BILLING.forEach(f => { const el = document.getElementById('entity-edit-' + f); if (el) el.value = ''; });
      document.getElementById('entity-edit-modal').style.display = 'flex';
      document.getElementById('entity-edit-name').focus();
      // Fill billing fields from the full record (dataset only carries the basics).
      try {
        const res = await fetch(API + '/entities/' + encodeURIComponent(_editingEntityId));
        if (res.ok) {
          const d = await res.json();
          _ENT_BILLING.forEach(f => {
            const el = document.getElementById('entity-edit-' + f);
            if (el) el.value = d[f] || '';
          });
        }
      } catch (err) { /* billing prefill is best-effort */ }
    }

    async function saveEntityEdit() {
      if (!_editingEntityId) return;
      const name = document.getElementById('entity-edit-name').value.trim();
      const type = document.getElementById('entity-edit-type').value;
      const code = document.getElementById('entity-edit-code').value.trim();
      if (!name) { showAlert(t('msgEntityNameRequired'), true); return; }
      const payload = { name, type, code };
      _ENT_BILLING.forEach(f => {
        const el = document.getElementById('entity-edit-' + f);
        if (el) payload[f] = el.value.trim();
      });
      const saveBtn = document.getElementById('entity-edit-save');
      saveBtn.disabled = true;
      try {
        const res = await fetch(API + '/entities/' + encodeURIComponent(_editingEntityId), {
          method: 'PATCH',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload),
        });
        const data = await res.json().catch(() => ({}));
        if (!res.ok) {
          showAlert(data.detail || t('msgEntityUpdateError'), true);
          return;
        }
        document.getElementById('entity-edit-modal').style.display = 'none';
        showAlert(t('msgEntityUpdated'));
        loadEntities(_editingEntityId);
        loadEntityOptions();
      } catch (err) {
        showAlert(t('msgConnectionError') + err.message, true);
      } finally {
        saveBtn.disabled = false;
      }
    }
    document.getElementById('entity-edit-save').addEventListener('click', saveEntityEdit);
    document.getElementById('entity-edit-cancel').addEventListener('click', () => {
      document.getElementById('entity-edit-modal').style.display = 'none';
    });
    document.getElementById('entity-edit-close').addEventListener('click', () => {
      document.getElementById('entity-edit-modal').style.display = 'none';
    });
    document.getElementById('entity-edit-modal').addEventListener('click', (e) => {
      if (e.target.id === 'entity-edit-modal') e.target.style.display = 'none';
    });

    async function deleteEntity(btn) {
      const id = btn.dataset.entityId;
      const name = btn.dataset.entityName || 'this entity';
      if (!(await uiConfirm({ message: tf('confirmDeleteEntity', { name }), confirmLabel: t('btnDelete'), danger: true }))) return;
      try {
        const res = await fetch(API + '/entities/' + encodeURIComponent(id), { method: 'DELETE' });
        if (!res.ok) {
          const data = await res.json().catch(() => ({}));
          showAlert(data.detail || t('msgEntityDeleteError'), true);
          return;
        }
        showAlert(t('msgEntityDeleted'));
        loadEntities();
        loadEntityOptions();
      } catch (err) {
        showAlert(t('msgConnectionError') + err.message, true);
      }
    }
    document.getElementById('entity-add').addEventListener('click', async () => {
      const type = document.getElementById('entity-type').value;
      const name = document.getElementById('entity-name').value.trim();
      const code = document.getElementById('entity-code').value.trim() || null;
      if (!name) { showAlert(t('msgEntityNameRequired'), true); return; }
      const billing = {};
      ['legal_name','tax_id','economic_code','national_id','province','city','postal_code','email','phone','payment_terms','address','bank_name','account_holder','account_number','iban','sort_code'].forEach(f => {
        const el = document.getElementById('entity-' + f);
        if (el && el.value.trim()) billing[f] = el.value.trim();
      });
      try {
        const res = await fetch(API + '/entities', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ type, name, code, ...billing })
        });
        const data = await res.json().catch(() => ({}));
        if (!res.ok) { showAlert(data.detail || t('msgEntityAddError'), true); return; }
        showAlert(t('msgEntityAdded'));
        document.getElementById('entity-name').value = '';
        document.getElementById('entity-code').value = '';
        ['legal_name','tax_id','economic_code','national_id','province','city','postal_code','email','phone','payment_terms','address','bank_name','account_holder','account_number','iban','sort_code'].forEach(f => {
          const el = document.getElementById('entity-' + f); if (el) el.value = '';
        });
        loadEntities(data.id);
        loadEntityOptions();
      } catch (err) {
        showAlert(t('msgConnectionError') + err.message, true);
      }
    });
    // ═══════ Multi-line invoice builder ═══════
    let _invMode = 'itemized';
    const _invRateCache = {};          // "CODE|YYYY-MM-DD" -> rate
    const _invProductPrice = {};       // product_name(lower) -> last unit price

    function invCurrency() { return document.getElementById('inv-currency')?.value || preferredFormCurrency(); }
    // a bank's code is its ledger account (a typed «301» was replaced by a new 1111)
    (function wireBankCodeHint() {
      const sel = document.getElementById('entity-type'), hint = document.getElementById('entity-code-hint');
      if (!sel || !hint) return;
      const sync = () => { hint.hidden = sel.value !== 'bank'; };
      sel.addEventListener('change', sync);
      sync();
    })();

    // as the list shows money: 0–9 and the currency's symbol ("£3,600"), not the
    // browser's digits and code ("IRR ۰", "3,600 GBP")
    // settle an invoice from the party's credit; the payment it made, or null
    async function invApplyCredit(id) {
      const inv = _invoicesCache.find((x) => String(x.id) === String(id)) || {};
      try {
        const res = await fetch(API + '/invoices/' + encodeURIComponent(id) + '/apply-credit', {
          method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}',
        });
        const data = await res.json().catch(() => ({}));
        if (!res.ok) { showAlert(data.detail || t('invPaymentError'), true); return null; }
        showAlert(tf('invCreditUsed', { amount: formatMoney(Number(data.amount || 0), inv.currency) }));
        loadInvoices(id);
        loadLedger();
        loadOwnerDashboard();
        return data;
      } catch (err) { showAlert(t('msgConnectionError') + err.message, true); return null; }
    }

    // Goods coming back on a credit note (docs/PLAN_INVENTORY_GL.md, scenarios T15–T18): the
    // invoice's stock lines with what is left to come back. Resolves { returns, amount } —
    // no returns for a credit without goods, and the goods' value at the invoice's prices
    // to suggest as the amount — or null when the dialog is closed.
    async function cnPickReturns(inv) {
      let data = null;
      try {
        const res = await fetch(API + '/invoices/' + encodeURIComponent(inv.id) + '/stock-returns');
        data = res.ok ? await res.json() : null;
      } catch (_) { data = null; }
      const lines = ((data && data.enabled && data.lines) || []).filter((l) => Number(l.left) > 0);
      if (!lines.length) return { returns: [], amount: null };
      return new Promise((resolve) => {
        const modal = document.getElementById('cn-returns-modal');
        const body = document.getElementById('cn-returns-body');
        const total = document.getElementById('cn-returns-total');
        document.getElementById('cn-returns-hint').textContent = tf(inv.kind === 'purchase' ? 'cnReturnsHintBill' : 'cnReturnsHintSale',
          { number: inv.number || '' });
        body.innerHTML = lines.map((l, i) => `<tr>
            <td dir="auto">${escapeHtml(l.name)}</td>
            <td>${escapeHtml(formatNum(Number(l.moved)))} ${escapeHtml(l.unit || '')}</td>
            <td>${escapeHtml(formatNum(Number(l.back)))}</td>
            <td><input type="number" class="cn-ret-qty" data-i="${i}" min="0" max="${escapeHtml(String(l.left))}" step="any"
              placeholder="${escapeHtml(tf('cnReturnsUpTo', { n: formatNum(Number(l.left)) }))}"
              aria-label="${escapeHtml(tf('cnReturnsQtyFor', { name: l.name }))}" style="width:9rem;"></td>
          </tr>`).join('');
        const picked = () => lines.map((l, i) => ({
          l, q: parseMoney(latinDigits(body.querySelector(`.cn-ret-qty[data-i="${i}"]`).value || '')) }))
          .filter((x) => x.q > 0);
        const worth = () => roundMoney(picked().reduce((sum, x) => sum + x.q * Number(x.l.unit_gross || 0), 0), inv.currency);
        const show = () => {
          const v = worth();
          total.textContent = v > 0 ? tf('cnReturnsWorth', { amount: formatMoney(v, inv.currency) }) : '';
        };
        const done = (val) => {
          modal.__dialogCancel = null;
          modal.style.display = 'none';
          body.oninput = null;
          resolve(val);
        };
        body.oninput = show;
        show();
        document.getElementById('cn-returns-ok').onclick = () => {
          const p = picked();
          const over = p.find((x) => x.q > Number(x.l.left));
          if (over) { showAlert(tf('cnReturnsTooMany', { n: formatNum(Number(over.l.left)), name: over.l.name }), true); return; }
          done({ returns: p.map((x) => ({ item_id: x.l.item_id, quantity: x.q })), amount: p.length ? worth() : null });
        };
        document.getElementById('cn-returns-none').onclick = () => done({ returns: [], amount: null });
        document.getElementById('cn-returns-close').onclick = () => done(null);
        modal.onclick = (e) => { if (e.target === modal) done(null); };
        modal.__dialogCancel = () => done(null);
        modal.style.display = 'flex';
        const first = body.querySelector('.cn-ret-qty');
        if (first) first.focus();
      });
    }

    // one history line: when (in the company's calendar) and what, in the reader's
    // language — it was "2026-10-02T09:12:03 - credit_note: Credit note 600 GBP."
    function invTimelineLine(x) {
      const p = x.params || {};
      // the user's own day and time (the server's are UTC)
      const d = new Date(x.at);
      const when = isNaN(d.getTime()) ? '' : formatDisplayDate(localIsoDate(d)) + ' '
        + String(d.getHours()).padStart(2, '0') + ':' + String(d.getMinutes()).padStart(2, '0');
      const money = p.amount != null ? formatMoney(Number(p.amount), p.currency) : '';
      const reason = p.reason ? ' — ' + p.reason : '';
      let what;
      switch (x.event) {
        case 'created': what = t('tlCreated'); break;
        case 'quote': what = tf('tlQuote', { number: p.number || '', date: formatDisplayDate(p.date) }); break;
        case 'issued': what = t(p.kind === 'purchase' ? 'tlIssuedBill' : 'tlIssued'); break;
        case 'payment': what = tf(p.method === 'credit' ? 'tlPaymentCredit' : (p.direction === 'out' ? 'tlPaymentOut' : 'tlPaymentIn'), { amount: money }); break;
        case 'email': what = tf(p.kind === 'reminder' ? 'tlEmailReminder' : 'tlEmailInvoice', { to: p.to || '' }); break;
        case 'email_failed': what = tf('tlEmailFailed', { to: p.to || '' }); break;
        case 'credit_note': what = tf('tlCreditNote', { amount: money }) + reason; break;
        case 'credit': what = tf(p.kind === 'purchase' ? 'tlCreditSupplier' : 'tlCreditCustomer', { amount: money }); break;
        case 'refund': what = tf('tlRefund', { amount: money }); break;
        case 'credit_used': what = tf('tlCreditUsed', { amount: money, number: p.number || '' }); break;
        case 'credit_withdrawn': what = tf('tlCreditWithdrawn', { amount: money }); break;
        default: what = x.event;
      }
      return when + ' — ' + what;
    }

    function invFmt(n) { return formatMoney(Number(n) || 0, invCurrency()); }

    function invTaxCodeOptions(selected) {
      const codes = (typeof _taxRateCodes !== 'undefined' && _taxRateCodes) || [];
      return `<option value="">${t('taxCodeNone')}</option>` +
        codes.map(c => `<option value="${escapeHtml(c)}"${c === selected ? ' selected' : ''}>${escapeHtml(c)}</option>`).join('');
    }
    function invTreatmentOptions(sel) {
      const opts = [['standard', t('taxTreatStandard')], ['zero_rated', t('taxTreatZero')],
                    ['exempt', t('taxTreatExempt')], ['reverse_charge', t('taxTreatReverse')]];
      return opts.map(([v, l]) => `<option value="${v}"${v === sel ? ' selected' : ''}>${escapeHtml(l)}</option>`).join('');
    }

    function invAddLine(prefill) {
      const p = prefill || {};
      const body = document.getElementById('inv-items-body');
      if (!body) return;
      const tr = document.createElement('tr');
      tr.className = 'inv-line';
      tr.innerHTML =
        `<td><input type="text" class="il-desc" list="inv-products-datalist" value="${escapeHtml(p.description || '')}" placeholder="${escapeHtml(t('ibDescription'))}">` +
        `<span class="il-stock alert-chip low" hidden title="${escapeHtml(t('ilStockHint'))}">${escapeHtml(t('ilStock'))}</span></td>` +
        `<td class="ir-col"><input type="text" class="il-sstid" maxlength="13" inputmode="numeric" dir="ltr" value="${escapeHtml(p.sstid || '')}" placeholder="${escapeHtml(t('ibGoodsIdPh'))}"></td>` +
        `<td><input type="number" class="il-qty" min="0" step="0.01" value="${p.quantity != null ? p.quantity : 1}" style="text-align:end;"></td>` +
        `<td><input type="number" class="il-price" min="0" step="any" value="${p.unit_price != null ? p.unit_price : 0}" style="text-align:end;"></td>` +
        `<td><select class="il-code">${invTaxCodeOptions(p.tax_code || '')}</select></td>` +
        `<td><input type="number" class="il-rate" min="0" max="100" step="0.5" value="${p.tax_rate != null ? p.tax_rate : 0}" style="text-align:end;"></td>` +
        `<td><select class="il-treat">${invTreatmentOptions(p.tax_treatment || 'standard')}</select></td>` +
        `<td class="il-total" style="text-align:end; white-space:nowrap;">—</td>` +
        `<td><button type="button" class="il-del" aria-label="${escapeHtml(t('ibRemoveLine'))}" style="border:none;background:transparent;cursor:pointer;color:var(--danger);font-size:1.1rem;">×</button></td>`;
      // a new line is standard-rated at the country's standard code, not "Manual rate" 0% (#122)
      if (p.tax_code == null && p.tax_rate == null) tr.dataset.stdCode = '1';
      body.appendChild(tr);
      invRecompute();
      invApplyStandardCode(tr);
    }

    async function invApplyStandardCode(tr) {
      const sel = tr && tr.querySelector('.il-code');
      const std = ownJurisdiction() + '_VAT_STANDARD';
      const treat = tr && tr.querySelector('.il-treat');
      // only while the line is still standard-rated: an Exempt/Zero-rated line keeps no code
      if (!sel || tr.dataset.stdCode !== '1' || sel.value || !ownJurisdiction()
          || (treat && treat.value !== 'standard')
          || ![...sel.options].some(o => o.value === std)) return;
      sel.value = std;
      tr.dataset.autoCode = '1';                   // set for the user, not by them
      const rate = await invEffectiveRate(std, document.getElementById('inv-issue').value);
      if (rate != null && sel.value === std) tr.querySelector('.il-rate').value = rate;
      invRecompute();
    }

    // Re-localize the option labels + placeholder of already-rendered rows when
    // the UI language changes (the generic [data-i18n] loop can't reach them).
    function invRelocalizeRows() {
      document.querySelectorAll('#inv-items-body .inv-line').forEach(tr => {
        const desc = tr.querySelector('.il-desc');
        if (desc) desc.placeholder = t('ibDescription');
        const sid = tr.querySelector('.il-sstid');
        if (sid) sid.placeholder = t('ibGoodsIdPh');
        const stock = tr.querySelector('.il-stock');
        if (stock) { stock.textContent = t('ilStock'); stock.title = t('ilStockHint'); }
        const code = tr.querySelector('.il-code');
        if (code) { const v = code.value; code.innerHTML = invTaxCodeOptions(v); code.value = v; }
        const treat = tr.querySelector('.il-treat');
        if (treat) { const v = treat.value; treat.innerHTML = invTreatmentOptions(v); treat.value = v; }
        const del = tr.querySelector('.il-del');
        if (del) del.setAttribute('aria-label', t('ibRemoveLine'));
      });
    }

    async function invEffectiveRate(code, on) {
      // null when the code has no rate on that date (or the lookup failed): a 0% code is a rate
      if (!code || !on) return null;
      const key = code + '|' + on;
      if (_invRateCache[key] != null) return _invRateCache[key];
      try {
        const res = await fetch(API + '/reports/tax-rates/effective?code=' + encodeURIComponent(code) + '&on=' + encodeURIComponent(on));
        if (res.ok) { const d = await res.json(); _invRateCache[key] = (d.rate != null ? Number(d.rate) : null); return _invRateCache[key]; }
      } catch (_) {}
      return null;
    }

    function invRecompute() {
      let sub = 0, tax = 0;
      document.querySelectorAll('#inv-items-body .inv-line').forEach(tr => {
        const qty = parseFloat(tr.querySelector('.il-qty').value) || 0;
        const price = parseFloat(tr.querySelector('.il-price').value) || 0;
        const rate = parseFloat(tr.querySelector('.il-rate').value) || 0;
        const treat = tr.querySelector('.il-treat').value;
        // as the server: each line, then its VAT, half-up to the currency's places (£59.97, not 60)
        const ccy = invCurrency();
        const lt = Math.max(0, roundMoney(qty * price, ccy));
        tr.querySelector('.il-total').textContent = invFmt(lt);
        sub = addMoney(sub, lt);
        if (treat === 'standard') tax = addMoney(tax, roundMoney(lt * rate / 100, ccy));
      });
      const g = (id, v) => { const e = document.getElementById(id); if (e) e.textContent = invFmt(v); };
      g('inv-sub', sub); g('inv-tax-total', tax); g('inv-grand', sub + tax);
      return { sub, tax, total: sub + tax };
    }

    function invCollectItems() {
      const items = [];
      document.querySelectorAll('#inv-items-body .inv-line').forEach(tr => {
        const desc = tr.querySelector('.il-desc').value.trim();
        const qty = parseFloat(tr.querySelector('.il-qty').value) || 0;
        const price = parseMoney(tr.querySelector('.il-price').value);
        if (!desc && qty <= 0) return;
        const rate = parseFloat(tr.querySelector('.il-rate').value) || 0;
        items.push({
          product_name: desc || t('itemWord'),
          quantity: qty > 0 ? qty : 1,
          unit_price: price,
          line_total: null,                        // the server works it out, to the currency's places
          tax_rate: rate, taxable: true,
          tax_code: tr.querySelector('.il-code').value || null,
          tax_treatment: tr.querySelector('.il-treat').value || 'standard',
          sstid: (tr.querySelector('.il-sstid').value || '').trim() || null,
          inventory_item_id: tr.dataset.itemId || null,
        });
      });
      return items;
    }

    // Build the POST body for both create and preview. Returns null on a
    // validation error (and shows the alert).
    function invBuildBody(opts) {
      const allowBlankNumber = !!(opts && opts.allowBlankNumber);
      const number = document.getElementById('inv-number').value.trim();
      const kind = document.getElementById('inv-kind').value;
      const currency = invCurrency();
      const issue_date = document.getElementById('inv-issue').value;
      const due_date = document.getElementById('inv-due').value;
      const entity_id = document.getElementById('inv-entity').value || null;
      const description = document.getElementById('inv-desc').value.trim() || null;
      if ((!number && !allowBlankNumber) || !issue_date || !due_date) {
        showAlert(t(allowBlankNumber ? 'qtHeaderRequired' : 'invHeaderRequired'), true); return null;
      }
      const body = { number, kind, amount: 0, currency, issue_date, due_date, entity_id, description, status: 'issued' };
      if (_invMode === 'itemized') {
        const items = invCollectItems();
        if (!items.length) { showAlert(t('invNeedLine'), true); return null; }
        body.items = items;
      } else {
        const amount = parseMoney(document.getElementById('inv-amount').value);
        const taxRate = parseFloat(document.getElementById('inv-tax-rate').value) || 0;
        const taxCode = document.getElementById('inv-tax-code').value || null;
        const taxTreatment = document.getElementById('inv-tax-treatment').value || 'standard';
        body.amount = amount;
        if (amount > 0 && (taxRate > 0 || taxCode || taxTreatment !== 'standard')) {
          body.items = [{ product_name: description || number, quantity: 1, unit_price: amount,
            line_total: amount, tax_rate: taxRate, taxable: true, tax_code: taxCode, tax_treatment: taxTreatment }];
        }
      }
      return body;
    }

    function invSetMode(mode) {
      _invMode = mode;
      const itemized = mode === 'itemized';
      document.getElementById('inv-items-section').style.display = itemized ? '' : 'none';
      document.getElementById('inv-simple-fields').style.display = itemized ? 'none' : 'flex';
      document.getElementById('inv-mode-itemized').classList.toggle('active', itemized);
      document.getElementById('inv-mode-simple').classList.toggle('active', !itemized);
      if (itemized && !document.querySelector('#inv-items-body .inv-line')) invAddLine();
    }

    document.getElementById('inv-mode-itemized').addEventListener('click', () => invSetMode('itemized'));
    document.getElementById('inv-mode-simple').addEventListener('click', () => invSetMode('simple'));
    document.getElementById('inv-add-line').addEventListener('click', () => invAddLine());
    document.getElementById('inv-currency').addEventListener('change', invRecompute);

    // Row interactions (delegated).
    document.getElementById('inv-items-body').addEventListener('input', (e) => {
      if (e.target.classList.contains('il-desc')) {
        const price = _invProductPrice[e.target.value.trim().toLowerCase()];
        if (price != null) { const row = e.target.closest('tr'); const pe = row.querySelector('.il-price'); if (!parseFloat(pe.value)) pe.value = price; }
        invLinkStock(e.target.closest('tr'));
      }
      invRecompute();
    });

    // A line whose description is a stock item's name or code moves that item's
    // stock once the invoice is issued (docs/PLAN_INVENTORY_GL.md): the line is
    // linked and says so. The items join the description suggestions.
    let _invStockItems = {};
    async function invLoadStockItems() {
      try {
        const res = await fetch(API + '/manager-reports/inventory/items');
        if (!res.ok) return;
        const items = await res.json();
        _invStockItems = {};
        (items || []).filter((i) => i.is_active !== false).forEach((i) => {
          _invStockItems[String(i.name).trim().toLowerCase()] = i;
          if (i.sku) _invStockItems[String(i.sku).trim().toLowerCase()] = i;
        });
        const dl = document.getElementById('inv-products-datalist');
        if (dl) {
          const have = new Set([...dl.options].map((o) => o.value.toLowerCase()));
          (items || []).filter((i) => i.is_active !== false && !have.has(String(i.name).toLowerCase())).forEach((i) => {
            const o = document.createElement('option'); o.value = i.name; dl.appendChild(o);
          });
        }
        document.querySelectorAll('#inv-items-body .inv-line').forEach(invLinkStock);
      } catch (_) {}
    }
    function invLinkStock(tr) {
      if (!tr) return;
      const item = _invStockItems[(tr.querySelector('.il-desc').value || '').trim().toLowerCase()];
      if (item) tr.dataset.itemId = item.id; else delete tr.dataset.itemId;
      const badge = tr.querySelector('.il-stock');
      if (badge) badge.hidden = !item;
    }
    document.getElementById('inv-items-body').addEventListener('change', async (e) => {
      if (e.target.classList.contains('il-code')) {
        const row = e.target.closest('tr');
        delete row.dataset.stdCode;                // the user's choice, Manual rate included
        delete row.dataset.autoCode;
        const rate = await invEffectiveRate(e.target.value, document.getElementById('inv-issue').value);
        if (rate != null) row.querySelector('.il-rate').value = rate;
        invRecompute();
      }
    });
    // A rate typed over the standard code set for the user is the rate they mean:
    // the code would bill its own rate (#93), so it goes back to Manual rate (#122).
    document.getElementById('inv-items-body').addEventListener('input', (e) => {
      const row = e.target.classList.contains('il-rate') && e.target.closest('tr');
      if (!row || row.dataset.autoCode !== '1') return;
      delete row.dataset.autoCode;
      delete row.dataset.stdCode;
      row.querySelector('.il-code').value = '';
    });
    document.getElementById('inv-items-body').addEventListener('click', (e) => {
      if (e.target.classList.contains('il-del')) {
        e.target.closest('tr').remove();
        if (!document.querySelector('#inv-items-body .inv-line')) invAddLine();
        invRecompute();
      }
    });

    // Client autofill: currency + due date from the entity's saved terms.
    document.getElementById('inv-entity').addEventListener('change', async () => {
      const id = document.getElementById('inv-entity').value;
      if (!id) return;
      try {
        const res = await fetch(API + '/entities/' + id);
        if (!res.ok) return;
        const ent = await res.json();
        if (ent.currency) { const cs = document.getElementById('inv-currency'); if (cs) { cs.value = ent.currency; invRecompute(); } }
        const m = (ent.payment_terms || '').match(/(\d+)/);
        if (m) {
          const issue = document.getElementById('inv-issue').value;
          // in whole days, not through UTC: local midnight read back in UTC was a day early east of Greenwich
          if (issue) document.getElementById('inv-due').value = datePlusDays(issue, parseInt(m[1], 10));
        }
      } catch (_) {}
    });

    async function invLoadProductDatalist() {
      try {
        const res = await fetch(API + '/products/catalog');
        if (!res.ok) return;
        const data = await res.json();
        const dl = document.getElementById('inv-products-datalist');
        if (dl) dl.innerHTML = (data.items || []).map(it => `<option value="${escapeHtml(it.product_name)}"></option>`).join('');
        (data.items || []).forEach(it => {
          const last = (it.last_unit_price != null) ? it.last_unit_price : null;
          if (last != null) _invProductPrice[it.product_name.toLowerCase()] = last;
        });
      } catch (_) {}
    }

    function invResetBuilder() {
      const body = document.getElementById('inv-items-body');
      if (body) body.innerHTML = '';
      const dl = document.getElementById('inv-download');
      if (dl) dl.style.display = 'none';
      if (_invMode === 'itemized') invAddLine();
      invRecompute();
    }

    let _invBuilderInit = false;
    function invInitBuilder() {
      if (_invBuilderInit) return;
      _invBuilderInit = true;
      // Default the invoice currency to the company/preferred currency BEFORE
      // computing totals, so the live Subtotal/Tax/Total show the right code
      // (not the dropdown's first option, IRR).
      applyDefaultFormCurrency();
      invSetMode('itemized');     // seeds the first empty line
      invRecompute();             // refresh totals with the initialized currency
      invLoadProductDatalist().then(invLoadStockItems);
    }

    document.getElementById('inv-preview').addEventListener('click', async () => {
      const body = invBuildBody();
      if (!body) return;
      const btn = document.getElementById('inv-preview');
      btn.disabled = true;
      try {
        const res = await fetch(API + '/invoices/preview-pdf', {
          method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
        });
        if (!res.ok) { const e = await res.json().catch(() => ({})); showAlert(e.detail || t('invPreviewFailed'), true); return; }
        const blob = await res.blob();
        window.open(URL.createObjectURL(blob), '_blank', 'noopener');
      } catch (_) { showAlert(t('invPreviewFailed'), true); }
      finally { btn.disabled = false; }
    });

    document.getElementById('inv-add').addEventListener('click', async () => {
      const body = invBuildBody();
      if (!body) return;
      try {
        const res = await fetch(API + '/invoices', {
          method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
        });
        const data = await res.json().catch(() => ({}));
        if (!res.ok) { showAlert(data.detail || t('msgInvoiceCreateError'), true); return; }
        showAlert(t('msgInvoiceCreated'));
        // Offer the branded PDF for the just-created invoice.
        const dl = document.getElementById('inv-download');
        if (dl && data.id) { dl.href = API + '/invoices/' + data.id + '/pdf'; dl.style.display = ''; }
        // Reset for the next invoice.
        document.getElementById('inv-number').value = '';
        document.getElementById('inv-amount').value = '0';
        document.getElementById('inv-tax-rate').value = '0';
        document.getElementById('inv-desc').value = '';
        document.getElementById('inv-entity').value = '';
        document.getElementById('inv-bank-code').value = '';
        invResetBuilder();
        setInvoiceDateDefaults();
        // the tax code is kept: show its rate again, not the 0 just reset (#122)
        if (document.getElementById('inv-tax-code').value && typeof autofillInvoiceTaxRate === 'function') autofillInvoiceTaxRate();
        else if (typeof invApplySimpleStandardCode === 'function') {
          delete document.getElementById('inv-tax-code').dataset.userSet;   // a new invoice starts standard-rated
          invApplySimpleStandardCode();
        }
        applyDefaultFormCurrency();
        loadInvoices(data.id);
        loadOwnerDashboard();
      } catch (err) { showAlert(t('msgConnectionError') + err.message, true); }
    });

    // ═══════ سامانه مؤدیان export ═══════
    let _moRows = [];
    async function loadMoadian() {
      const body = document.getElementById('mo-tbody');
      const state = document.getElementById('mo-state').value || 'pending';
      try {
        const res = await fetch(API + '/moadian/invoices?state=' + encodeURIComponent(state));
        const data = await readJsonSafe(res);
        if (!res.ok) { body.innerHTML = `<tr><td colspan="9" class="empty-state">${escapeHtml(qtError(data, 'moLoadFailed'))}</td></tr>`; return; }
        const st = data.settings || {};
        document.getElementById('mo-memory').value = st.memory_id || '';
        document.getElementById('mo-sstid').value = st.default_sstid || '';
        document.getElementById('mo-mu').value = st.default_mu || '';
        document.getElementById('mo-deadline').value = st.deadline_days || 12;
        _moRows = data.invoices || [];
        document.getElementById('mo-summary').textContent = data.overdue
          ? tf('moOverdueCount', { n: Number(data.overdue) }) : '';
        document.getElementById('mo-all').checked = false;
        if (!_moRows.length) { body.innerHTML = `<tr><td colspan="9" class="empty-state">${escapeHtml(t('moNone'))}</td></tr>`; return; }
        body.innerHTML = '';
        _moRows.forEach(r => {
          const late = r.moadian_status === null && r.days_left < 0;
          const deadline = r.moadian_status ? escapeHtml(formatDisplayDate(r.deadline))
            : `<span style="color:${late ? 'var(--danger, #b91c1c)' : 'inherit'};"><span class="nowrap">${escapeHtml(formatDisplayDate(r.deadline))}</span>${partSep()}<span class="nowrap">${escapeHtml(tf(late ? 'moDaysLate' : 'moDaysLeft', { n: Math.abs(r.days_left) }))}</span></span>`;
          const status = t('moState_' + (r.moadian_status || 'pending'))
            + (r.reference ? `<div style="font-size:0.72rem;color:var(--text-muted);" dir="ltr">${escapeHtml(r.reference)}</div>` : '')
            + (r.error ? `<div style="font-size:0.72rem;color:var(--danger, #b91c1c);">${escapeHtml(r.error)}</div>` : '')
            + (r.taxid ? `<div style="font-size:0.7rem;color:var(--text-muted);font-family:monospace;" dir="ltr">${escapeHtml(r.taxid)}</div>` : '');
          const ready = r.ready
            ? `<span style="color:var(--success, #15803d);">✓</span>${(r.warnings || []).map(w => `<div style="font-size:0.72rem;color:var(--text-muted);">${escapeHtml(w)}</div>`).join('')}`
            : (r.problems || []).map(p => `<div style="font-size:0.74rem;color:var(--danger, #b91c1c);">${escapeHtml(p)}</div>`).join('');
          const canSelect = r.ready && r.moadian_status !== 'confirmed';
          const actions = [
            `<button type="button" class="btn btn-secondary btn-sm mo-preview" data-id="${r.id}">${escapeHtml(t('moPreview'))}</button>`,
            r.taxid && r.moadian_status !== 'confirmed' ? `<button type="button" class="btn btn-secondary btn-sm mo-result" data-id="${r.id}" data-status="confirmed" style="margin-inline-start:0.3rem;">${escapeHtml(t('moMarkConfirmed'))}</button>` : '',
            r.taxid && r.moadian_status !== 'confirmed' ? `<button type="button" class="btn btn-secondary btn-sm mo-result" data-id="${r.id}" data-status="rejected" style="margin-inline-start:0.3rem;">${escapeHtml(t('moMarkRejected'))}</button>` : '',
          ].join('');
          const tr = document.createElement('tr');
          tr.innerHTML = `
            <td><input type="checkbox" class="mo-pick" data-id="${r.id}" aria-label="${escapeHtml(tf('moPickInvoice', { number: r.number }))}" ${canSelect ? '' : 'disabled'}></td>
            <td class="nowrap" dir="ltr">${escapeHtml(r.number)}</td><td class="nowrap">${escapeHtml(formatDisplayDate(r.issue_date))}</td><td>${escapeHtml(r.customer || '—')}</td>
            <td class="nowrap">${formatMoney(r.amount, r.currency)}</td><td>${deadline}</td><td>${status}</td><td>${ready}</td><td>${actions}</td>`;
          body.appendChild(tr);
        });
      } catch (_) {
        body.innerHTML = `<tr><td colspan="9" class="empty-state">${escapeHtml(t('moLoadFailed'))}</td></tr>`;
      }
    }
    document.getElementById('moadian-panel').addEventListener('toggle', (e) => { if (e.target.open) loadMoadian(); });
    document.getElementById('mo-state').addEventListener('change', loadMoadian);
    document.getElementById('mo-all').addEventListener('change', (e) => {
      document.querySelectorAll('#mo-tbody .mo-pick:not(:disabled)').forEach(cb => { cb.checked = e.target.checked; });
    });
    document.getElementById('mo-save').addEventListener('click', async () => {
      try {
        const res = await fetch(API + '/moadian/settings', {
          method: 'PUT', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            memory_id: document.getElementById('mo-memory').value.trim(),
            default_sstid: document.getElementById('mo-sstid').value.trim(),
            default_mu: document.getElementById('mo-mu').value.trim(),
            deadline_days: parseInt(document.getElementById('mo-deadline').value, 10) || 12,
          }),
        });
        const data = await readJsonSafe(res);
        if (!res.ok) { showAlert(qtError(data, 'moSaveFailed'), true); return; }
        showAlert(t('moSaved'));
        loadMoadian();
      } catch (_) { showAlert(t('moSaveFailed'), true); }
    });
    document.getElementById('mo-export').addEventListener('click', async () => {
      const ids = [...document.querySelectorAll('#mo-tbody .mo-pick:checked')].map(cb => cb.dataset.id);
      if (!ids.length) { showAlert(t('moPickSome'), true); return; }
      try {
        const res = await fetch(API + '/moadian/export', {
          method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ invoice_ids: ids }),
        });
        const data = await readJsonSafe(res);
        if (!res.ok) { showAlert(qtError(data, 'moExportFailed'), true); return; }
        if (data.count) {
          const file = { generated_at: data.generated_at, invoices: data.invoices, packets: data.packets };
          const url = URL.createObjectURL(new Blob([JSON.stringify(file, null, 2)], { type: 'application/json' }));
          const a = document.createElement('a');
          a.href = url; a.download = data.file_name; document.body.appendChild(a); a.click(); a.remove();
          setTimeout(() => URL.revokeObjectURL(url), 2000);
        }
        let msg = tf('moExported', { n: Number(data.count) || 0 });
        if (data.skipped && data.skipped.length) {
          msg += ' ' + tf('moSkipped', { n: data.skipped.length }) + ' '
            + data.skipped.map(x => `${x.number || x.id}: ${(x.problems || []).join('; ')}`).join(' | ');
        }
        showAlert(msg, !!(data.skipped && data.skipped.length));
        loadMoadian();
      } catch (_) { showAlert(t('moExportFailed'), true); }
    });
    document.getElementById('mo-tbody').addEventListener('click', async (e) => {
      const pv = e.target.closest('.mo-preview');
      const rs = e.target.closest('.mo-result');
      if (pv) {
        try {
          const res = await fetch(API + '/moadian/invoices/' + encodeURIComponent(pv.dataset.id) + '/preview');
          const data = await readJsonSafe(res);
          if (!res.ok) { showAlert(qtError(data, 'moLoadFailed'), true); return; }
          const head = data.provisional ? t('moProvisional') + '\n\n' : '';
          await uiConfirm({ title: t('moPreview'), message: head + JSON.stringify(data.packet, null, 2), confirmLabel: t('btnClose'), hideCancel: true });
        } catch (_) { showAlert(t('moLoadFailed'), true); }
        return;
      }
      if (rs) {
        const status = rs.dataset.status;
        const val = await uiPrompt({
          title: t(status === 'confirmed' ? 'moMarkConfirmed' : 'moMarkRejected'),
          message: t(status === 'confirmed' ? 'moRefPrompt' : 'moErrorPrompt'), value: '',
        });
        if (val === null || val === undefined) return;
        const body = status === 'confirmed' ? { status, reference: String(val).trim() } : { status, error: String(val).trim() };
        try {
          const res = await fetch(API + '/moadian/invoices/' + encodeURIComponent(rs.dataset.id), {
            method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
          });
          const data = await readJsonSafe(res);
          if (!res.ok) { showAlert(qtError(data, 'moSaveFailed'), true); return; }
          loadMoadian();
        } catch (_) { showAlert(t('moSaveFailed'), true); }
      }
    });

    // ═══════ Recurring invoices ═══════
    document.getElementById('ri-create').addEventListener('click', async () => {
      if (document.getElementById('inv-kind').value !== 'sales') { showAlert(t('qtSalesOnly'), true); return; }
      const body = invBuildBody({ allowBlankNumber: true });
      if (!body) return;
      if (!body.entity_id) { showAlert(t('riNeedCustomer'), true); return; }
      const terms = Math.max(0, Math.round((new Date(body.due_date + 'T00:00:00') - new Date(body.issue_date + 'T00:00:00')) / 86400000));
      const payload = {
        entity_id: body.entity_id, currency: body.currency, description: body.description,
        amount: body.amount || 0, items: body.items || [], start_date: body.issue_date, terms_days: terms,
        frequency: document.getElementById('ri-frequency').value,
        calendar: document.getElementById('ri-calendar').value || null,
        end_date: document.getElementById('ri-end').value || null,
        auto_send: document.getElementById('ri-auto-send').checked, issue_status: 'issued',
      };
      try {
        const res = await fetch(API + '/recurring-invoices', {
          method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload),
        });
        const data = await readJsonSafe(res);
        if (!res.ok) { showAlert(qtError(data, 'riSaveFailed'), true); return; }
        const n = (data.generated && data.generated.issued) || 0;
        showAlert(n ? tf('riCreatedNow', { n: Number(n) }) : tf('riCreatedLater', { d: formatDisplayDate(data.next_run_date) }));
        if (data.last_error) showAlert(data.last_error, true);
        loadRecurringInvoices(data.id);
        if (n) { loadInvoices(); if (typeof loadOwnerDashboard === 'function') loadOwnerDashboard(); }
      } catch (_) { showAlert(t('riSaveFailed'), true); }
    });

    async function loadRecurringInvoices(highlightId) {
      const body = document.getElementById('ri-tbody');
      if (!body) return;
      try {
        const res = await fetch(API + '/recurring-invoices');
        if (!res.ok) { body.innerHTML = `<tr><td colspan="7" class="empty-state">${escapeHtml(t('riLoadFailed'))}</td></tr>`; return; }
        const list = await res.json();
        if (!list.length) { body.innerHTML = `<tr><td colspan="7" class="empty-state">${escapeHtml(t('riNone'))}</td></tr>`; return; }
        body.innerHTML = '';
        list.forEach(r => {
          const ccy = (r.currency || 'IRR').toUpperCase();
          const toggle = r.status === 'ended' ? '' : `<button type="button" class="btn btn-secondary btn-sm ri-toggle" data-id="${r.id}" data-status="${r.status === 'active' ? 'paused' : 'active'}">${escapeHtml(t(r.status === 'active' ? 'riPause' : 'riResume'))}</button>`;
          const err = r.last_error ? `<div style="font-size:0.72rem;color:var(--danger, #b91c1c);">${escapeHtml(r.last_error)}</div>` : '';
          const mail = r.auto_send ? `<div style="font-size:0.72rem;color:var(--text-muted);">${escapeHtml(t('riEmailed'))}${r.entity_email ? ' → ' + escapeHtml(r.entity_email) : ''}</div>` : '';
          const tr = document.createElement('tr');
          tr.dataset.riId = r.id;
          tr.innerHTML = `
            <td>${escapeHtml(r.entity_name || '—')}${mail}</td>
            <td>${escapeHtml(joinParts([t('riFreq_' + r.frequency), r.calendar === 'jalali' ? t('riCalendarJalali') : '']))}</td>
            <td>${r.status === 'ended' ? '—' : escapeHtml(formatDisplayDate(r.next_run_date))}</td>
            <td>${formatMoney(r.total, ccy)} <span class="ccy-badge ccy-${escapeHtml(ccy)}">${escapeHtml(ccy)}</span></td>
            <td>${escapeHtml(localDigits(r.occurrences))}${r.last_invoice_number ? partSep() + '<bdi>' + escapeHtml(r.last_invoice_number) + '</bdi>' : ''}</td>
            <td>${escapeHtml(t('riStatus_' + r.status))}${err}</td>
            <td>${toggle}<button type="button" class="btn btn-danger btn-sm ri-del" data-id="${r.id}" data-name="${escapeHtml(r.name)}" style="margin-inline-start:0.3rem;">${escapeHtml(t('btnDelete') || 'Delete')}</button></td>`;
          body.appendChild(tr);
        });
        if (highlightId) flashRow(body.querySelector('tr[data-ri-id="' + CSS.escape(String(highlightId)) + '"]'));
      } catch (_) {
        body.innerHTML = `<tr><td colspan="7" class="empty-state">${escapeHtml(t('riLoadFailed'))}</td></tr>`;
      }
    }

    document.getElementById('ri-tbody').addEventListener('click', async (e) => {
      const tog = e.target.closest('.ri-toggle');
      const del = e.target.closest('.ri-del');
      if (tog) {
        try {
          const res = await fetch(API + '/recurring-invoices/' + encodeURIComponent(tog.dataset.id), {
            method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ status: tog.dataset.status }),
          });
          const data = await readJsonSafe(res);
          if (!res.ok) { showAlert(qtError(data, 'riSaveFailed'), true); return; }
          loadRecurringInvoices(tog.dataset.id);
        } catch (_) { showAlert(t('riSaveFailed'), true); }
        return;
      }
      if (del) {
        const ok = await uiConfirm({ title: t('btnDelete') || 'Delete', message: tf('riDeleteConfirm', { n: del.dataset.name }) });
        if (!ok) return;
        try {
          const res = await fetch(API + '/recurring-invoices/' + encodeURIComponent(del.dataset.id), { method: 'DELETE' });
          if (!res.ok) { const data = await readJsonSafe(res); showAlert(qtError(data, 'riSaveFailed'), true); return; }
          loadRecurringInvoices();
        } catch (_) { showAlert(t('riSaveFailed'), true); }
      }
    });

    // ═══════ Automatic reminders (owner switches them on) ═══════
    async function loadReminderSettings() {
      try {
        const res = await fetch(API + '/invoices/reminder-settings');
        if (!res.ok) return;
        const s = await res.json();
        document.getElementById('rem-enabled').checked = !!s.reminders_enabled;
        document.getElementById('rem-days').value = (s.reminder_days || []).join(', ');
        document.getElementById('rem-instructions').value = s.payment_instructions || '';
        document.getElementById('rem-link').value = s.payment_link || '';
        const st = document.getElementById('rem-mail-status');
        st.textContent = t(s.mail_configured ? 'remMailOn' : 'remMailOff');
        st.style.color = s.mail_configured ? 'var(--text-muted)' : 'var(--danger, #b91c1c)';
      } catch (_) {}
    }
    document.getElementById('inv-rem-panel').addEventListener('toggle', (e) => { if (e.target.open) loadReminderSettings(); });
    document.getElementById('rem-save').addEventListener('click', async () => {
      const days = document.getElementById('rem-days').value.split(/[,،;\s]+/).map(x => x.trim()).filter(Boolean)
        .map(x => parseInt(x.replace(/[۰-۹]/g, d => '۰۱۲۳۴۵۶۷۸۹'.indexOf(d)), 10));
      if (!days.length || days.some(Number.isNaN)) { showAlert(t('remDaysInvalid'), true); return; }
      const enabled = document.getElementById('rem-enabled').checked;
      if (enabled) {
        const ok = await uiConfirm({ title: t('remTitle'), message: t('remEnableConfirm') });
        if (!ok) return;
      }
      try {
        const res = await fetch(API + '/invoices/reminder-settings', {
          method: 'PUT', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            reminders_enabled: enabled, reminder_days: days,
            payment_instructions: document.getElementById('rem-instructions').value,
            payment_link: document.getElementById('rem-link').value.trim(),
          }),
        });
        const data = await readJsonSafe(res);
        if (!res.ok) { showAlert((data && typeof data.detail === 'string') ? data.detail : t('remSaveFailed'), true); return; }
        showAlert(t('remSaved'));
        loadReminderSettings();
      } catch (_) { showAlert(t('remSaveFailed'), true); }
    });

    // ═══════ Quotes (پیش‌فاکتور) ═══════
    // Same form as the invoice; the due date becomes "valid until".
    document.getElementById('inv-save-quote').addEventListener('click', async () => {
      if (document.getElementById('inv-kind').value !== 'sales') { showAlert(t('qtSalesOnly'), true); return; }
      const body = invBuildBody({ allowBlankNumber: true });
      if (!body) return;
      const payload = {
        number: body.number || null, issue_date: body.issue_date, valid_until: body.due_date,
        amount: body.amount || 0, currency: body.currency, description: body.description,
        entity_id: body.entity_id, items: body.items || [], status: 'draft',
      };
      try {
        const res = await fetch(API + '/quotes', {
          method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload),
        });
        const data = await readJsonSafe(res);
        if (!res.ok) { showAlert(qtError(data, 'qtSaveFailed'), true); return; }
        showAlert(tf('qtSaved', { n: data.number }));
        document.getElementById('inv-number').value = '';
        document.getElementById('inv-desc').value = '';
        invResetBuilder();
        loadQuotes(data.id);
      } catch (err) { showAlert(t('qtSaveFailed'), true); }
    });

    function qtError(data, fallbackKey) {
      if (data && typeof data.detail === 'string') return data.detail;
      if (data && Array.isArray(data.detail) && data.detail[0] && data.detail[0].msg) return data.detail[0].msg;
      return t(fallbackKey);
    }

    async function loadQuotes(highlightId) {
      const body = document.getElementById('quotes-tbody');
      if (!body) return;
      const filter = (document.getElementById('qt-filter') || {}).value || '';
      try {
        const res = await fetch(API + '/quotes' + (filter ? ('?status=' + encodeURIComponent(filter)) : ''));
        if (!res.ok) { body.innerHTML = `<tr><td colspan="6" class="empty-state">${escapeHtml(t('qtLoadFailed'))}</td></tr>`; return; }
        const list = await res.json();
        if (!list.length) { body.innerHTML = `<tr><td colspan="6" class="empty-state">${escapeHtml(t('qtNone'))}</td></tr>`; return; }
        body.innerHTML = '';
        list.forEach(q => {
          const ccy = (q.currency || 'IRR').toUpperCase();
          const st = q.effective_status || q.status;
          const open = q.status === 'draft' || q.status === 'sent';
          const canConvert = q.status !== 'converted' && q.status !== 'declined';
          const btn = (cls, key, extra) => `<button type="button" class="btn btn-secondary btn-sm ${cls}" data-id="${q.id}" data-number="${escapeHtml(q.number)}" style="margin-inline-start:0.3rem;" ${extra || ''}>${escapeHtml(t(key))}</button>`;
          const actions = [
            `<a class="btn btn-secondary btn-sm" href="${API}/quotes/${encodeURIComponent(q.id)}/pdf" target="_blank" rel="noopener" style="text-decoration:none;">PDF</a>`,
            q.status === 'draft' ? btn('qt-set', 'qtMarkSent', 'data-status="sent"') : '',
            open ? btn('qt-set', 'qtMarkAccepted', 'data-status="accepted"') : '',
            open ? btn('qt-set', 'qtMarkDeclined', 'data-status="declined"') : '',
            (q.status === 'declined' || q.status === 'accepted') ? btn('qt-set', 'qtReopen', 'data-status="draft"') : '',
            canConvert ? `<button type="button" class="btn btn-primary btn-sm qt-convert" data-id="${q.id}" data-number="${escapeHtml(q.number)}" style="margin-inline-start:0.3rem;">${escapeHtml(t('qtConvert'))}</button>` : '',
            q.status !== 'converted' ? `<button type="button" class="btn btn-danger btn-sm qt-del" data-id="${q.id}" data-number="${escapeHtml(q.number)}" style="margin-inline-start:0.3rem;">${escapeHtml(t('btnDelete') || 'Delete')}</button>` : '',
          ].join('');
          const invoiced = q.converted_invoice_number
            ? `<div style="font-size:0.72rem;color:var(--text-muted);">${escapeHtml(t('qtInvoicedAs'))} ${escapeHtml(q.converted_invoice_number)}</div>` : '';
          const tr = document.createElement('tr');
          tr.dataset.quoteId = q.id;
          tr.innerHTML = `
            <td>${escapeHtml(q.number)}</td>
            <td>${escapeHtml(q.entity_name || '—')}</td>
            <td><span class="qt-status qt-status-${escapeHtml(st)}">${escapeHtml(t('qtStatus_' + st))}</span>${invoiced}</td>
            <td>${formatMoney(q.amount, ccy)} <span class="ccy-badge ccy-${escapeHtml(ccy)}">${escapeHtml(ccy)}</span></td>
            <td>${escapeHtml(formatDisplayDate(q.valid_until))}</td>
            <td>${actions}</td>`;
          body.appendChild(tr);
        });
        if (highlightId) flashRow(body.querySelector('tr[data-quote-id="' + CSS.escape(String(highlightId)) + '"]'));
      } catch (err) {
        body.innerHTML = `<tr><td colspan="6" class="empty-state">${escapeHtml(t('qtLoadFailed'))}</td></tr>`;
      }
    }

    document.getElementById('qt-filter').addEventListener('change', () => loadQuotes());

    document.getElementById('quotes-tbody').addEventListener('click', async (e) => {
      const set = e.target.closest('.qt-set');
      const conv = e.target.closest('.qt-convert');
      const del = e.target.closest('.qt-del');
      if (set) {
        try {
          const res = await fetch(API + '/quotes/' + encodeURIComponent(set.dataset.id), {
            method: 'PATCH', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ status: set.dataset.status }),
          });
          const data = await readJsonSafe(res);
          if (!res.ok) { showAlert(qtError(data, 'qtSaveFailed'), true); return; }
          loadQuotes(set.dataset.id);
        } catch (_) { showAlert(t('qtSaveFailed'), true); }
        return;
      }
      if (conv) {
        let suggested = '';
        try {
          const r = await fetch(API + '/quotes/next-number');
          if (r.ok) suggested = (await r.json()).invoice_number || '';
        } catch (_) {}
        const number = await uiPrompt({
          title: tf('qtConvertTitle', { n: conv.dataset.number }),
          message: t('qtConvertPrompt'), value: suggested, confirmLabel: t('qtConvert'),
        });
        if (number === null || number === undefined) return;
        try {
          const res = await fetch(API + '/quotes/' + encodeURIComponent(conv.dataset.id) + '/convert', {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ number: String(number).trim() || null, status: 'issued' }),
          });
          const data = await readJsonSafe(res);
          if (!res.ok) { showAlert(qtError(data, 'qtConvertFailed'), true); return; }
          showAlert(tf('qtConverted', { n: data.invoice.number }));
          loadQuotes(conv.dataset.id);
          loadInvoices(data.invoice.id);
          if (typeof loadOwnerDashboard === 'function') loadOwnerDashboard();
        } catch (_) { showAlert(t('qtConvertFailed'), true); }
        return;
      }
      if (del) {
        const ok = await uiConfirm({ title: t('btnDelete') || 'Delete', message: tf('qtDeleteConfirm', { n: del.dataset.number }) });
        if (!ok) return;
        try {
          const res = await fetch(API + '/quotes/' + encodeURIComponent(del.dataset.id), { method: 'DELETE' });
          if (!res.ok) { const data = await readJsonSafe(res); showAlert(qtError(data, 'qtSaveFailed'), true); return; }
          loadQuotes();
        } catch (_) { showAlert(t('qtSaveFailed'), true); }
      }
    });

    async function runInvoiceOCRImport(createDirect) {
      const fileInput = document.getElementById('inv-ocr-file');
      const statusEl = document.getElementById('inv-ocr-status');
      const btnScan = document.getElementById('inv-ocr-scan');
      const btnCreate = document.getElementById('inv-ocr-create');
      const file = (fileInput && fileInput.files && fileInput.files[0]) ? fileInput.files[0] : null;
      if (!file) { showAlert(t('msgChooseInvoiceFile'), true); return; }
      const fd = new FormData();
      fd.append('file', file);
      fd.append('kind', document.getElementById('inv-kind').value || 'sales');
      fd.append('create', createDirect ? 'true' : 'false');
      const entityId = document.getElementById('inv-entity').value || '';
      if (entityId) fd.append('entity_id', entityId);
      const desc = (document.getElementById('inv-desc').value || '').trim();
      if (desc) fd.append('description', desc);
      if (statusEl) statusEl.textContent = t('msgScanningInvoice');
      btnScan.disabled = true;
      btnCreate.disabled = true;
      try {
        const res = await fetch(API + '/invoices/ocr-import', { method: 'POST', body: fd });
        const data = await res.json().catch(() => ({}));
        if (!res.ok) {
          showAlert(data.detail || 'OCR import failed.', true);
          if (statusEl) statusEl.textContent = '';
          return;
        }
        const s = data.suggested || {};
        // A scanned invoice fills the single-amount fields — switch to that mode
        // so the imported amount is visible/editable.
        if (typeof invSetMode === 'function') invSetMode('simple');
        if (s.number) document.getElementById('inv-number').value = s.number;
        if (s.kind) document.getElementById('inv-kind').value = s.kind;
        if (s.amount != null) document.getElementById('inv-amount').value = String(s.amount);
        if (s.issue_date) document.getElementById('inv-issue').value = s.issue_date;
        if (s.due_date) {
          document.getElementById('inv-due').value = s.due_date;
          // Scanned due date counts as user-provided — don't recompute net-30.
          _invDueManuallySet = true;
        }
        if (s.description) document.getElementById('inv-desc').value = s.description;
        if (s.entity_id && document.getElementById('inv-entity')) {
          document.getElementById('inv-entity').value = s.entity_id;
        }
        const conf = (data.confidence != null) ? `confidence ${Math.round((Number(data.confidence) || 0) * 100)}%` : 'confidence N/A';
        const vendor = data.vendor_name ? `vendor: ${data.vendor_name}` : 'vendor: unknown';
        if (statusEl) statusEl.textContent = `${vendor}, ${conf}`;
        if (data.created_invoice && createDirect) {
          showAlert(t('msgInvoiceScannedCreated'));
          loadInvoices();
          loadOwnerDashboard();
        } else {
          showAlert(t('msgInvoiceScannedFilled'));
        }
      } catch (err) {
        showAlert(t('msgConnectionError') + err.message, true);
        if (statusEl) statusEl.textContent = '';
      } finally {
        btnScan.disabled = false;
        btnCreate.disabled = false;
      }
    }

    document.getElementById('inv-ocr-scan').addEventListener('click', () => runInvoiceOCRImport(false));
    document.getElementById('inv-ocr-create').addEventListener('click', () => runInvoiceOCRImport(true));
    document.getElementById('recurring-create').addEventListener('click', async () => {
      const text = document.getElementById('recurring-text').value.trim();
      if (!text) { showAlert(t('msgRecurringTextRequired'), true); return; }
      try {
        const res = await fetch(API + '/recurring/from-text', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ text })
        });
        const data = await res.json().catch(() => ({}));
        if (!res.ok) { showAlert(data.detail || t('msgRecurringCreateError'), true); return; }
        showAlert(t('msgRecurringSaved'));
        document.getElementById('recurring-text').value = '';
        loadRecurringRules(data.id);
      } catch (err) { showAlert(t('msgConnectionError') + err.message, true); }
    });

    // ═══════ Budgets (the dashboard's spend tab) ═══════
    async function loadBudgets() {
      if (!onPage('dashboard')) return;
      const monthVal = document.getElementById('budget-month').value || currentMonthKey();
      try {
        const res = await fetch(API + '/budgets/actual-vs-budget?month=' + encodeURIComponent(monthVal));
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || t('msgFailed'));
        const rows = data.rows || [];
        // the chart's expense accounts, offered as the category is typed; a
        // category given as a code reads with its name ("6112" alone did)
        const names = await accountNamesByCode();
        const classes = await accountClasses();
        const list = document.getElementById('budget-category-list');
        if (list && !list.options.length) {
          list.innerHTML = Object.entries(names)
            .filter(([code]) => { const k = classes[code] || code; return '56789'.includes(k[0]) && !k.startsWith('91'); })
            .map(([code, name]) => `<option value="${escapeHtml(code)}">${escapeHtml(name)}</option>`).join('');
        }
        const category = (c) => names[c] ? c + ' — ' + names[c] : c;
        if (!rows.length) {
          budgetWrap.innerHTML = '<p class="empty-state" style="padding:0.5rem;">' + escapeHtml(t('budgetNoRows')) + '</p>';
          return;
        }
        budgetWrap.innerHTML = `
          <table class="mini-table">
            <thead><tr><th scope="col">${escapeHtml(t('labelCategory'))}</th><th scope="col">${escapeHtml(t('labelLimit'))}</th><th scope="col">${escapeHtml(t('budgetColActual'))}</th><th scope="col">${escapeHtml(t('budgetColVariance'))}</th><th scope="col">${escapeHtml(t('budgetColUsed'))}</th><th scope="col"></th></tr></thead>
            <tbody>
              ${rows.map(r => `<tr data-id="${escapeHtml(r.id || '')}" data-limit="${escapeHtml(String(r.limit_amount))}" data-category="${escapeHtml(r.category)}">
                <td>${escapeHtml(category(r.category))}</td>
                <td>${formatAmount(r.limit_amount)}</td>
                <td>${formatAmount(r.actual_amount)}</td>
                <td>${formatAmount(r.variance)}</td>
                <td>${escapeHtml(localDigits(r.utilization_pct + '%'))}</td>
                <td style="white-space:nowrap;">${r.id ? `<button type="button" class="btn btn-secondary btn-sm budget-edit">${escapeHtml(t('btnEdit'))}</button>
                  <button type="button" class="btn btn-secondary btn-sm budget-del">${escapeHtml(t('btnDelete'))}</button>` : ''}</td>
              </tr>`).join('')}
            </tbody>
          </table>
        `;
      } catch (err) {
        budgetWrap.innerHTML = '<p class="empty-state" style="padding:0.5rem;">' + escapeHtml(t('budgetLoadError')) + '</p>';
      }
    }

    // Edit / delete a budget line (roadmap §4.7); the table redraws on each load.
    budgetWrap.addEventListener('click', async (e) => {
      const tr = e.target.closest('tr[data-id]');
      if (!tr || !tr.dataset.id) return;
      const url = API + '/budgets/' + encodeURIComponent(tr.dataset.id);
      if (e.target.closest('.budget-edit')) {
        const v = await uiPrompt({ title: tr.dataset.category, message: t('budgetEditPrompt'), type: 'number', value: tr.dataset.limit });
        if (v === null) return;
        const n = parseInt(v, 10);
        if (!Number.isFinite(n) || n <= 0) { showAlert(t('budgetEditBad'), true); return; }
        const res = await fetch(url, { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ limit_amount: n }) });
        const d = await res.json().catch(() => ({}));
        if (!res.ok) { showAlert(typeof d.detail === 'string' ? d.detail : t('budgetSaveFailed'), true); return; }
        loadBudgets();
      } else if (e.target.closest('.budget-del')) {
        if (!(await uiConfirm({ message: tf('budgetDeleteConfirm', { category: tr.dataset.category }), confirmLabel: t('btnDelete'), danger: true }))) return;
        const res = await fetch(url, { method: 'DELETE' });
        if (!res.ok) { showAlert(t('budgetSaveFailed'), true); return; }
        loadBudgets();
      }
    });

    document.getElementById('budget-save').addEventListener('click', async () => {
      const month = document.getElementById('budget-month').value;
      const category = document.getElementById('budget-category').value.trim();
      const limit_amount = parseMoney(document.getElementById('budget-limit').value);
      if (!month || !category) { showAlert(t('msgBudgetFieldsRequired'), true); return; }
      try {
        const res = await fetch(API + '/budgets', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ month, category, limit_amount })
        });
        const data = await res.json().catch(() => ({}));
        if (!res.ok) { showAlert(data.detail || t('msgBudgetSaveFailed'), true); return; }
        showAlert(t('msgBudgetSaved'));
        loadBudgets();
      } catch (err) { showAlert(t('msgConnectionError') + err.message, true); }
    });
    // Copy this month's budgets into the next one, optionally changed by a percentage.
    document.getElementById('budget-roll').addEventListener('click', async () => {
      const from = document.getElementById('budget-month').value || currentMonthKey();
      const pct = await uiPrompt({ title: t('budgetRollBtn'), message: t('budgetRollPrompt'), type: 'number', value: '0' });
      if (pct === null) return;
      const change = parseFloat(pct || '0');
      if (!Number.isFinite(change) || change < -99 || change > 1000) { showAlert(t('budgetRollBad'), true); return; }
      try {
        const res = await fetch(API + '/budgets/roll-forward', {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ from_month: from, months: 1, change_pct: change }) });
        const d = await res.json().catch(() => ({}));
        if (!res.ok) { showAlert(typeof d.detail === 'string' ? d.detail : t('budgetSaveFailed'), true); return; }
        showAlert(tf('budgetRolled', { n: d.created, month: (d.months || [])[0] || '', kept: d.kept }));
      } catch (err) { showAlert(t('budgetSaveFailed'), true); }
    });
    document.getElementById('snapshot-btn').addEventListener('click', async () => {
      try {
        const res = await fetch(API + '/exports/monthly-snapshot', { method: 'POST' });
        const data = await res.json().catch(() => ({}));
        if (!res.ok) { showAlert(data.detail || t('msgSnapshotFailed'), true); return; }
        showAlert(t('msgSnapshotCreated') + (data.snapshot_file || 'ok'));
        // Served only to this company's signed-in users (never from /uploads).
        if (data.snapshot_file) window.open(API + data.snapshot_file, '_blank');
      } catch (err) { showAlert(t('msgConnectionError') + err.message, true); }
    });
    document.getElementById('notify-btn').addEventListener('click', async () => {
      try {
        const res = await fetch(API + '/notifications/check', { method: 'POST' });
        const data = await res.json().catch(() => ({}));
        if (!res.ok) { showAlert(data.detail || t('msgAlertsCheckFailed'), true); return; }
        const channel = { slack: 'digestChannelSlack', telegram: 'digestChannelTelegram', email: 'digestChannelEmail' };
        showAlert(t('msgAlertsChecked') + (joinList((data.delivered || []).map((c) => (channel[c] ? t(channel[c]) : c))) || t('msgNoneDelivered')));
      } catch (err) { showAlert(t('msgConnectionError') + err.message, true); }
    });

    document.getElementById('missing-refs-wrap').addEventListener('click', async (e) => {
      const upBtn = e.target.closest('.missing-ref-upload');
      if (upBtn) {
        const id = upBtn.dataset.id;
        const fileInput = document.querySelector('.missing-ref-file[data-id="' + id + '"]');
        const files = Array.from((fileInput && fileInput.files) || []);
        if (!files.length) {
          showAlert(t('msgChooseImageFiles'), true);
          return;
        }
        try {
          upBtn.disabled = true;
          const uploaded = await uploadFilesToAttachments(files);
          const existingIds = await getTransactionAttachmentIds(id);
          const allIds = existingIds.concat(uploaded.map(a => a.id));
          const patchRes = await fetch(API + '/transactions/' + encodeURIComponent(id), {
            method: 'PATCH',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ attachment_ids: allIds })
          });
          const patchData = await patchRes.json().catch(() => ({}));
          if (!patchRes.ok) {
            showAlert(patchData.detail || t('msgAttachLinkFailed'), true);
            return;
          }
          if (uploaded.length) {
            try {
              const ocr = await runAttachmentOCR(uploaded[0].id);
              const refInput = document.querySelector('.missing-ref-input[data-id="' + id + '"]');
              if (refInput && !refInput.value.trim() && ocr.invoice_or_receipt_no) {
                refInput.value = ocr.invoice_or_receipt_no;
              }
              showAlert(t('msgAttachOcrDone'));
            } catch (_) {
              showAlert(t('msgAttachLinked'));
            }
          } else {
            showAlert(t('msgAttachLinked'));
          }
          if (fileInput) fileInput.value = '';
          loadOwnerDashboard();
        } catch (err) {
          showAlert(t('msgUploadFailed') + err.message, true);
        } finally {
          upBtn.disabled = false;
        }
        return;
      }
      const btn = e.target.closest('.missing-ref-save');
      if (!btn) return;
      const id = btn.dataset.id;
      const input = document.querySelector('.missing-ref-input[data-id="' + id + '"]');
      const reference = (input && input.value || '').trim();
      if (!reference) { showAlert(t('msgReferenceEmpty'), true); return; }
      try {
        const res = await fetch(API + '/transactions/' + encodeURIComponent(id), {
          method: 'PATCH',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ reference })
        });
        const data = await res.json().catch(() => ({}));
        if (!res.ok) { showAlert(data.detail || t('msgReferenceSaveError'), true); return; }
        showAlert(t('msgReferenceUpdated'));
        loadMissingReferences();
        loadOwnerDashboard();
      } catch (err) { showAlert(t('msgConnectionError') + err.message, true); }
    });

    // Maps an entity type to the voucher link role it is saved under.
    function entityRoleForType(type) {
      const tp = String(type || '').toLowerCase();
      if (tp === 'employee') return 'payee';
      if (tp === 'client' || tp === 'bank' || tp === 'supplier' || tp === 'payee') return tp;
      return '';
    }

    async function openEntityTransactions(entityId, entityName, entityType) {
      const modal = document.getElementById('account-modal');
      const body = document.getElementById('account-modal-body');
      const title = document.getElementById('account-modal-title');
      const prevType = (currentEntityContext && currentEntityContext.entityId === entityId) ? currentEntityContext.entityType : '';
      currentEntityContext = { entityId, entityName, entityType: entityType || prevType || '', controlAccount: null };
      title.textContent = tf('entTxTitle', { name: entityName }) + ' — ' + t('loading');
      body.innerHTML = '<p class="empty-state">' + escapeHtml(t('loading')) + '</p>';
      // nine columns: at the usual 860px the balance and the actions sat off the edge (U4)
      modal.querySelector('.modal-card').classList.add('modal-wide');
      modal.style.display = 'flex';
      try {
        const res = await fetch(API + '/reports/entities/' + encodeURIComponent(entityId) + '/transactions');
        if (!res.ok) throw new Error(res.statusText);
        const transactions = await res.json();
        entityTransactionsCache = transactions || [];
        await loadEntityOptions();
        title.textContent = tf('entTxTitle', { name: entityName });
        if (transactions.length) {
          const first = transactions[0];
          currentEntityContext.controlAccount = first.entity_control_account || null;
          if (!currentEntityContext.entityType) {
            const own = (first.entity_links || []).find(l => l.entity_id === entityId);
            if (own && own.entity_type) currentEntityContext.entityType = own.entity_type;
          }
        }
        // Manual entry from the statement itself (QA: "no feature for adding
        // transactions manually") — opens the editor in create mode with the
        // entity already linked.
        const search = transactions.length ? `
            <input type="search" class="entity-tx-search" value="${escapeHtml(entityTxQuery)}" placeholder="${escapeHtml(t('entTxSearch'))}"
              aria-label="${escapeHtml(t('entTxSearch'))}" autocomplete="off" style="flex:1; min-width:12rem; margin:0;">
            <span class="entity-tx-count fc-note" aria-live="polite" style="align-self:center;"></span>` : '';
        const toolbar = `
          <div style="display:flex; justify-content:flex-end; gap:0.4rem; flex-wrap:wrap; margin-bottom:0.5rem;">${search}
            <a class="btn btn-secondary btn-sm" target="_blank" rel="noopener" href="${API}/entities/${encodeURIComponent(entityId)}/statement.pdf">${escapeHtml(t('entStatementPdf'))}</a>
            <button type="button" class="btn btn-secondary btn-sm entity-statement-email">${escapeHtml(t('entStatementEmail'))}</button>
            <button type="button" class="btn btn-primary btn-sm entity-tx-add">${escapeHtml(t('entTxAddBtn'))}</button>
          </div>`;
        if (!transactions.length) {
          body.innerHTML = toolbar + '<p class="empty-state">' + escapeHtml(t('entTxEmpty')) + '</p>';
          return;
        }
        // Statement-of-account columns: Debtor = the entity paid / gave,
        // Creditor = the entity received, Remaining = running balance.
        // Newest first: years of history opened on the oldest entry (the owner, 2026-10-13).
        // The server's running balance is per row, so the top row reads today's balance.
        const money = (n, ccy) => (n ? formatMoney(n, ccy) : '');
        const newestFirst = transactions.slice().reverse();
        const withFiles = transactions.some((t0) => (t0.attachments || []).length);
        body.innerHTML = toolbar + `
          <table class="detail-table ent-tx-table">
            <thead><tr>
              <th scope="col">${escapeHtml(t('labelDate'))}</th><th scope="col">${escapeHtml(t('labelReference'))}</th><th scope="col">${escapeHtml(t('entTxColCcy'))}</th>
              <th scope="col">${escapeHtml(t('labelDescription'))}</th>${withFiles ? `<th scope="col">${escapeHtml(t('entTxColAttachments'))}</th>` : ''}
              <th scope="col" class="num" title="${escapeHtml(t('entTxDebtorHint'))}">${escapeHtml(t('entTxDebtor'))}</th>
              <th scope="col" class="num" title="${escapeHtml(t('entTxCreditorHint'))}">${escapeHtml(t('entTxCreditor'))}</th>
              <th scope="col" class="num" title="${escapeHtml(t('entTxRemainingHint'))}">${escapeHtml(t('entTxRemaining'))}</th>
              <th scope="col">${escapeHtml(t('entTxColActions'))}</th>
            </tr></thead>
            <tbody>
              ${newestFirst.map(t0 => {
                const ccy = (t0.currency || 'IRR').toUpperCase();
                const att = (t0.attachments || []);
                const attHtml = att.length
                  ? att.map(a => {
                      const href = encodeURI(String(a.url || ''));
                      return `<a href="${escapeHtml(href)}" target="_blank" rel="noreferrer">${escapeHtml(a.file_name || 'attachment')}</a>`;
                    }).join('<br>')
                  : '—';
                const placed = t0.entity_placed !== false;
                const paid = placed ? money(t0.entity_paid, ccy) : '—';
                const received = placed ? money(t0.entity_received, ccy) : '—';
                const remaining = placed ? formatMoney(t0.entity_balance || 0, ccy) : '—';
                // what the search looks in: the date as shown and as stored, the reference,
                // the description and the amounts, each as shown and as plain digits
                const said = [formatDateDual(t0.date), t0.date, t0.reference, t0.description,
                  paid, received, t0.entity_paid || '', t0.entity_received || ''].join(' ');
                return `<tr class="entity-tx-row" data-q="${escapeHtml(entityTxFold(said))}">
                  <td>${escapeHtml(formatDateDual(t0.date))}</td>
                  <td class="ent-tx-ref">${escapeHtml(t0.reference || '—')}</td>
                  <td><span class="ccy-badge ccy-${escapeHtml(ccy)}">${escapeHtml(ccy)}</span></td>
                  <td dir="auto" class="ent-tx-desc">${escapeHtml(t0.description || '—')}</td>
                  ${withFiles ? `<td>${attHtml}</td>` : ''}
                  <td class="num">${paid}</td>
                  <td class="num">${received}</td>
                  <td class="num ent-tx-balance" style="font-weight:600;">${remaining}</td>
                  <td><div class="cell-actions nowrap">
                    <button type="button" class="btn btn-secondary btn-sm entity-tx-edit" data-tx-id="${t0.id}">${escapeHtml(t('btnEdit'))}</button>
                    <button type="button" class="btn btn-danger btn-sm entity-tx-del" data-tx-id="${t0.id}">${escapeHtml(t('btnDelete'))}</button>
                  </div></td>
                </tr>`;
              }).join('')}
              <tr class="entity-tx-none" hidden><td colspan="${withFiles ? 9 : 8}" class="empty-state">${escapeHtml(t('entTxNoMatch'))}</td></tr>
            </tbody>
          </table>
        `;
        const box = body.querySelector('.entity-tx-search');
        box.addEventListener('input', () => { entityTxQuery = box.value; entityTxFilter(body); });
        entityTxFilter(body);
      } catch (err) {
        body.innerHTML = '<p class="empty-state">' + escapeHtml(t('entTxLoadError')) + '</p>';
      }
    }

    // Both sides of a search compared alike: «ي/ك» as «ی/ک» (Sepidar's text), Persian digits as
    // Latin, and no group separators, so «۴۸٬۴۷۸٬۵۰۰», «48,478,500» and «48478500» are one figure.
    function entityTxFold(s) {
      return latinDigits(foldFa(s)).replace(/,/g, '').replace(/\s+/g, ' ');
    }

    function entityTxFilter(body) {
      const q = entityTxFold(entityTxQuery.trim());
      const rows = [...body.querySelectorAll('tr.entity-tx-row')];
      let shown = 0;
      rows.forEach((tr) => {
        const hit = !q || tr.dataset.q.includes(q);
        tr.hidden = !hit;
        if (hit) shown += 1;
      });
      const none = body.querySelector('tr.entity-tx-none');
      if (none) none.hidden = shown > 0;
      const count = body.querySelector('.entity-tx-count');
      if (count) count.textContent = q ? tf('entTxShown', { n: formatNum(shown), total: formatNum(rows.length) }) : '';
    }

    function selectedEntityIdForRole(tx, role) {
      const links = tx && tx.entity_links ? tx.entity_links : [];
      const match = links.find(l => (l.role || '').toLowerCase() === role);
      return match && match.entity_id ? String(match.entity_id) : '';
    }

    function roleSelectHtml(role, currentId, currentName) {
      const options = (entityOptions[role] || []).slice();
      // The journal's own party is always an option: saving must never drop a
      // link just because the list didn't load (or the party has another type).
      if (currentId && !options.some(o => String(o.id) === String(currentId))) {
        options.unshift({ id: currentId, name: currentName || currentId });
      }
      return `
        <option value="">${escapeHtml(t('optionNone'))}</option>
        ${options.map(o => `<option value="${escapeHtml(String(o.id))}" ${String(o.id) === String(currentId || '') ? 'selected' : ''}>${escapeHtml(o.name || '')}</option>`).join('')}
      `;
    }
    function linkedNameForRole(tx, role) {
      const links = tx && tx.entity_links ? tx.entity_links : [];
      const match = links.find(l => (l.role || '').toLowerCase() === role);
      return match ? (match.entity_name || match.name || '') : '';
    }

    function txLineRowHtml(line) {
      const l = line || {};
      return `
        <tr class="edit-tx-line-row">
          <td><input type="text" class="edit-tx-line-code" value="${escapeHtml(l.account_code || '')}" required></td>
          <td><input type="number" class="edit-tx-line-debit" min="0" step="any" value="${Number(l.debit || 0)}"></td>
          <td><input type="number" class="edit-tx-line-credit" min="0" step="any" value="${Number(l.credit || 0)}"></td>
          <td><input type="text" class="edit-tx-line-desc" value="${escapeHtml(l.line_description || '')}"></td>
          <td><button type="button" class="btn btn-secondary btn-sm edit-tx-line-remove">${escapeHtml(t('btnRemove'))}</button></td>
        </tr>
      `;
    }

    function openEntityTransactionEditor(txOrNull) {
      const body = document.getElementById('account-modal-body');
      const title = document.getElementById('account-modal-title');
      const creating = !txOrNull;
      let tx = txOrNull;
      if (creating) {
        // New journal with the current entity already linked under its role
        // and its control account on the first line, so a non-accountant
        // only has to fill the amount and the counter account.
        const ctx = currentEntityContext || {};
        const role = entityRoleForType(ctx.entityType);
        tx = {
          date: localIsoDate(new Date()),
          reference: '', description: '',
          entity_links: role ? [{ role, entity_id: ctx.entityId }] : [],
          lines: [{ account_code: ctx.controlAccount || '' }, {}],
        };
      }
      title.textContent = creating
        ? tf('entTxAddTitle', { name: (currentEntityContext || {}).entityName || '' })
        : t('entTxEditTitle');
      body.innerHTML = `
        <form id="entity-tx-edit-form">
          <div class="form-grid">
            <div>
              <label>${escapeHtml(t('labelDate'))}</label>
              <input type="date" id="edit-tx-date" value="${escapeHtml(tx.date || '')}" required>
              <span class="jalali-hint" style="font-size: 0.75rem; color: var(--text-muted);">${toJalali(tx.date)}</span>
            </div>
            <div>
              <label>${escapeHtml(t('labelReference'))}</label>
              <input type="text" id="edit-tx-reference" value="${escapeHtml(tx.reference || '')}" placeholder="${escapeHtml(t('placeholderEntityCode'))}">
            </div>
            <div style="grid-column:1 / -1;">
              <label>${escapeHtml(t('labelDescription'))}</label>
              <textarea id="edit-tx-description" rows="2">${escapeHtml(tx.description || '')}</textarea>
            </div>
            <div>
              <label>${escapeHtml(t('labelClient'))}</label>
              <select id="edit-tx-client">${roleSelectHtml('client', selectedEntityIdForRole(tx, 'client'), linkedNameForRole(tx, 'client'))}</select>
            </div>
            <div>
              <label>${escapeHtml(t('labelBank'))}</label>
              <select id="edit-tx-bank">${roleSelectHtml('bank', selectedEntityIdForRole(tx, 'bank'), linkedNameForRole(tx, 'bank'))}</select>
            </div>
            <div>
              <label>${escapeHtml(t('labelPayee'))}</label>
              <select id="edit-tx-payee">${roleSelectHtml('payee', selectedEntityIdForRole(tx, 'payee'), linkedNameForRole(tx, 'payee'))}</select>
            </div>
            <div>
              <label>${escapeHtml(t('labelSupplier'))}</label>
              <select id="edit-tx-supplier">${roleSelectHtml('supplier', selectedEntityIdForRole(tx, 'supplier'), linkedNameForRole(tx, 'supplier'))}</select>
            </div>
            <div style="grid-column:1 / -1;">
              <label>${escapeHtml(t('entTxLines'))}</label>
              <table class="detail-table" style="margin-top:0.35rem;">
                <thead><tr><th scope="col">${escapeHtml(t('tableAccountCode'))}</th><th scope="col">${escapeHtml(t('tableDebit'))}</th><th scope="col">${escapeHtml(t('tableCredit'))}</th><th scope="col">${escapeHtml(t('tableLineDescription'))}</th><th scope="col"></th></tr></thead>
                <tbody id="edit-tx-lines-body">
                  ${(tx.lines || []).map(txLineRowHtml).join('')}
                </tbody>
              </table>
              <button type="button" class="btn btn-secondary btn-sm" id="edit-tx-add-line" style="margin-top:0.45rem;">+ Add line</button>
            </div>
          </div>
          <div style="display:flex; gap:0.5rem; margin-top:0.75rem;">
            <button type="submit" class="btn btn-primary">${escapeHtml(creating ? t('entTxSaveNew') : t('entTxSaveChanges'))}</button>
            <button type="button" class="btn btn-secondary" id="entity-tx-edit-cancel">${escapeHtml(t('entTxBack'))}</button>
          </div>
        </form>
      `;
      const cancelBtn = document.getElementById('entity-tx-edit-cancel');
      if (cancelBtn && currentEntityContext) {
        cancelBtn.onclick = () => openEntityTransactions(currentEntityContext.entityId, currentEntityContext.entityName);
      }
      const addLineBtn = document.getElementById('edit-tx-add-line');
      if (addLineBtn) {
        addLineBtn.onclick = () => {
          const bodyEl = document.getElementById('edit-tx-lines-body');
          if (bodyEl) bodyEl.insertAdjacentHTML('beforeend', txLineRowHtml({}));
        };
      }
      const linesBodyEl = document.getElementById('edit-tx-lines-body');
      if (linesBodyEl) {
        linesBodyEl.onclick = (e) => {
          const rm = e.target.closest('.edit-tx-line-remove');
          if (!rm) return;
          const rows = linesBodyEl.querySelectorAll('.edit-tx-line-row');
          if (rows.length <= 2) {
            showAlert(t('msgTxnTwoLines'), true);
            return;
          }
          const tr = rm.closest('.edit-tx-line-row');
          if (tr) tr.remove();
        };
      }
      const form = document.getElementById('entity-tx-edit-form');
      if (form) {
        form.onsubmit = async (e) => {
          e.preventDefault();
          const lineRows = Array.from(document.querySelectorAll('#edit-tx-lines-body .edit-tx-line-row'));
          const lines = lineRows.map((tr) => ({
            account_code: (tr.querySelector('.edit-tx-line-code').value || '').trim(),
            debit: parseMoney(tr.querySelector('.edit-tx-line-debit').value),
            credit: parseMoney(tr.querySelector('.edit-tx-line-credit').value),
            line_description: (tr.querySelector('.edit-tx-line-desc').value || '').trim() || null,
          })).filter((l) => l.account_code);
          if (lines.length < 2) {
            showAlert(t('msgKeepTwoLines'), true);
            return;
          }
          const totalDebit = lines.reduce((s, l) => addMoney(s, l.debit || 0), 0);
          const totalCredit = lines.reduce((s, l) => addMoney(s, l.credit || 0), 0);
          if (totalDebit !== totalCredit) {
            showAlert(t('msgDebitsEqualCredits'), true);
            return;
          }
          const entity_links = [];
          const c = document.getElementById('edit-tx-client').value;
          const b = document.getElementById('edit-tx-bank').value;
          const p = document.getElementById('edit-tx-payee').value;
          const s = document.getElementById('edit-tx-supplier').value;
          if (c) entity_links.push({ role: 'client', entity_id: c });
          if (b) entity_links.push({ role: 'bank', entity_id: b });
          if (p) entity_links.push({ role: 'payee', entity_id: p });
          if (s) entity_links.push({ role: 'supplier', entity_id: s });
          const payload = {
            date: document.getElementById('edit-tx-date').value,
            reference: document.getElementById('edit-tx-reference').value.trim() || null,
            description: document.getElementById('edit-tx-description').value.trim() || null,
            lines,
            entity_links,
          };
          try {
            const res = await fetch(creating ? API + '/transactions' : API + '/transactions/' + encodeURIComponent(tx.id), {
              method: creating ? 'POST' : 'PATCH',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify(payload),
            });
            const data = await res.json().catch(() => ({}));
            if (!res.ok) {
              showAlert(data.detail || (creating ? t('entTxCreateError') : t('entTxUpdateError')), true);
              return;
            }
            showAlert(creating ? t('entTxCreated') : t('entTxUpdated'));
            if (currentEntityContext) openEntityTransactions(currentEntityContext.entityId, currentEntityContext.entityName);
            loadOwnerDashboard();
            loadLedger();
          } catch (err) {
            showAlert(t('msgConnectionError') + err.message, true);
          }
        };
      }
    }

    document.getElementById('account-modal-body').addEventListener('click', async (e) => {
      if (e.target.closest('.entity-statement-email')) {
        // this year to date, to the party's address unless you type another (roadmap §4.9)
        const ctx = currentEntityContext || {};
        let email = '';
        try {
          const r = await fetch(API + '/entities/' + encodeURIComponent(ctx.entityId));
          if (r.ok) email = ((await r.json()).email || '');
        } catch (_) { /* type it */ }
        const to = await uiPrompt({ title: t('entStatementEmail'), message: tf('entStatementEmailPrompt', { name: ctx.entityName || '' }), value: email });
        if (to === null) return;
        try {
          const res = await fetch(API + '/entities/' + encodeURIComponent(ctx.entityId) + '/statement/email', {
            method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ to: to.trim() || null }) });
          const d = await readJsonSafe(res);
          if (!res.ok) { showAlert((d && d.detail) ? d.detail : t('entStatementEmailFailed'), true); return; }
          if (d.status === 'sent') showAlert(tf('entStatementEmailSent', { to: d.to }));
          else showAlert(tf('entStatementEmailNotSent', { reason: d.error || '' }), true);
        } catch (_) { showAlert(t('entStatementEmailFailed'), true); }
        return;
      }
      if (e.target.closest('.entity-tx-add')) {
        openEntityTransactionEditor(null);
        return;
      }
      const editBtn = e.target.closest('.entity-tx-edit');
      if (editBtn) {
        const tx = entityTransactionsCache.find(x => String(x.id) === String(editBtn.dataset.txId));
        if (tx) openEntityTransactionEditor(tx);
        return;
      }
      const delBtn = e.target.closest('.entity-tx-del');
      if (!delBtn) return;
      // The opening balances entry holds every account's opening balance: it goes only with its word typed
      // (chat review 2026-11-10, scenario BU1 — one went with the plain confirm below).
      const delTx = entityTransactionsCache.find(x => String(x.id) === String(delBtn.dataset.txId));
      const opening = !!delTx && ['OPENING-BALANCES', 'MIGRATION-OPENING'].includes(String(delTx.reference || ''));
      let delUrl = API + '/transactions/' + encodeURIComponent(delBtn.dataset.txId);
      if (opening) {
        const word = t('openingDeleteWord');
        const typed = await uiPrompt({ title: t('openingDeleteTitle'), message: tf('openingDeletePrompt', { word }), value: '' });
        if (typed === null) return;
        const fold = (v) => String(v || '').trim().toLowerCase().replace(/ي/g, 'ی').replace(/ك/g, 'ک').replace(/\u200c/g, '');
        if (fold(typed) !== fold(word)) { showAlert(t('openingDeleteMismatch'), true); return; }
        delUrl += '?opening=confirm';
      } else if (!(await uiConfirm({ message: t('confirmDeleteTransaction'), confirmLabel: t('btnDelete'), danger: true }))) return;
      try {
        const res = await fetch(delUrl, { method: 'DELETE' });
        if (!res.ok) {
          const data = await res.json().catch(() => ({}));
          showAlert(data.detail || t('msgTxnDeleteError'), true);
          return;
        }
        showAlert(t('msgTxnDeleted'));
        if (currentEntityContext) openEntityTransactions(currentEntityContext.entityId, currentEntityContext.entityName);
        loadOwnerDashboard();
        loadLedger();
      } catch (err) {
        showAlert(t('msgConnectionError') + err.message, true);
      }
    });

    registerAction('export-acct-detail', (el) => _exportAcctDetail(el.dataset.format));

    // ═══════ Seasonal tax reports: TTMS + VAT return (app/services/tax_ir.py) ═══════
    let _ttmsSeasons = [];
    function _ttmsDays(n) {
      if (n < 0) return t('ttmsPassed');
      return n === 0 ? t('ttmsToday') : tf('ttmsDaysLeft', { n });
    }
    async function loadTtmsSeasons() {
      const sel = document.getElementById('ttms-season');
      if (!sel) return;
      try {
        const res = await fetch(API + '/tax/ir/seasons');
        const rows = res.ok ? await res.json() : [];
        _ttmsSeasons = Array.isArray(rows) ? rows : [];
        // Default to the season just ended: the one whose filings are due.
        const pick = _ttmsSeasons.find(s => !s.current) || _ttmsSeasons[0];
        sel.innerHTML = _ttmsSeasons.map(s => `<option value="${s.year}-${s.season}"${s === pick ? ' selected' : ''}>${escapeHtml(joinParts([s.name, s.current ? t('ttmsCurrent') : '']))} (${escapeHtml(localDigits(s.sales_count + s.purchase_count))})</option>`).join('');
        updateTtmsDownload();
        loadTtms();
      } catch (_) { sel.innerHTML = ''; }
    }
    function _ttmsPick() {
      const v = (document.getElementById('ttms-season').value || '').split('-');
      return { year: v[0], season: v[1], mo: document.getElementById('ttms-include-mo').checked };
    }
    function updateTtmsDownload() {
      const p = _ttmsPick();
      const a = document.getElementById('ttms-download');
      if (a && p.year) a.href = `${API}/tax/ir/quarterly/export?year=${encodeURIComponent(p.year)}&season=${encodeURIComponent(p.season)}&include_moadian=${p.mo}`;
    }
    async function loadTtms() {
      const p = _ttmsPick();
      if (!p.year) return;
      const sumEl = document.getElementById('ttms-summary');
      const alerts = document.getElementById('ttms-alerts');
      const tables = document.getElementById('ttms-tables');
      try {
        const qs = `year=${encodeURIComponent(p.year)}&season=${encodeURIComponent(p.season)}`;
        const [rr, vr] = await Promise.all([
          fetch(`${API}/tax/ir/quarterly?${qs}&include_moadian=${p.mo}`), fetch(`${API}/tax/ir/vat-return?${qs}`),
        ]);
        const rep = await rr.json().catch(() => ({}));
        const ret = await vr.json().catch(() => ({}));
        if (!rr.ok || !vr.ok) { sumEl.textContent = rep.detail || ret.detail || t('ttmsLoadFailed'); return; }
        const sd = rep.season;
        const money = (n) => formatMoney(n, 'IRR');
        const s = rep.totals.sales, pu = rep.totals.purchases;
        const stat = (k, v, sub) => `<div class="ai-usage-stat"><div class="k">${escapeHtml(k)}</div><div class="v" dir="ltr">${v}</div>${sub ? `<div style="font-size:0.74rem;color:var(--text-muted);margin-top:0.2rem;">${sub}</div>` : ''}</div>`;
        const sdMeta = _ttmsSeasons.find(x => String(x.year) === String(sd.year) && String(x.season) === String(sd.season)) || {};
        sumEl.innerHTML = [
          stat(t('ttmsSales'), money(s.net_base), escapeHtml(t('ttmsVat')) + ': ' + money(s.net_vat)),
          stat(t('ttmsPurchases'), money(pu.net_base), escapeHtml(t('ttmsVat')) + ': ' + money(pu.net_vat)),
          stat(ret.payable ? t('ttmsReturnPayable') : t('ttmsReturnCredit'), money(ret.payable || ret.credit_carried_forward),
               escapeHtml(t('ttmsDeadlineVat')) + ': ' + escapeHtml(sd.vat_deadline_jalali) + partSep() + escapeHtml(_ttmsDays(sdMeta.vat_days_left ?? 1))),
          stat(t('ttmsDeadlineTtms'), escapeHtml(sd.ttms_deadline_jalali), escapeHtml(_ttmsDays(sdMeta.ttms_days_left ?? 1))),
        ].join('');
        const notes = [];
        const rec = ret.reconciliation || {};
        notes.push(`<div class="tfa-note" style="${rec.matches ? 'background:color-mix(in srgb, var(--success, #16a34a) 10%, transparent);border-color:color-mix(in srgb, var(--success, #16a34a) 35%, transparent);' : ''}">${escapeHtml(rec.matches ? t('ttmsReconOk') : t('ttmsReconBad'))}</div>`);
        if (rep.excluded_moadian && rep.excluded_moadian.count) notes.push(`<div class="tfa-note">${escapeHtml(tf('ttmsExcludedMoadian', { n: rep.excluded_moadian.count }))}</div>`);
        if ((rep.other_currency || []).length) notes.push(`<div class="tfa-note">${escapeHtml(tf('ttmsOtherCurrency', { n: rep.other_currency.length }))}</div>`);
        if ((rep.incomplete || []).length) {
          notes.push(`<div class="tfa-note"><strong>${escapeHtml(tf('ttmsIncomplete', { n: rep.incomplete.length }))}</strong><ul style="margin:0.3rem 0 0;padding-inline-start:1.1rem;">${rep.incomplete.slice(0, 12).map(r => `<li>${escapeHtml(r.name)} — ${escapeHtml(joinList(r.missing_labels))}</li>`).join('')}</ul></div>`);
        }
        alerts.innerHTML = notes.join('');
        const table = (title, rows) => `<div style="flex:1 1 22rem;"><h3 style="font-size:0.9rem;margin:0.4rem 0;">${escapeHtml(title)}</h3>
          <table class="results-table" style="font-size:0.82rem;"><thead><tr><th scope="col">${escapeHtml(t('ttmsParty'))}</th><th scope="col">${escapeHtml(t('ttmsInvoices'))}</th><th scope="col">${escapeHtml(t('ttmsNet'))}</th><th scope="col">${escapeHtml(t('ttmsVat'))}</th></tr></thead>
          <tbody>${rows.length ? rows.slice(0, 15).map(r => `<tr><td>${escapeHtml(r.name)}${r.missing.length ? ' <span title="' + escapeHtml(t('ttmsMissing')) + '">⚠</span>' : ''}</td><td dir="ltr">${escapeHtml(String(r.invoice_count))}</td><td dir="ltr">${money(r.net_base)}</td><td dir="ltr">${money(r.net_vat)}</td></tr>`).join('')
            : `<tr><td colspan="4" class="empty-state">${escapeHtml(t('ttmsNoData'))}</td></tr>`}</tbody></table></div>`;
        tables.innerHTML = table(t('ttmsSales'), rep.sales || []) + table(t('ttmsPurchases'), rep.purchases || []);
      } catch (_) { sumEl.textContent = t('ttmsLoadFailed'); }
    }
    (function wireTtms() {
      const panel = document.getElementById('ttms-panel');
      if (!panel) return;
      panel.addEventListener('toggle', (e) => { if (e.target.open && !_ttmsSeasons.length) loadTtmsSeasons(); });
      document.getElementById('ttms-load').addEventListener('click', () => { updateTtmsDownload(); loadTtms(); });
      document.getElementById('ttms-season').addEventListener('change', () => { updateTtmsDownload(); loadTtms(); });
      document.getElementById('ttms-include-mo').addEventListener('change', () => { updateTtmsDownload(); loadTtms(); });
    })();

    // ═══════ UK Making Tax Digital: VAT boxes 1–9 (app/services/uk_mtd) ═══════
    let _mtdLoaded = false;
    const MTD_BOXES = ['1', '2', '3', '4', '5', '6', '7', '8', '9'];
    async function loadMtd() {
      try {
        const [sr, pr] = await Promise.all([fetch(API + '/tax/uk/settings'), fetch(API + '/tax/uk/vat/periods')]);
        const conf = await sr.json().catch(() => ({}));
        const per = await pr.json().catch(() => ({}));
        if (!sr.ok || !pr.ok) { document.getElementById('mtd-return').textContent = t('mtdLoadFailed'); return; }
        document.getElementById('mtd-vat-registered').checked = !!conf.vat_registered;
        document.getElementById('mtd-vrn').value = conf.vrn || '';
        document.getElementById('mtd-stagger').value = conf.vat_stagger || '1';
        document.getElementById('mtd-source').value = conf.income_source || 'none';
        document.getElementById('mtd-basis').value = conf.period_basis || 'standard';
        const sel = document.getElementById('mtd-period');
        const periods = per.periods || [];
        const pick = periods.find(p => !p.open) || periods[0];
        sel.innerHTML = periods.map(p => `<option value="${escapeHtml(p.end)}"${p === pick ? ' selected' : ''}>${escapeHtml(joinParts([formatDateRange(p.start, p.end), p.open ? t('mtdOpen') : '']))}</option>`).join('');
        _mtdLoaded = true;
        loadMtdReturn();
        loadMtdItsa();
      } catch (_) { document.getElementById('mtd-return').textContent = t('mtdLoadFailed'); }
    }
    async function loadMtdReturn() {
      const end = document.getElementById('mtd-period').value;
      const box = document.getElementById('mtd-return');
      const dl = document.getElementById('mtd-download');
      if (!end) { box.innerHTML = ''; return; }
      dl.href = `${API}/tax/uk/vat/return/export?period_end=${encodeURIComponent(end)}`;
      try {
        const r = await fetch(`${API}/tax/uk/vat/return?period_end=${encodeURIComponent(end)}`);
        const d = await r.json().catch(() => ({}));
        if (!r.ok) { box.textContent = (typeof d.detail === 'string' ? d.detail : t('mtdLoadFailed')); return; }
        const fmt = (n, i) => i <= 5 ? formatMoney(n, d.currency) : formatMoney(Math.trunc(n), d.currency);
        const days = (() => { const ms = new Date(d.period.deadline) - new Date(new Date().toDateString()); return Math.round(ms / 86400000); })();
        box.innerHTML = `
          <p style="font-size:0.84rem;margin:0 0 0.4rem;">${escapeHtml(joinParts([tf('mtdDue', { date: formatDisplayDate(d.period.deadline) }), days < 0 ? t('mtdPassed') : tf('mtdDaysLeft', { n: days }), d.direction === 'payable' ? t('mtdPayable') : t('mtdRepayable')]))}</p>
          <table class="results-table" style="font-size:0.84rem;max-width:44rem;"><tbody>
            ${MTD_BOXES.map(n => `<tr${n === '5' ? ' style="font-weight:700;"' : ''}><td style="width:3rem;white-space:nowrap;">${escapeHtml(t('mtdBox'))} ${escapeHtml(localDigits(n))}</td><td>${escapeHtml(t('mtdBox' + n))}</td><td dir="ltr" style="text-align:end;">${fmt(d.boxes[n], Number(n))}</td></tr>`).join('')}
          </tbody></table>
          ${(d.other_currency || []).length ? `<div class="tfa-note" style="margin-top:0.5rem;">${escapeHtml(tf('mtdOtherCurrency', { n: d.other_currency.length }))}</div>` : ''}
          <div style="font-size:0.78rem;color:var(--text-muted);margin-top:0.4rem;">${escapeHtml(t('mtdNorthernIreland'))}</div>`;
      } catch (_) { box.textContent = t('mtdLoadFailed'); }
    }
    (function wireMtd() {
      const panel = document.getElementById('mtd-panel');
      if (!panel) return;
      panel.addEventListener('toggle', (e) => { if (e.target.open && !_mtdLoaded) loadMtd(); });
      document.getElementById('mtd-period').addEventListener('change', loadMtdReturn);
      document.getElementById('mtd-save').addEventListener('click', async () => {
        const status = document.getElementById('mtd-status');
        try {
          const res = await fetch(API + '/tax/uk/settings', {
            method: 'PUT', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
              vat_registered: document.getElementById('mtd-vat-registered').checked,
              vrn: document.getElementById('mtd-vrn').value.trim(),
              vat_stagger: document.getElementById('mtd-stagger').value,
              income_source: document.getElementById('mtd-source').value,
              period_basis: document.getElementById('mtd-basis').value,
            }),
          });
          const d = await res.json().catch(() => ({}));
          if (!res.ok) { status.textContent = typeof d.detail === 'string' ? d.detail : t('aiUsageSaveFailed'); return; }
          status.textContent = t('aiUsageSaved');
          loadMtd();
        } catch (_) { status.textContent = t('aiUsageSaveFailed'); }
      });
    })();

    // ═══════ UK MTD for Income Tax (app/services/uk_mtd/itsa.py) ═══════
    // HMRC's own category names (the API field names), labelled in English —
    // the terms a UK sole trader or landlord sees on HMRC's side.
    const MTD_CAT_LABELS = {
      turnover: 'Turnover', other: 'Other business income', costOfGoods: 'Cost of goods',
      paymentsToSubcontractors: 'Payments to subcontractors (CIS)', wagesAndStaffCosts: 'Wages and staff costs',
      carVanTravelExpenses: 'Car, van and travel', premisesRunningCosts: 'Premises running costs',
      maintenanceCosts: 'Repairs and maintenance', adminCosts: 'Phone, stationery and office',
      businessEntertainmentCosts: 'Business entertainment (disallowable)', advertisingCosts: 'Advertising',
      interestOnBankOtherLoans: 'Interest on bank and other loans', financeCharges: 'Bank and finance charges',
      irrecoverableDebts: 'Irrecoverable debts', professionalFees: 'Professional fees',
      depreciation: 'Depreciation (disallowable)', otherExpenses: 'Other expenses',
      periodAmount: 'Rents', premiumsOfLeaseGrant: 'Premiums for granting a lease', reversePremiums: 'Reverse premiums',
      otherIncome: 'Other property income', rentARoomRents: 'Rent a Room rents', repairsAndMaintenance: 'Repairs and maintenance',
      financialCosts: 'Financial costs (non-residential)', costOfServices: 'Cost of services', travelCosts: 'Travel costs',
      residentialFinancialCost: 'Residential finance costs', rentARoomClaimed: 'Rent a Room relief claimed',
      excluded: 'Not part of the business',
    };
    const mtdCat = (k) => MTD_CAT_LABELS[k] || k;
    let _mtdItsa = null;
    function _mtdTaxYears() {
      const now = new Date();
      const y = (now.getMonth() > 3 || (now.getMonth() === 3 && now.getDate() >= 6)) ? now.getFullYear() : now.getFullYear() - 1;
      return [y, y - 1].map(v => `${v}-${String(v + 1).slice(-2)}`);
    }
    async function loadMtdItsa() {
      const box = document.getElementById('mtd-itsa');
      const src = document.getElementById('mtd-source').value;
      const yearSel = document.getElementById('mtd-itsa-year');
      if (!yearSel.options.length) yearSel.innerHTML = _mtdTaxYears().map(v => `<option value="${v}">${escapeHtml(localDigits(v))}</option>`).join('');
      document.getElementById('mtd-itsa-body').style.display = 'none';
      if (src === 'none') { box.innerHTML = `<p class="empty-state" style="padding:0.3rem;">${escapeHtml(t('mtdChooseSource'))}</p>`; document.getElementById('mtd-itsa-mandation').innerHTML = ''; return; }
      try {
        const qr = await fetch(`${API}/tax/uk/itsa/quarters?tax_year=${encodeURIComponent(yearSel.value)}`);
        const qd = await qr.json().catch(() => ({}));
        if (!qr.ok) { box.textContent = qd.detail || t('mtdLoadFailed'); return; }
        const qSel = document.getElementById('mtd-itsa-quarter');
        const keep = qSel.value;
        const pick = (qd.quarters.find(q => !q.open && q.days_left >= 0) || qd.quarters.find(q => q.open) || qd.quarters[0]).quarter;
        qSel.innerHTML = qd.quarters.map(q => `<option value="${q.quarter}">${escapeHtml(joinParts(['Q' + localDigits(q.quarter), formatDateRange(q.start, q.end), tf('mtdDue', { date: formatDisplayDate(q.deadline) })]))}</option>`).join('');
        qSel.value = keep && qd.quarters.some(q => String(q.quarter) === keep) ? keep : String(pick);
        const m = qd.mandation;
        document.getElementById('mtd-itsa-mandation').innerHTML = m ? `<div class="tfa-note">${escapeHtml(m.required
          ? tf('mtdMandated', { year: m.tax_year, income: formatMoney(m.qualifying_income, 'GBP'), base: m.based_on, threshold: formatMoney(m.threshold, 'GBP') })
          : tf('mtdNotMandated', { year: m.tax_year, income: formatMoney(m.qualifying_income, 'GBP'), base: m.based_on, threshold: formatMoney(m.threshold || 0, 'GBP') }))}</div>` : '';
        const ur = await fetch(`${API}/tax/uk/itsa/update?tax_year=${encodeURIComponent(yearSel.value)}&quarter=${qSel.value}`);
        const up = await ur.json().catch(() => ({}));
        if (!ur.ok) { box.textContent = typeof up.detail === 'string' ? up.detail : t('mtdLoadFailed'); return; }
        _mtdItsa = up;
        document.getElementById('mtd-itsa-download').href = `${API}/tax/uk/itsa/update/export?tax_year=${encodeURIComponent(yearSel.value)}&quarter=${qSel.value}`;
        const money = (n) => formatMoney(n, up.currency);
        const rows = (list) => list.filter(l => l.quarter || l.year_to_date).map(l => `<tr><td>${escapeHtml(mtdCat(l.category))} <code style="font-size:0.72rem;color:var(--text-muted);">${escapeHtml(l.category)}</code></td><td dir="ltr" style="text-align:end;">${money(l.quarter)}</td><td dir="ltr" style="text-align:end;">${money(l.year_to_date)}</td></tr>`).join('');
        box.innerHTML = `
          <table class="results-table" style="font-size:0.83rem;max-width:46rem;">
            <thead><tr><th scope="col"></th><th scope="col">${escapeHtml(t('mtdThisQuarter'))}</th><th scope="col">${escapeHtml(t('mtdYearToDate'))}</th></tr></thead>
            <tbody>
              <tr><th colspan="3" style="text-align:start;">${escapeHtml(t('mtdIncome'))}</th></tr>${rows(up.income) || `<tr><td colspan="3" class="empty-state">—</td></tr>`}
              <tr><th colspan="3" style="text-align:start;">${escapeHtml(t('mtdExpenses'))}</th></tr>${rows(up.expenses) || `<tr><td colspan="3" class="empty-state">—</td></tr>`}
              <tr style="font-weight:700;"><td>${escapeHtml(t('mtdProfit'))}</td><td dir="ltr" style="text-align:end;">${money(up.totals.quarter.profit)}</td><td dir="ltr" style="text-align:end;">${money(up.totals.year_to_date.profit)}</td></tr>
            </tbody></table>
          ${(up.unmapped || []).length ? `<div class="tfa-note" style="margin-top:0.4rem;">${escapeHtml(tf('mtdUnmapped', { n: up.unmapped.length }))}</div>` : ''}
          ${up.consolidated_allowed ? `<div style="font-size:0.78rem;color:var(--text-muted);margin-top:0.3rem;">${escapeHtml(t('mtdConsolidatedAllowed'))}</div>` : ''}
          <ul style="font-size:0.78rem;color:var(--text-muted);margin:0.4rem 0 0;padding-inline-start:1.1rem;">${(up.notes || []).map(n => `<li>${escapeHtml(n)}</li>`).join('')}</ul>`;
      } catch (_) { box.textContent = t('mtdLoadFailed'); }
    }
    async function loadMtdMapping() {
      const wrap = document.getElementById('mtd-mapping-table');
      try {
        const r = await fetch(API + '/tax/uk/itsa/categories');
        const d = await r.json().catch(() => ({}));
        if (!r.ok || !(d.accounts || []).length) { wrap.innerHTML = `<p class="empty-state" style="padding:0.3rem;">${escapeHtml(t('mtdChooseSource'))}</p>`; return; }
        const cat = d.catalogue[d.source];
        const choices = [...cat.income, ...cat.expenses, d.excluded];
        wrap.innerHTML = `<table class="results-table" style="font-size:0.8rem;"><thead><tr><th scope="col">${escapeHtml(t('tableCode'))}</th><th scope="col">${escapeHtml(t('mtdAccount'))}</th><th scope="col">${escapeHtml(t('mtdCategory'))}</th></tr></thead><tbody>
          ${d.accounts.map(a => `<tr><td dir="ltr">${escapeHtml(localCode(a.code))}</td><td>${escapeHtml(a.name)}</td><td>
            <select class="mtd-map" data-code="${escapeHtml(a.code)}" style="font-size:0.8rem;">
              <option value="">${escapeHtml(t('mtdDefault'))}: ${escapeHtml(mtdCat(a.default || '—'))}</option>
              ${choices.map(c => `<option value="${escapeHtml(c)}"${a.override === c ? ' selected' : ''}>${escapeHtml(mtdCat(c))}</option>`).join('')}
            </select></td></tr>`).join('')}</tbody></table>`;
      } catch (_) { wrap.textContent = t('mtdLoadFailed'); }
    }
    (function wireMtdItsa() {
      if (!document.getElementById('mtd-panel')) return;
      ['mtd-itsa-year', 'mtd-itsa-quarter'].forEach(id => document.getElementById(id).addEventListener('change', loadMtdItsa));
      document.getElementById('mtd-itsa-json').addEventListener('click', () => {
        const pre = document.getElementById('mtd-itsa-body');
        if (!_mtdItsa) return;
        pre.textContent = JSON.stringify(_mtdItsa.hmrc_body, null, 2);
        pre.style.display = pre.style.display === 'none' ? '' : 'none';
      });
      document.getElementById('mtd-mapping').addEventListener('toggle', (e) => { if (e.target.open) loadMtdMapping(); });
      document.getElementById('mtd-mapping-save').addEventListener('click', async () => {
        const overrides = {};
        document.querySelectorAll('#mtd-mapping-table .mtd-map').forEach(s => { if (s.value) overrides[s.dataset.code] = s.value; });
        const res = await fetch(API + '/tax/uk/settings', { method: 'PUT', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ category_overrides: overrides }) }).catch(() => null);
        const d = res ? await res.json().catch(() => ({})) : {};
        showAlert(res && res.ok ? t('aiUsageSaved') : (typeof d.detail === 'string' ? d.detail : t('aiUsageSaveFailed')), !(res && res.ok));
        if (res && res.ok) loadMtdItsa();
      });
    })();
