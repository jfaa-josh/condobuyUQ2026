"""The user manual (README.md) as HTML, for the GUI's Help page and the Start page's intro (user, 2026-12-08).

README.md stays the ONE manual: it's rendered on every request, so the GUI's help can't drift from it. Headings get
GitHub's ids (the README's own `[..](#56-carrying-costs)` links point at them). The intro is the block between the
`<!-- intro -->` and `<!-- /intro -->` lines near the top (invisible on GitHub); it's also returned on its own.
"""

from __future__ import annotations

import re
from typing import Any

from markdown_it import MarkdownIt
from markdown_it.token import Token

from condobuyuq2026.paths import REPO_ROOT

README_PATH = REPO_ROOT / "README.md"
INTRO_START, INTRO_END = "<!-- intro -->", "<!-- /intro -->"


def heading_id(text: str) -> str:
    """GitHub's heading anchor: lower case, punctuation dropped (except - and _), spaces to hyphens."""
    return re.sub(r"[^\w\- ]", "", text.strip().lower()).replace(" ", "-")


def _plain(inline: Token) -> str:
    return "".join(child.content for child in inline.children or [] if child.type in ("text", "code_inline"))


def render_markdown(text: str) -> str:
    """CommonMark + tables, raw HTML off (shown as text), headings with GitHub ids."""
    md = MarkdownIt("commonmark", {"html": False}).enable("table").enable("strikethrough")
    tokens = md.parse(text)
    seen: dict[str, int] = {}
    for i, token in enumerate(tokens):
        if token.type == "heading_open":
            base = heading_id(_plain(tokens[i + 1]))
            n = seen.get(base, 0)
            seen[base] = n + 1
            token.attrSet("id", base if n == 0 else f"{base}-{n}")
    return md.renderer.render(tokens, md.options, {})


def manual() -> dict[str, Any]:
    """{"html": the whole README rendered, "intro_html": the intro block rendered ("" if it has none)}."""
    text = README_PATH.read_text(encoding="utf-8")
    lines = text.split("\n")
    intro = ""
    if INTRO_START in lines and INTRO_END in lines:
        start, end = lines.index(INTRO_START), lines.index(INTRO_END)
        intro = "\n".join(lines[start + 1 : end])
    body = "\n".join(line for line in lines if line not in (INTRO_START, INTRO_END))
    return {"html": render_markdown(body), "intro_html": render_markdown(intro) if intro.strip() else ""}
