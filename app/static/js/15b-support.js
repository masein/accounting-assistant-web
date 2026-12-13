    // ═══════ Support: a chat with the support desk (scenarios DA1–DA8) ═══════
    // The desk is Claude in the owner's Nightshift support desk, on the owner's Mac: it fetches the waiting
    // messages, answers, and the night shift fixes what it reports. The server only keeps the conversation.
    // Each message carries what the page knew: the page, the app's version, the language and the last failed
    // requests with their ids (window.__recentErrors, 01-core.js), so the desk finds them in the server's log.
    (function supportDesk() {
      const btn = document.getElementById('support-btn');
      const panel = document.getElementById('support-panel');
      if (!btn || !panel) return;
      const list = document.getElementById('support-list');
      const form = document.getElementById('support-form');
      const input = document.getElementById('support-input');
      const send = document.getElementById('support-send');
      const fileInput = document.getElementById('support-file');
      const files = document.getElementById('support-files');
      const statusEl = document.getElementById('support-status');
      const badge = document.getElementById('support-badge');
      const backdrop = document.getElementById('support-backdrop');
      let isOpen = false, after = null, attached = [], timer = null, sending = false;

      function appVersion() {
        const s = document.querySelector('script[src*="01-core.js"]');
        const m = s && /[?&]v=([^&]+)/.exec(s.getAttribute('src') || '');
        return m ? m[1] : '';
      }
      function context() {
        const page = document.querySelector('[data-page].active-page');
        return {
          page: (page && page.dataset.page) || (location.hash || '').replace('#', ''),
          app_version: appVersion(),
          language: typeof currentLanguage === 'string' ? currentLanguage : '',
          user_agent: navigator.userAgent,
          screen: `${window.innerWidth}x${window.innerHeight}`,
          platform: 'web',
          errors: (window.__recentErrors || []).slice(-10),
        };
      }
      function setBadge(n) {
        badge.style.display = n ? 'block' : 'none';
        badge.textContent = n > 9 ? '9+' : String(n || '');
      }
      function setOnline(online) {
        statusEl.textContent = t(online ? 'supportOnline' : 'supportOffline');
        statusEl.classList.toggle('is-online', !!online);
      }
      function when(iso) {
        if (!iso) return '';
        const d = new Date(iso);
        const hm = `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`;
        const day = typeof formatDisplayDate === 'function' ? formatDisplayDate(iso.slice(0, 10)) : iso.slice(0, 10);
        return typeof localDigits === 'function' ? localDigits(`${day} ${hm}`) : `${day} ${hm}`;
      }
      function intro() {
        if (list.querySelector('.support-msg')) return;
        list.innerHTML = '';
        const p = document.createElement('p');
        p.className = 'support-intro';
        p.textContent = t('supportIntro');
        list.appendChild(p);
      }
      function bubble(m) {
        const row = document.createElement('div');
        row.className = 'support-msg ' + (m.author === 'desk' ? 'from-desk' : 'from-me');
        row.dataset.id = m.id;
        const who = document.createElement('div');
        who.className = 'support-who';
        who.textContent = m.author === 'desk' ? t('supportTitle') : t('supportYou');
        const body = document.createElement('div');
        body.className = 'support-bubble';
        body.dir = 'auto';
        body.textContent = m.text || '';
        if ((m.attachments || []).length) {
          const a = document.createElement('div');
          a.className = 'support-att';
          a.textContent = '📎 ' + tf('supportAttached', { n: localDigits(String(m.attachments.length)) });
          body.appendChild(a);
        }
        const at = document.createElement('div');
        at.className = 'support-when';
        at.textContent = when(m.at);
        row.append(who, body, at);
        return row;
      }
      async function load(full) {
        const res = await fetch(API + '/support' + (!full && after ? '?after=' + encodeURIComponent(after) : ''))
          .catch(() => null);
        if (!res || !res.ok) return;
        const data = await res.json();
        setOnline(data.desk && data.desk.online);
        if (full) list.innerHTML = '';
        const msgs = data.messages || [];
        if (msgs.length) {
          const intro = list.querySelector('.support-intro');
          if (intro) intro.remove();
        }
        msgs.forEach((m) => {
          if (!list.querySelector(`.support-msg[data-id="${CSS.escape(m.id)}"]`)) list.appendChild(bubble(m));
          after = m.at || after;
        });
        if (!list.querySelector('.support-msg')) intro();
        if (msgs.length) list.scrollTop = list.scrollHeight;
        if (isOpen && data.unread) {
          await fetch(API + '/support/seen', { method: 'POST' }).catch(() => {});
          setBadge(0);
          if (typeof notifyRefresh === 'function') notifyRefresh();
        } else {
          setBadge(isOpen ? 0 : data.unread);
        }
      }
      function drawFiles() {
        files.innerHTML = '';
        attached.forEach((f, i) => {
          const chip = document.createElement('span');
          chip.className = 'chip';
          chip.textContent = '📎 ' + f.file_name;
          const x = document.createElement('button');
          x.type = 'button';
          x.className = 'support-file-x';
          x.textContent = '×';
          x.setAttribute('aria-label', t('btnDelete'));
          x.addEventListener('click', () => { attached.splice(i, 1); drawFiles(); });
          chip.appendChild(x);
          files.appendChild(chip);
        });
      }
      function schedule() {
        clearInterval(timer);
        timer = setInterval(() => load(false), isOpen ? 5000 : 60000);
      }
      function openPanel() {
        isOpen = true;
        panel.style.display = 'flex';
        if (backdrop) backdrop.classList.add('show');
        btn.setAttribute('aria-expanded', 'true');
        after = null;
        load(true);
        schedule();
        setTimeout(() => input.focus(), 0);
      }
      function closePanel() {
        isOpen = false;
        panel.style.display = 'none';
        if (backdrop) backdrop.classList.remove('show');
        btn.setAttribute('aria-expanded', 'false');
        schedule();
      }
      window.openSupport = openPanel;

      btn.addEventListener('click', () => (isOpen ? closePanel() : openPanel()));
      document.getElementById('support-close').addEventListener('click', closePanel);
      if (backdrop) backdrop.addEventListener('click', closePanel);
      document.getElementById('support-attach').addEventListener('click', () => fileInput.click());
      // what the desk takes (the server's _SUPPORT_TYPES, app/api/support.py): pictures and PDFs, said in the hint
      const TYPES = ['image/png', 'image/jpeg', 'image/webp', 'application/pdf'];
      async function attachFile(f) {
        if (!f) return;
        if (!TYPES.includes(f.type) && !/\.(png|jpe?g|webp|pdf)$/i.test(f.name || '')) { showAlert(t('supportFormats'), true); return; }
        if (f.size > 20 * 1024 * 1024) { showAlert(t('supportTooLarge'), true); return; }
        const fd = new FormData();
        fd.append('file', f, f.name);
        const res = await fetch(API + '/support/attachments', { method: 'POST', body: fd }).catch(() => null);
        const body = res ? await readJsonSafe(res) : {};
        if (!res || !res.ok) { showAlert((body && typeof body.detail === 'string' && body.detail) || t('supportFailed'), true); return; }
        attached.push(body);
        drawFiles();
      }
      fileInput.addEventListener('change', async () => {
        const f = fileInput.files && fileInput.files[0];
        fileInput.value = '';
        await attachFile(f);
      });
      // a file dropped on the panel is attached the same way (as in the AI chat, 15-ai-chat.js)
      ['dragenter', 'dragover'].forEach((n) => panel.addEventListener(n, (e) => {
        if (!e.dataTransfer || !Array.from(e.dataTransfer.types || []).includes('Files')) return;
        e.preventDefault();  // without it the browser opens the file instead of dropping it here
        e.dataTransfer.dropEffect = 'copy';
      }));
      panel.addEventListener('drop', async (e) => {
        const dropped = Array.from((e.dataTransfer && e.dataTransfer.files) || []);
        if (!dropped.length) return;
        e.preventDefault();
        e.stopPropagation();
        for (const f of dropped) await attachFile(f);
      });
      // a screenshot pasted into the box is attached the same way
      input.addEventListener('paste', (e) => {
        const item = Array.from((e.clipboardData && e.clipboardData.items) || []).find((i) => i.type.startsWith('image/'));
        if (!item) return;
        e.preventDefault();
        const f = item.getAsFile();
        if (!f) return;
        const dt = new DataTransfer();
        dt.items.add(new File([f], 'screenshot.png', { type: f.type }));
        fileInput.files = dt.files;
        fileInput.dispatchEvent(new Event('change'));
      });
      input.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); form.requestSubmit(); }
      });
      form.addEventListener('submit', async (e) => {
        e.preventDefault();
        const text = input.value.trim();
        if ((!text && !attached.length) || sending) return;
        sending = true;
        send.disabled = true;
        try {
          const res = await fetch(API + '/support/messages', {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ text, attachment_ids: attached.map((a) => a.id), context: context() }),
          });
          const body = await readJsonSafe(res);
          if (!res.ok) { showAlert((body && typeof body.detail === 'string' && body.detail) || t('supportFailed'), true); return; }
          input.value = '';
          attached = [];
          drawFiles();
          await load(false);
        } catch (_) {
          showAlert(t('supportFailed'), true);
        } finally {
          sending = false;
          send.disabled = false;
          input.focus();
        }
      });
      // the badge: once now, then every minute (every five seconds while the panel is open)
      load(false);
      schedule();
    })();

    // Platform admin: the support desk's key (Settings → Support desk). The desk is Nightshift on the owner's Mac;
    // the key is shown once and the server keeps only its hash (DA7).
    window.loadSupportDeskCard = async function loadSupportDeskCard() {
      const card = document.getElementById('support-desk-card');
      if (!card) return;
      const res = await fetch(API + '/admin/support-desk').catch(() => null);
      if (!res || !res.ok) { card.style.display = 'none'; return; }
      const d = await res.json();
      card.style.display = '';
      const state = document.getElementById('support-desk-state');
      state.textContent = !d.connected ? t('supportDeskNone')
        : tf(d.online ? 'supportDeskOnline' : 'supportDeskAway',
             { seen: d.seen_at && typeof formatDisplayDateTime === 'function' ? formatDisplayDateTime(d.seen_at) : '—' });
      document.getElementById('support-desk-off').style.display = d.connected ? '' : 'none';
    };
    (function wireSupportDeskCard() {
      const make = document.getElementById('support-desk-key');
      const off = document.getElementById('support-desk-off');
      if (!make || !off) return;
      make.addEventListener('click', async () => {
        if (!(await uiConfirm({ message: t('supportDeskNewKeyConfirm'), confirmLabel: t('supportDeskNewKey') }))) return;
        make.disabled = true;
        try {
          const r = await fetch(API + '/admin/support-desk/key', { method: 'POST' });
          const out = await r.json().catch(() => ({}));
          if (!r.ok || !out.desk_key) { showAlert(t('supportFailed'), true); return; }
          await uiPrompt({ title: t('supportDeskKeyTitle'), message: t('supportDeskKeyNote'), value: out.desk_key,
                           confirmLabel: t('btnClose') });
          window.loadSupportDeskCard();
        } finally { make.disabled = false; }
      });
      off.addEventListener('click', async () => {
        if (!(await uiConfirm({ message: t('supportDeskOffConfirm'), confirmLabel: t('supportDeskOff'), danger: true }))) return;
        await fetch(API + '/admin/support-desk', { method: 'DELETE' });
        window.loadSupportDeskCard();
      });
    })();
