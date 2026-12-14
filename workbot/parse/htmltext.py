"""Turn an e-mail HTML body into blocks anchored on Upwork job links.

The alert layout is not part of any contract we control, so the parser does not
depend on classes or template structure. It only relies on the one thing that
must exist for the alert to be useful: a link to the job posting.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from html.parser import HTMLParser

from ..models import canonicalize, extract_job_id

BLOCK_TAGS = {
    "p",
    "div",
    "br",
    "li",
    "tr",
    "td",
    "h1",
    "h2",
    "h3",
    "h4",
    "section",
    "article",
    "table",
    "ul",
    "ol",
}


@dataclass
class Segment:
    url: str
    texts: list[str] = field(default_factory=list)
    preamble: str = ""

    @property
    def text(self) -> str:
        return normalize_whitespace(" ".join(self.texts))


class _Tokenizer(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.tokens: list[tuple[str, str]] = []
        self._skip = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"script", "style", "head"}:
            self._skip += 1
            return
        if tag in BLOCK_TAGS:
            self.tokens.append(("text", "\n"))
        if tag == "a":
            href = dict(attrs).get("href") or ""
            if href:
                self.tokens.append(("link", href))

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style", "head"} and self._skip:
            self._skip -= 1
            return
        if tag in BLOCK_TAGS:
            self.tokens.append(("text", "\n"))

    def handle_data(self, data: str) -> None:
        if not self._skip and data:
            self.tokens.append(("text", data))


def normalize_whitespace(text: str) -> str:
    text = text.replace("\xa0", " ").replace("\u200b", "")
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.splitlines()]
    return "\n".join(line for line in lines if line)


def segments_from_html(html: str) -> list[Segment]:
    tokenizer = _Tokenizer()
    try:
        tokenizer.feed(html)
        tokenizer.close()
    except Exception:  # pragma: no cover - malformed markup is common in email
        pass

    segments: list[Segment] = []
    current: Segment | None = None
    current_id: str | None = None
    preamble: list[str] = []

    for kind, value in tokenizer.tokens:
        if kind == "link":
            job_id = extract_job_id(value)
            if not job_id:
                continue
            if job_id == current_id and current is not None:
                continue
            current = Segment(
                url=canonicalize(value), preamble=normalize_whitespace(" ".join(preamble))
                if not segments else "",
            )
            current_id = job_id
            segments.append(current)
        elif current is not None:
            current.texts.append(value)
        else:
            preamble.append(value)

    return [segment for segment in segments if segment.text]


def segments_from_text(text: str) -> list[Segment]:
    """Fallback for text/plain alerts that still carry job URLs."""
    pattern = re.compile(r"https?://[^\s<>\"']+")
    segments: list[Segment] = []
    current: Segment | None = None
    cursor = 0

    for match in pattern.finditer(text):
        url = match.group(0).rstrip(").,;")
        if not extract_job_id(url):
            continue
        if current is not None:
            current.texts.append(text[cursor : match.start()])
        current = Segment(url=canonicalize(url))
        segments.append(current)
        cursor = match.end()

    if current is not None:
        current.texts.append(text[cursor:])

    return [segment for segment in segments if segment.text]
