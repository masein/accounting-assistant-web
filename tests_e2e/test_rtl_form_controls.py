"""The bell's reminder form and the support drawer's message box in Persian and Arabic (#58): Add (افزودن) was
50 px tall beside a 38 px repeat list and stretched across its 145 px column, away from the text; Send (ارسال)
was 26–32 px, the clip 38 px, both at the foot of a taller message box. Each form's controls are now one height,
on one line, at one gap. English and Spanish are left as they were."""
from __future__ import annotations

from tests_e2e.conftest import BASE_URL, PageWatch, _flow_states, _log_in, switch_language, wait_until

USER = "e2e_rtlforms"
BOX = """(ids) => ids.map(id => { const e = document.getElementById(id);
  const r = (e.closest('.jdate') || e).getBoundingClientRect();
  return { left: r.left, right: r.right, top: r.top, width: r.width, height: r.height }; })"""


def _page(browser, width):
    if USER not in _flow_states:
        _flow_states[USER] = _log_in(browser, USER)
    ctx = browser.new_context(storage_state=_flow_states[USER], viewport={"width": width, "height": 900})
    page = ctx.new_page()
    watch = PageWatch(page)
    page.goto(f"{BASE_URL}/")
    page.wait_for_load_state("networkidle")
    return ctx, page, watch


def _near(a, b, tol=1.0):
    return abs(a - b) <= tol


def _reminder_form(page):
    page.click("#notify-bell-btn")
    wait_until(page, "() => getComputedStyle(document.getElementById('notify-pop')).display === 'block'")
    title, date, repeat, add = page.evaluate(BOX, ["rem-new-title", "rem-new-date", "rem-new-repeat", "rem-new-add"])
    page.click("#notify-bell-btn")                                        # closes
    return title, date, repeat, add


def _support_form(page):
    page.click("#support-btn")
    wait_until(page, "() => document.getElementById('support-form').offsetParent !== null")
    attach, box, send = page.evaluate(BOX, ["support-attach", "support-input", "support-send"])
    page.click("#support-close")
    return attach, box, send


def _rtl_layout_holds(page):
    title, date, repeat, add = _reminder_form(page)
    # one height for every control, two rows on one grid
    assert all(_near(c["height"], repeat["height"]) for c in (title, date, add)), (title, date, repeat, add)
    assert _near(title["top"], date["top"]) and _near(repeat["top"], add["top"]), (title, date, repeat, add)
    assert _near(title["right"], repeat["right"]) and _near(title["left"], repeat["left"]), (title, repeat)
    # Add is as wide as its label, next to the repeat list at the grid's gap (not across the date's column)
    assert add["width"] < date["width"] * 0.6, (add, date)
    assert _near(repeat["left"] - add["right"], title["left"] - date["right"]), (title, date, repeat, add)
    assert add["right"] > date["left"] + date["width"] / 2                 # on the repeat list's side

    attach, box, send = _support_form(page)
    # the clip, the box and Send: one height, one line, one gap (the clip at the start, Send at the end)
    assert _near(attach["height"], box["height"]) and _near(send["height"], box["height"]), (attach, box, send)
    assert _near(attach["top"], box["top"]) and _near(send["top"], box["top"]), (attach, box, send)
    gap_attach, gap_send = attach["left"] - box["right"], box["left"] - send["right"]
    assert 0 < gap_attach <= 12 and _near(gap_attach, gap_send), (attach, box, send)


def test_reminder_and_support_controls_line_up_in_persian_and_arabic(browser):
    for width in (1280, 390):
        ctx, page, watch = _page(browser, width)
        try:
            for lang in ("fa", "ar"):
                switch_language(page, lang)
                assert page.evaluate("() => document.documentElement.dir") == "rtl"
                _rtl_layout_holds(page)
            assert page.evaluate("() => document.documentElement.scrollWidth - window.innerWidth") <= 0
            assert watch.problems() == [], watch.problems()
        finally:
            switch_language(page, "en")
            ctx.close()


def test_english_and_spanish_forms_are_left_as_they_were(browser):
    ctx, page, watch = _page(browser, 1280)
    try:
        for lang in ("en", "es"):
            switch_language(page, lang)
            assert page.evaluate("() => document.documentElement.dir") == "ltr"
            _title, date, _repeat, add = _reminder_form(page)
            assert _near(add["width"], date["width"]), (add, date)          # Add still fills the date's column
            attach, _box, send = _support_form(page)
            assert _near(attach["height"], 38), attach                     # the clip keeps its 38 px square
            assert send["height"] < attach["height"], (send, attach)       # Send keeps its small size
        assert watch.problems() == [], watch.problems()
    finally:
        switch_language(page, "en")
        ctx.close()
