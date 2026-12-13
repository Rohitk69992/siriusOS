from __future__ import annotations

import html
from html.parser import HTMLParser
import re
import uuid

# Mirrors src/utils/sanitize.ts allowlist & security policy plus safe MathML equations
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
        "img",
        "details",
        "summary",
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
        # Safe presentational MathML tags (excludes annotation-xml, maction, mglyph)
        "math",
        "semantics",
        "mrow",
        "mi",
        "mn",
        "mo",
        "ms",
        "mtext",
        "msup",
        "msub",
        "msubsup",
        "mfrac",
        "msqrt",
        "mroot",
        "mover",
        "munder",
        "munderover",
        "mtable",
        "mtr",
        "mtd",
        "mspace",
    }
)

VOID_HTML_TAGS: frozenset[str] = frozenset({"br", "hr", "input", "img"})
DROP_WITH_CONTENT_TAGS: frozenset[str] = frozenset(
    {
        "script",
        "style",
        "iframe",
        "object",
        "embed",
        "form",
        "svg",
        "annotation-xml",
        "annotation",
        "maction",
        "mglyph",
        "noscript",
        "template",
        "textarea",
    }
)

GLOBAL_ALLOWED_ATTRS: frozenset[str] = frozenset(
    {
        "class",
        "title",
        "aria-hidden",
        "data-type",
        "data-checked",
        "data-wiki-link",
        "data-note-id",
        "data-latex",
        "data-callout",
    }
)

TAG_ALLOWED_ATTRS: dict[str, frozenset[str]] = {
    "a": frozenset({"href", "target", "rel"}),
    "img": frozenset({"src", "alt", "width", "height"}),
    "details": frozenset({"open"}),
    "input": frozenset({"type", "checked", "disabled"}),
    "th": frozenset({"colspan", "rowspan", "align"}),
    "td": frozenset({"colspan", "rowspan", "align"}),
    "code": frozenset({"language"}),
    "pre": frozenset({"language"}),
    "math": frozenset({"xmlns", "display"}),
    "mfrac": frozenset({"linethickness"}),
    "mspace": frozenset({"width", "height"}),
    "mtable": frozenset({"columnalign", "rowalign"}),
    "mtr": frozenset({"rowalign"}),
    "mtd": frozenset({"columnspan", "rowspan", "columnalign"}),
}

ALLOWED_HTML_ATTRS: frozenset[str] = GLOBAL_ALLOWED_ATTRS.union(*TAG_ALLOWED_ATTRS.values())

_DANGEROUS_SCHEME_RE = re.compile(r"^\s*(?:javascript|vbscript|data|file|about)\s*:", re.IGNORECASE)
_CONTROL_AND_INVISIBLE_RE = re.compile(r"[\x00-\x20\u00ad\u200b-\u200f\ufeff]+")
_HTML_TAG_RE = re.compile(r"<[^>]*>")
_WHITESPACE_RE = re.compile(r"\s+")
_WIKI_LINK_ID_RE = re.compile(r'data-note-id=["\']([a-zA-Z0-9-]+)["\']', re.IGNORECASE)


def _normalize_url_candidate(raw_val: str | None) -> str | None:
    if raw_val is None:
        return None
    unescaped = html.unescape(raw_val)
    return _CONTROL_AND_INVISIBLE_RE.sub("", unescaped)


def _is_safe_href(raw_val: str | None) -> bool:
    compact = _normalize_url_candidate(raw_val)
    if not compact:
        return False
    if _DANGEROUS_SCHEME_RE.match(compact):
        return False
    if compact.startswith("/"):
        return not compact.startswith("//")
    if compact.startswith("#"):
        return True
    if ":" in compact:
        scheme = compact.split(":", 1)[0].lower()
        return scheme in {"http", "https", "mailto"}
    return True


def _is_safe_image_src(raw_val: str | None) -> bool:
    compact = _normalize_url_candidate(raw_val)
    if not compact:
        return False
    if _DANGEROUS_SCHEME_RE.match(compact):
        return False
    if compact.startswith("/"):
        return not compact.startswith("//")
    if ":" in compact:
        scheme = compact.split(":", 1)[0].lower()
        return scheme in {"http", "https"}
    return False


class _AllowlistHtmlSanitizer(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self._parts: list[str] = []
        self._skip_stack: list[tuple[str, int]] = []
        self._open_stack: list[str] = []

    def _is_attr_allowed_for_tag(self, tag_l: str, name_l: str) -> bool:
        if name_l.startswith("on") or name_l in {"style", "xlink:href", "formaction"}:
            return False
        if name_l in GLOBAL_ALLOWED_ATTRS:
            return True
        return name_l in TAG_ALLOWED_ATTRS.get(tag_l, frozenset())

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag_l = tag.lower()
        if tag_l in DROP_WITH_CONTENT_TAGS:
            self._skip_stack.append((tag_l, len(self._open_stack)))
            return
        if self._skip_stack or tag_l not in ALLOWED_HTML_TAGS:
            return

        rendered_attrs: list[str] = []
        has_safe_href = False
        is_anchor = tag_l == "a"
        for attr_name, attr_val in attrs:
            name_l = attr_name.lower()
            if not self._is_attr_allowed_for_tag(tag_l, name_l):
                continue
            if tag_l == "input" and name_l == "type":
                if (attr_val or "").lower() != "checkbox":
                    continue
            if is_anchor and name_l == "href":
                if not _is_safe_href(attr_val):
                    continue
                has_safe_href = True
            elif is_anchor and name_l == "target":
                if (attr_val or "").lower() not in {"_blank", "_self"}:
                    continue
            elif tag_l == "img" and name_l == "src":
                if not _is_safe_image_src(attr_val):
                    continue
            elif tag_l == "math" and name_l == "xmlns":
                if (attr_val or "").strip() != "http://www.w3.org/1998/Math/MathML":
                    continue
            elif tag_l == "math" and name_l == "display":
                if (attr_val or "").strip().lower() not in {"inline", "block"}:
                    continue

            if attr_val is None:
                rendered_attrs.append(f" {name_l}")
            else:
                normalized_val = html.unescape(attr_val)
                escaped_val = (
                    normalized_val.replace("&", "&amp;")
                    .replace('"', "&quot;")
                    .replace("<", "&lt;")
                    .replace(">", "&gt;")
                )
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
        if tag_l in DROP_WITH_CONTENT_TAGS or self._skip_stack:
            return
        self.handle_starttag(tag_l, attrs)
        if tag_l not in VOID_HTML_TAGS and self._open_stack and self._open_stack[-1] == tag_l:
            self._open_stack.pop()
            self._parts.append(f"</{tag_l}>")

    def handle_endtag(self, tag: str) -> None:
        tag_l = tag.lower()
        if tag_l in DROP_WITH_CONTENT_TAGS:
            skip_names = [entry[0] for entry in self._skip_stack]
            if tag_l in skip_names:
                while self._skip_stack:
                    top_name, _ = self._skip_stack.pop()
                    if top_name == tag_l:
                        break
            return
        if self._skip_stack:
            # Close any foreign/skipped subtrees that opened inside an explicitly closed ancestor
            if tag_l in self._open_stack and tag_l not in DROP_WITH_CONTENT_TAGS:
                open_idx = len(self._open_stack) - 1 - self._open_stack[::-1].index(tag_l)
                if self._skip_stack[-1][1] > open_idx:
                    while self._skip_stack and self._skip_stack[-1][1] > open_idx:
                        self._skip_stack.pop()
                    while len(self._open_stack) > open_idx:
                        top = self._open_stack.pop()
                        self._parts.append(f"</{top}>")
            return
        if tag_l not in ALLOWED_HTML_TAGS or tag_l in VOID_HTML_TAGS:
            return
        if tag_l in self._open_stack:
            while self._open_stack:
                top = self._open_stack.pop()
                self._parts.append(f"</{top}>")
                if top == tag_l:
                    break

    def handle_data(self, data: str) -> None:
        if self._skip_stack:
            return
        self._parts.append(html.escape(data, quote=False))

    def handle_entityref(self, name: str) -> None:
        if self._skip_stack:
            return
        self._parts.append(f"&{name};")

    def handle_charref(self, name: str) -> None:
        if self._skip_stack:
            return
        self._parts.append(f"&#{name};")

    def handle_comment(self, data: str) -> None:
        # Strip HTML comments unconditionally to block comment-splitting mXSS payloads.
        return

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
    spaced = re.sub(
        r"</(?:p|div|li|h[1-6]|blockquote|pre|tr|summary|details)>|<br\s*/?>",
        " ",
        raw_html,
        flags=re.IGNORECASE,
    )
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
