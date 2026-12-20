# SPDX-License-Identifier: MIT
"""Text people type, and text from other sources, made safe to store.

Every field is plain text: the web app, feeds and exports escape it where they show it, so it's stored exactly as
typed (`Tom & Jerry <3` stays that, never `Tom &amp; Jerry &lt;3`). plain() only removes control characters,
normalises line ends and trims. HTML from outside (a calendar feed's descriptions) becomes readable text with
html_to_text(), never stored as HTML.
"""

import re
from html.parser import HTMLParser

_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def plain(value, limit=None):
    """Typed or imported text as stored: no control characters, \\n line ends, trimmed, at most `limit` long."""
    v = _CONTROL.sub("", str(value or "")).replace("\r\n", "\n").replace("\r", "\n").strip()
    return v[:limit] if limit else v


_BREAKS = {"br", "p", "div", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote", "pre", "ul", "ol", "table"}
_DROP = {"script", "style", "head", "title"}


class _Text(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.skip, self.href, self.link_start = [], 0, None, 0

    def handle_starttag(self, tag, attrs):
        if tag in _DROP:
            self.skip += 1
        elif tag in _BREAKS:
            self.out.append("\n")
        if tag == "li":
            self.out.append("• ")
        if tag == "a":
            self.href, self.link_start = dict(attrs).get("href") or "", len(self.out)

    def handle_endtag(self, tag):
        if tag in _DROP:
            self.skip = max(0, self.skip - 1)
        elif tag in _BREAKS and tag != "li":
            self.out.append("\n")
        if tag == "a" and self.href:
            address = self.href.removeprefix("mailto:")
            shown = "".join(self.out[self.link_start:])
            if self.href.startswith(("http://", "https://", "mailto:")) and address not in shown:
                self.out.append(f" ({address})")
            self.href = None

    def handle_data(self, data):
        if not self.skip:
            self.out.append(data)


def looks_like_html(value):
    return bool(re.search(r"<(?:[a-zA-Z][a-zA-Z0-9]*)(?:\s[^>]*)?/?>|&(?:[a-zA-Z]+|#\d+);", value or ""))


def html_to_text(value, limit=None):
    """HTML (or plain text) as readable plain text: paragraphs and line breaks kept, list items bulleted, links'
    addresses after their text, scripts and styles dropped. Plain text passes through plain()."""
    value = str(value or "")
    if not looks_like_html(value):
        return plain(value, limit)
    parser = _Text()
    parser.feed(value)
    parser.close()
    text = "".join(parser.out)  # character references are already decoded (convert_charrefs)
    text = re.sub(r"[ \t ]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return plain(text, limit)
