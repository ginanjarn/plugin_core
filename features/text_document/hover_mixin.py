from collections import namedtuple
from html import escape as escape_html
from typing import List, Optional, Union

import sublime

from ...document import Document
from ...lsprotocol.client import Hover
from ...uri import path_to_uri
from ...utils import on_main_thread, on_new_thread
from ..base_feature import BaseFeature, require_server_capability

LineCharacter = namedtuple("LineCharacter", ["line", "character"])

# Maximum characters shown in a hover popup to avoid huge UI blocks
MAX_HOVER_CHARS = 12_000


class DocumentHoverMixin(BaseFeature):
    """Handle LSP hover requests and show popups with diagnostics + hover content."""

    document_hover_target: Optional[Document]
    hover_point: int

    def fill_client_capabilities(self, capabilities: dict) -> None:
        super().fill_client_capabilities(capabilities)
        capabilities["textDocument"].update(
            {
                "hover": {
                    "dynamicRegistration": False,
                    "contentFormat": ["markdown", "plaintext"],
                }
            }
        )

    @on_new_thread
    @require_server_capability("hoverProvider")
    def textdocument_hover(self, view: sublime.View, row: int, col: int) -> None:
        """Send hover request to the server. Cancel/replace any pending hover."""

        # Hide previous popup if any
        if (
            prev_target := getattr(self, "document_hover_target", None)
        ) and prev_target.view != view:
            prev_target.view.hide_popup()

        document = self.session.get_document(view)
        if not document:
            return

        self.hover_point = view.text_point(row, col)
        self.document_hover_target = document

        self._show_hovered_diagnostic_message(view, self.hover_point)
        self.hover_request(
            {
                "position": {"character": col, "line": row},
                "textDocument": {"uri": path_to_uri(document.file_name)},
            },
        )

    @on_main_thread
    def handle_hover_result(self, context: dict, result: Union[Hover, None]) -> None:
        """Receive hover result and show popup if still relevant."""
        if not (result and self.document_hover_target):
            return

        try:
            text, markup = self._get_hover_content(result)
        except Exception as e:
            print(f"[LSP Hover] Error parsing hover content: {e}")
            return

        contents: List[str] = []
        if dmsg := getattr(self, "hovered_diagnostic_message", ""):
            contents.append(dmsg)

        if text:
            # truncate very long hover content
            if len(text) > MAX_HOVER_CHARS:
                text = text[: MAX_HOVER_CHARS - 200] + "\n\n... (truncated)"
            contents.append(text)

        if not contents:
            return

        hr_line = "\n***\n"
        combined = hr_line.join(contents)
        hover_point = getattr(self, "hover_point", -1)
        self.show_hover_popup(
            self.document_hover_target.view, combined, hover_point, markup
        )

    def _get_hover_content(self, hover: Hover) -> tuple:
        """
        Normalize hover contents into (text, markup).
        Accepts:
          - MarkupContent: {"kind": "markdown"|"plaintext", "value": "..."}
          - string
          - MarkedString or list of MarkedString
        Returns (content, markup) where markup is "markdown" or "plain".
        """
        markup = "markdown"
        contents = hover.get("contents") if isinstance(hover, dict) else None

        if contents is None:
            return "", markup

        # MarkupContent
        if isinstance(contents, dict):
            value = contents.get("value", "")
            kind = contents.get("kind", "").lower()
            if kind == "plaintext":
                return escape_html(value), "plain"
            return value, "markdown"

        # Plain string
        if isinstance(contents, str):
            # treat as markdown but escape to be safe if it looks like plain text
            return escape_html(contents), "plain"

        # List of items
        if isinstance(contents, list):
            parts: List[str] = []
            # each item can be string or dict
            for item in contents:
                if isinstance(item, str):
                    parts.append(escape_html(item))
                elif isinstance(item, dict):
                    # MarkupContent inside list
                    val = item.get("value", "")
                    kind = item.get("kind", "").lower()
                    if kind == "plaintext":
                        parts.append(escape_html(val))
                    else:
                        parts.append(val)
                else:
                    # unknown item type, stringify safely
                    parts.append(escape_html(str(item)))
            # If any part looks like markdown (contains backticks or markdown headings), prefer markdown
            joined = "\n\n".join(parts)
            prefer_md = any(("#" in p or "`" in p or "```" in p) for p in parts)
            return (joined, "markdown" if prefer_md else "plain")

        # Fallback
        return escape_html(str(contents)), "plain"

    @staticmethod
    def show_hover_popup(
        view: sublime.View, text: str, location: int, markup: str
    ) -> None:
        """
        Show popup using the project's marked_popup command.
        - markup: "markdown" or "plain"
        """
        if text:
            view.run_command(
                "marked_popup",
                {"location": location, "text": text, "markup": markup},
            )

    def _show_hovered_diagnostic_message(self, view: sublime.View, point: int):
        try:
            diagnostics = self.session.diagnostic_reporter.get_diagnostics(view)
            message = "\n".join(
                [f"- {d.message}" for d in diagnostics if d.region.contains(point)]
            )
            self.hovered_diagnostic_message = message
        except Exception:
            return

        if message:
            # show diagnostics immediately (markdown)
            self.show_hover_popup(view, message, point, "markdown")
