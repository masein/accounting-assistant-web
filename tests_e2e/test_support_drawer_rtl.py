"""The support drawer in a right-to-left page (feature #57, the owner, 2026-11-30).

In fa the drawer opened at the page's inline end (the left, next to the support button: the mirror of en) but its
shadow was drawn towards the left, off the screen, so its inner edge stood hard against the page: a grey strip of
the page's background and words cut in half beside it, and no backdrop. In fa and ar the drawer keeps the side of
its button, now with its shadow towards the page and a backdrop that covers the page evenly and closes the drawer
when tapped; its close button, box, attach and send sit mirrored. en and es stay as they were."""
from __future__ import annotations

import os
import re

import pytest

from tests_e2e.conftest import ARTIFACTS, switch_language, wait_until

GEOMETRY = """() => {
  const r = (id) => { const e = document.getElementById(id); if (!e) return null;
    const b = e.getBoundingClientRect(); return b.width && b.height ? { l: b.left, r: b.right, t: b.top, b: b.bottom } : null; };
  const panel = document.getElementById('support-panel');
  const back = document.getElementById('support-backdrop');
  const bs = back ? getComputedStyle(back) : null;
  return {
    dir: document.documentElement.dir, vw: document.documentElement.clientWidth, vh: window.innerHeight,
    panelShown: getComputedStyle(panel).display !== 'none', panelZ: Number(getComputedStyle(panel).zIndex),
    shadow: getComputedStyle(panel).boxShadow,
    panel: r('support-panel'), btn: r('support-btn'), title: r('support-panel-title'), close: r('support-close'),
    attach: r('support-attach'), input: r('support-input'), send: r('support-send'),
    back: back && bs.display !== 'none' && bs.visibility !== 'hidden' ? r('support-backdrop') : null,
    backBg: bs && bs.backgroundColor, backZ: bs && Number(bs.zIndex),
  };
}"""


def _shadow_x(shadow: str) -> float:
    """The horizontal offset of the computed box-shadow ("rgba(0, 0, 0, 0.18) 4px 0px 24px 0px")."""
    m = re.search(r"\)\s+(-?[\d.]+)px", shadow) or re.search(r"^(-?[\d.]+)px", shadow)
    assert m, shadow
    return float(m.group(1))


@pytest.mark.parametrize("lang", ["fa", "ar", "en", "es"])
def test_support_drawer_follows_the_page_direction(flow_page, lang):
    page, watch = flow_page("e2e_support")
    rtl = lang in ("fa", "ar")
    try:
        switch_language(page, lang)
        page.click("#support-btn")
        wait_until(page, "() => getComputedStyle(document.getElementById('support-panel')).display !== 'none'")
        g = page.evaluate(GEOMETRY)
        assert g["dir"] == ("rtl" if rtl else "ltr"), g
        p, vw = g["panel"], g["vw"]
        # the drawer opens at the page's inline end, the side of the button that opens it
        if rtl:
            assert abs(p["l"]) <= 1 and p["r"] < vw, g
            assert g["btn"]["l"] < vw / 2, g
        else:
            assert abs(p["r"] - vw) <= 1 and p["l"] > 0, g
            assert g["btn"]["r"] > vw / 2, g
        assert abs(p["t"]) <= 1 and abs(p["b"] - g["vh"]) <= 1, g
        # its shadow falls on the page, not off the screen (the hard edge and the grey strip in fa)
        assert (_shadow_x(g["shadow"]) > 0) == rtl, g["shadow"]
        if rtl:
            # a backdrop covers the whole page evenly, under the drawer
            b = g["back"]
            assert b, g
            assert abs(b["l"]) <= 1 and abs(b["t"]) <= 1 and abs(b["r"] - vw) <= 1 and abs(b["b"] - g["vh"]) <= 1, g
            assert g["backBg"] not in ("rgba(0, 0, 0, 0)", "transparent") and g["backZ"] < g["panelZ"], g
            assert g["backZ"] > 150, g  # above the top bar and the phone's sidebar overlay
        else:
            assert g["back"] is None, g  # en and es: unchanged, no backdrop
        # close button at the head's inline end, opposite the title; compose row mirrored: attach, box, send
        c, t, a, i, s = g["close"], g["title"], g["attach"], g["input"], g["send"]
        for box in (c, a, i, s):
            assert p["l"] - 1 <= box["l"] and box["r"] <= p["r"] + 1, (box, g)
        if rtl:
            assert c["r"] < t["l"] and a["l"] > i["r"] - 1 and s["r"] < i["l"] + 1, g
        else:
            assert c["l"] > t["r"] and a["r"] < i["l"] + 1 and s["l"] > i["r"] - 1, g
        assert abs(s["b"] - i["b"]) <= 2, g  # the send button sits on the box's baseline
        if rtl:
            # tapping the backdrop (beside the drawer) closes it, and the backdrop goes with it
            page.mouse.click(vw - 40, g["vh"] / 2)
            wait_until(page, "() => getComputedStyle(document.getElementById('support-panel')).display === 'none'")
            assert page.evaluate(GEOMETRY)["back"] is None
            assert page.get_attribute("#support-btn", "aria-expanded") == "false"
        else:
            page.click("#support-close")
            wait_until(page, "() => getComputedStyle(document.getElementById('support-panel')).display === 'none'")
        assert watch.problems() == [], watch.problems()
    except Exception:
        os.makedirs(ARTIFACTS, exist_ok=True)
        page.screenshot(path=os.path.join(ARTIFACTS, f"support-drawer-{lang}.png"))
        raise
    finally:
        page.evaluate("""() => { const s = document.getElementById('topbar-language'); s.value = 'en';
            s.dispatchEvent(new Event('change', { bubbles: true })); }""")
