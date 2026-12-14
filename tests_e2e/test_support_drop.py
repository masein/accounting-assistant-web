"""Support panel: a picture dropped on it is attached like the paperclip's (#134)."""
from __future__ import annotations

from tests_e2e.conftest import wait_until

DROP = """() => {
  const png = Uint8Array.from(atob('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=='), (c) => c.charCodeAt(0));
  const dt = new DataTransfer();
  dt.items.add(new File([png], 'shot.png', { type: 'image/png' }));
  const t = document.getElementById('support-list');
  const out = {};
  for (const n of ['dragenter', 'dragover', 'drop']) {
    out[n] = !t.dispatchEvent(new DragEvent(n, { dataTransfer: dt, bubbles: true, cancelable: true }));
  }
  return out;
}"""


def test_a_picture_dropped_on_the_support_panel_is_attached(flow_page):
    page, watch = flow_page("e2e_support")
    page.click("#support-btn")
    wait_until(page, "() => getComputedStyle(document.getElementById('support-panel')).display !== 'none'")
    handled = page.evaluate(DROP)
    assert handled == {"dragenter": True, "dragover": True, "drop": True}, handled  # the browser won't open it
    wait_until(page, "() => document.getElementById('support-files').children.length === 1")
    assert "shot.png" in page.inner_text("#support-files")
    assert watch.problems() == [], watch.problems()
    page.click("#support-files .support-file-x")
    page.click("#support-close")
