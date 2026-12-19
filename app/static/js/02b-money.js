// One money formatter for every screen (#143), as Python fmt_amount: currency places (OMR 3), Latin digits in en/ar, Persian
// with «٬» «٫» in fa, a leading minus isolated in ar/fa («⁦-9,392.00⁩»; fa's true minus «⁦−۹٬۳۹۲⁩»), «—» for no amount.
(function (root) {
  'use strict';
  // ISO 4217 minor units where they aren't 2, as app/core/money.py _EXPONENTS (a test keeps the two equal).
  const EXPONENTS = {
    IRR: 0, IRT: 0, JPY: 0, KRW: 0, VND: 0, CLP: 0, ISK: 0, PYG: 0, UGX: 0,
    XAF: 0, XOF: 0, XPF: 0, BIF: 0, DJF: 0, GNF: 0, KMF: 0, RWF: 0, VUV: 0,
    BHD: 3, IQD: 3, JOD: 3, KWD: 3, LYD: 3, OMR: 3, TND: 3,
  };
  // The one setting for how a currency shows, as Python CURRENCY_SYMBOL: LEADING before (£12.50), others after (12.962 OMR).
  const SYMBOLS = { IRR: 'ریال', IRT: 'تومان', USD: '$', EUR: '€', GBP: '£', AED: 'AED', TRY: '₺' };
  const LEADING = ['$', '€', '£', '¥'];
  const FA_DIGITS = '۰۱۲۳۴۵۶۷۸۹';
  const DECIMAL = /^[-+]?(\d+\.?\d*|\.\d+)(e[-+]?\d+)?$/i;

  function code(ccy) { return String(ccy || '').trim().toUpperCase(); }
  function places(ccy) { const c = code(ccy); return c in EXPONENTS ? EXPONENTS[c] : 2; }
  function symbolFor(ccy) { const c = code(ccy); return SYMBOLS[c] || c; }
  function symbolLeads(ccy) { return LEADING.indexOf(symbolFor(ccy)) >= 0; }

  // Unsigned decimal text half-up to ``max`` places, zeros dropped down to ``min``, grouped: «1,290.531». On the digits,
  // not a float or Intl's format(string) (exact only from Safari 15.4), so 2.675 is 2.68 everywhere, as on the server.
  function roundText(text, max, min) {
    let t = text.replace(/^[-+]/, '');
    let exp = 0;
    const e = t.search(/e/i);
    if (e >= 0) { exp = parseInt(t.slice(e + 1), 10); t = t.slice(0, e); }
    let digits = t.replace('.', '');
    let point = (t.indexOf('.') < 0 ? t.length : t.indexOf('.')) + exp;
    if (point < 0) { digits = '0'.repeat(-point) + digits; point = 0; }
    digits += '0'.repeat(Math.max(0, point + max - digits.length));
    const kept = digits.slice(0, point + max).split('');
    if (digits.charAt(point + max) >= '5') {
      let i = kept.length - 1;
      while (i >= 0 && kept[i] === '9') kept[i--] = '0';
      if (i >= 0) kept[i] = String(Number(kept[i]) + 1); else { kept.unshift('1'); point += 1; }
    }
    let frac = kept.slice(point).join('');
    while (frac.length > min && frac.endsWith('0')) frac = frac.slice(0, -1);
    const whole = kept.slice(0, point).join('').replace(/^0+(?=\d)/, '') || '0';
    return whole.replace(/\B(?=(\d{3})+(?!\d))/g, ',') + (frac ? '.' + frac : '');
  }

  // opts: {symbol: true | '£', sign: 'always', sentinel: -1 (shown as «—»), maxPlaces: 4 (a unit price's extra places)}
  function formatMoney(amount, ccy, locale, opts) {
    const o = opts || {};
    if (amount == null || amount === '' || typeof amount === 'boolean') return '—';
    if (o.sentinel != null && Number(amount) === Number(o.sentinel)) return '—';
    // exact decimal text: a number by its shortest form (as Python's repr), text as written
    const text = typeof amount === 'string' && DECIMAL.test(amount.trim()) ? amount.trim() : String(Number(amount));
    if (!DECIMAL.test(text)) return '—';
    const p = places(ccy);
    let s = roundText(text, Math.max(p, o.maxPlaces == null ? p : Math.min(20, o.maxPlaces)), p);
    const zero = !/[1-9]/.test(s);
    const l = String(locale || 'en').slice(0, 2).toLowerCase();
    const persian = l === 'fa' || l === 'ir';
    const rtl = persian || l === 'ar';
    if (persian) s = s.replace(/[0-9.,]/g, (ch) => (ch === ',' ? '٬' : ch === '.' ? '٫' : FA_DIGITS[ch]));
    const sym = o.symbol === true ? symbolFor(ccy) : (o.symbol || '');
    const leads = LEADING.indexOf(sym) >= 0;
    if (leads) s = sym + s;
    const sign = text.charAt(0) === '-' && !zero ? (persian ? '−' : '-') : (o.sign === 'always' && !zero ? '+' : '');
    if (sign) s = rtl ? '⁦' + sign + s + '⁩' : sign + s;
    return sym && !leads ? s + ' ' + sym : s;
  }

  const api = { formatMoney, places, symbolFor, symbolLeads, EXPONENTS, SYMBOLS };
  root.MoneyFmt = api;
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
})(typeof window !== 'undefined' ? window : globalThis);
