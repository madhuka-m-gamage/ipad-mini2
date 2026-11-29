"""Shared <head> for the hub pages, tuned for iPad Safari 12."""

from __future__ import annotations

from html import escape


def page_head(title: str, zoomable: bool = True, body_class: str = "") -> str:
    """Open a hub page up to and including <body>.

    width=device-width is what lets iOS 12 Safari skip the 300 ms double-tap wait. Remote screens turn off
    zoom so pinches go to the page, not to Safari.
    """
    viewport = "width=device-width,initial-scale=1,viewport-fit=cover"
    if not zoomable:
        viewport += ",maximum-scale=1,user-scalable=no"
    cls = f" class='{body_class}'" if body_class else ""
    return (
        "<!doctype html><html><head><meta charset='utf-8'>"
        f"<meta name='viewport' content='{viewport}'>"
        "<meta name='apple-mobile-web-app-capable' content='yes'>"
        "<meta name='apple-mobile-web-app-status-bar-style' content='black'>"
        "<meta name='format-detection' content='telephone=no'>"
        "<meta name='theme-color' content='#0f141d'>"
        "<link rel='stylesheet' href='/static/hub.css'>"
        f"<title>{escape(title)}</title>"
        "<script src='/static/ui.js'></script>"
        f"</head><body{cls}>"
    )


def pull_bar(label: str, *rows: str) -> str:
    """Toolbar rows in a panel that hides above the screen; ui.js slides it down from its tab."""
    return (
        f"<div class='ipad-pull' id='pullBar' role='toolbar' aria-label='{escape(label)}'>"
        f"<div class='ipad-pull-sheet'>{''.join(rows)}</div>"
        "<button class='ipad-pull-tab' id='pullTab' type='button' aria-label='Show controls' "
        "aria-expanded='false' aria-controls='pullBar'></button></div>"
    )
