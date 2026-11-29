import re
from pathlib import Path

import pytest

from ipad_hub.chrome_bridge import DEFAULT_VIEWPORT, clamp_viewport
from ipad_hub.config import HubConfig
from ipad_hub.pages import pull_bar
from ipad_hub.server import create_https_hub_app
from ipad_hub.signaling import create_public_call_app

HUB_CSS = Path("src/ipad_hub/static/hub.css").read_text()


@pytest.mark.parametrize("path", ["/", "/chrome", "/whatsapp", "/call/abcdEFGH1234", "/youtube", "/desktop"])
async def test_every_page_uses_fast_tap_viewport_and_shared_ui(aiohttp_client, tmp_path: Path, path: str):
    client = await aiohttp_client(create_https_hub_app(HubConfig(host_ip="127.0.0.1", data_dir=tmp_path)))
    html = await (await client.get(path)).text()
    viewport = re.search(r"name='viewport' content='([^']+)'", html).group(1)
    assert "width=device-width" in viewport
    assert "/static/ui.js" in html and "/static/hub.css" in html


async def test_public_call_page_gets_shared_ui(aiohttp_client, tmp_path: Path):
    client = await aiohttp_client(create_public_call_app(HubConfig(host_ip="127.0.0.1", data_dir=tmp_path)))
    assert (await client.get("/static/ui.js")).status == 200


def test_buttons_meet_44pt_touch_target_and_skip_tap_delay():
    btn = re.search(r"\.ipad-btn \{([^}]*)\}", HUB_CSS).group(1)
    assert "min-height: 44px" in btn and "min-width: 44px" in btn
    assert "touch-action: manipulation" in HUB_CSS
    inp = re.search(r"\.ipad-input \{([^}]*)\}", HUB_CSS).group(1)
    assert "font-size: 16px" in inp


def test_clamp_viewport_keeps_sizes_sane():
    assert clamp_viewport(768, 900) == (768, 900)
    assert clamp_viewport(100, 5000) == (320, 1366)
    assert clamp_viewport("x", None) == DEFAULT_VIEWPORT


def test_pull_bar_wraps_rows_in_labelled_toolbar_with_tab():
    html = pull_bar("Chrome controls", "<div class='ipad-topbar'>A</div>", "<div class='ipad-topbar'>B</div>")
    for part in ("role='toolbar'", "aria-label='Chrome controls'", "id='pullTab'", "aria-expanded='false'",
                 "aria-controls='pullBar'"):
        assert part in html
    assert html.index(">A<") < html.index(">B<") < html.index("pullTab")


def test_pull_tab_is_a_44px_target_and_panel_slides_with_transform():
    tab = re.search(r"\.ipad-pull-tab \{([^}]*)\}", HUB_CSS).group(1)
    assert "height: 44px" in tab and "width: 64px" in tab
    panel = re.search(r"\.ipad-pull \{([^}]*)\}", HUB_CSS).group(1)
    assert "position: fixed" in panel and "translate3d(0, -100%, 0)" in panel


def test_idle_call_controls_fade_and_ignore_touches():
    idle = re.search(r"\.ipad-idle \.ipad-fade \{([^}]*)\}", HUB_CSS).group(1)
    assert "opacity: 0" in idle and "pointer-events: none" in idle


def test_status_pill_and_self_view_move_below_the_open_panel():
    for sel in (r"\.ipad-pill \{([^}]*)\}", r"\.ipad-local \{([^}]*)\}"):
        assert "top: calc(12px + var(--pull-h, 0px))" in re.search(sel, HUB_CSS).group(1)
