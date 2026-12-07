from __future__ import annotations

import html
from html.parser import HTMLParser
import re
import uuid

# Mirrors src/utils/sanitize.ts allowlist & security policy strictly
ALLOWED_HTML_TAGS: frozenset[str] = frozenset(
    {
        "p",
        "br",
        "strong",
        "b",
        "em",
        "i",
        "u",
        "s",
        "del",
        "code",
        "pre",
        "blockquote",
        "ul",
        "ol",
        "li",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "a",
        "table",
        "thead",
        "tbody",
        "tr",
        "th",
        "td",
        "hr",
        "span",
        "div",
        "mark",
        "label",
        "input",
    }
)

VOID_HTML_TAGS: frozenset[str] = frozenset({"br", "hr", "input"})
DROP_WITH_CONTENT_TAGS: frozenset[str] = frozenset(
    {"script", "style", "iframe", "object", "embed", "form", "svg", "math"}
)

ALLOWED_HTML_ATTRS: frozenset[str] = frozenset(
    {
        "href",
        "target",
        "rel",
        "class",
        "title",
        "type",
        "checked",
        "disabled",
        "colspan",
        "rowspan",
        "align",
        "data-type",
        "data-checked",
        "data-wiki-link",
        "data-note-id",
        "data-latex",
        "data-callout",
        "language",
    }
)

_DANGEROUS_SCHEME_RE = re.compile(r"^\s*(?:javascript|vbscript|data|file|about)\s*:", re.IGNORECASE)
_CONTROL_AND_SPACE_RE = re.compile(r"[\x00-\x20]+")
_HTML_TAG_RE = re.compile(r"<[^>]*>")
_WHITESPACE_RE = re.compile(r"\s+")
_WIKI_LINK_ID_RE = re.compile(r'data-note-id=["\']([a-zA-Z0-9-]+)["\']', re.IGNORECASE)


def _is_safe_href(raw_val: str | None) -> bool:
    if raw_val is None:
        return False
    unescaped = html.unescape(raw_val)
    compact = _CONTROL_AND_SPACE_RE.sub("", unescaped)
    if _DANGEROUS_SCHEME_RE.match(compact):
        return False
    if compact.startswith(("/", "#")):
        return True
    if ":" in compact:
        scheme = compact.split(":", 1)[0].lower()
        return scheme in {"http", "https", "mailto"}
    return True


class _AllowlistHtmlSanitizer(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self._parts: list[str] = []
        self._skip_depth = 0
        self._open_stack: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag_l = tag.lower()
        if tag_l in DROP_WITH_CONTENT_TAGS:
            self._skip_depth += 1
            return
        if self._skip_depth > 0 or tag_l not in ALLOWED_HTML_TAGS:
            return

        rendered_attrs: list[str] = []
        has_safe_href = False
        is_anchor = tag_l == "a"
        for attr_name, attr_val in attrs:
            name_l = attr_name.lower()
            if name_l.startswith("on") or name_l == "style" or name_l not in ALLOWED_HTML_ATTRS:
                continue
            if tag_l == "input" and name_l == "type":
                if (attr_val or "").lower() != "checkbox":
                    continue
            if name_l in {"href", "src"}:
                if not _is_safe_href(attr_val):
                    continue
                if is_anchor and name_l == "href":
                    has_safe_href = True
            if attr_val is None:
                rendered_attrs.append(f" {name_l}")
            else:
                escaped_val = html.escape(attr_val, quote=True)
                rendered_attrs.append(f' {name_l}="{escaped_val}"')

        if is_anchor and has_safe_href:
            attr_keys = {a[0].lower() for a in attrs}
            if "rel" not in attr_keys:
                rendered_attrs.append(' rel="noopener noreferrer"')

        self._parts.append(f"<{tag_l}{''.join(rendered_attrs)}>")
        if tag_l not in VOID_HTML_TAGS:
            self._open_stack.append(tag_l)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag_l = tag.lower()
        if tag_l in DROP_WITH_CONTENT_TAGS or self._skip_depth > 0:
            return
        self.handle_starttag(tag_l, attrs)
        if tag_l not in VOID_HTML_TAGS and self._open_stack and self._open_stack[-1] == tag_l:
            self._open_stack.pop()
            self._parts.append(f"</{tag_l}>")

    def handle_endtag(self, tag: str) -> None:
        tag_l = tag.lower()
        if tag_l in DROP_WITH_CONTENT_TAGS:
            if self._skip_depth > 0:
                self._skip_depth -= 1
            return
        if self._skip_depth > 0 or tag_l not in ALLOWED_HTML_TAGS or tag_l in VOID_HTML_TAGS:
            return
        if tag_l in self._open_stack:
            while self._open_stack:
                top = self._open_stack.pop()
                self._parts.append(f"</{top}>")
                if top == tag_l:
                    break

    def handle_data(self, data: str) -> None:
        if self._skip_depth > 0:
            return
        self._parts.append(html.escape(data, quote=False))

    def handle_entityref(self, name: str) -> None:
        if self._skip_depth > 0:
            return
        self._parts.append(f"&{name};")

    def handle_charref(self, name: str) -> None:
        if self._skip_depth > 0:
            return
        self._parts.append(f"&#{name};")

    def get_sanitized(self) -> str:
        while self._open_stack:
            top = self._open_stack.pop()
            self._parts.append(f"</{top}>")
        return "".join(self._parts)


def sanitize_rich_html(raw_html: str | None) -> str:
    """Sanitize Tiptap/rich-text HTML strictly via tag, attribute, and URI scheme allowlisting."""
    if not raw_html or not raw_html.strip():
        return "<p></p>"
    parser = _AllowlistHtmlSanitizer()
    parser.feed(raw_html)
    parser.close()
    cleaned = parser.get_sanitized().strip()
    return cleaned or "<p></p>"


def strip_html_to_text(raw_html: str | None) -> str:
    """Extract clean plain text matching src/utils/sanitize.ts stripHtmlToText."""
    if not raw_html:
        return ""
    spaced = re.sub(r"</(?:p|div|li|h[1-6]|blockquote|pre|tr)>|<br\s*/?>", " ", raw_html, flags=re.IGNORECASE)
    no_tags = _HTML_TAG_RE.sub(" ", spaced)
    unescaped = html.unescape(no_tags).replace("\xa0", " ")
    return _WHITESPACE_RE.sub(" ", unescaped).strip()


def extract_linked_note_ids_from_html(raw_html: str | None) -> list[uuid.UUID]:
    """Extract valid deduplicated UUIDs from wiki-link spans (<span data-note-id=...>)."""
    if not raw_html:
        return []
    seen: set[uuid.UUID] = set()
    result: list[uuid.UUID] = []
    for raw_id in _WIKI_LINK_ID_RE.findall(raw_html):
        try:
            uid = uuid.UUID(raw_id)
        except ValueError:
            continue
        if uid not in seen:
            seen.add(uid)
            result.append(uid)
    return result
