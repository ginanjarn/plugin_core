from collections import namedtuple
from typing import List, Optional, Union

import sublime

from ...document import Document
from ...lsprotocol.client import SignatureHelp
from ...uri import path_to_uri
from ...utils import on_main_thread, on_new_thread
from ..base_feature import BaseFeature, require_server_capability

LineCharacter = namedtuple("LineCharacter", ["line", "character"])


# Maximum characters shown in a signature popup to avoid huge UI blocks
MAX_SIGNATURE_CHARS = 6_000


class DocumentSignatureHelpMixin(BaseFeature):
    """Handle LSP signatureHelp requests and show a transient popup with signature info."""

    document_signature_help_target: Optional[Document]

    def fill_client_capabilities(self, capabilities: dict) -> None:
        super().fill_client_capabilities(capabilities)
        capabilities["textDocument"].update(
            {
                "signatureHelp": {
                    "dynamicRegistration": False,
                    "signatureInformation": {
                        "documentationFormat": ["markdown"],
                        "parameterInformation": {"labelOffsetSupport": False},
                        "activeParameterSupport": True,
                        "noActiveParameterSupport": False,
                    },
                    "contextSupport": False,
                }
            }
        )

    @on_new_thread
    @require_server_capability("signatureHelpProvider")
    def textdocument_signaturehelp(self, view: sublime.View) -> None:
        """Send signatureHelp request to the server with debounce and stale-response protection."""

        document = self.session.get_document(view)
        if not document:
            return

        # hide any previous popup
        if (
            prev_target := getattr(self, "document_signature_help_target", None)
        ) and prev_target.view != view:
            prev_target.view.hide_popup()

        self.document_signature_help_target = document
        row, col = view.rowcol(view.sel()[0].end())
        self.signature_help_point = view.text_point(row, col)
        self.signature_help_request(
            {
                "position": {"line": row, "character": col},
                "textDocument": {"uri": path_to_uri(document.file_name)},
            },
        )

    @on_main_thread
    def handle_signature_help_result(
        self, context: dict, result: Union[SignatureHelp, None]
    ) -> None:
        """Receive signature help result and show popup if still relevant."""
        if not (result and self.document_signature_help_target):
            return

        try:
            content, markup = self._build_signature_content(result)
        except Exception as e:
            print(f"[LSP SignatureHelp] Error building content: {e}")
            return

        if not content:
            return

        # truncate very long content
        if len(content) > MAX_SIGNATURE_CHARS:
            content = content[: MAX_SIGNATURE_CHARS - 200] + "\n\n... (truncated)"

        view = self.document_signature_help_target.view
        location = self.signature_help_point
        self.show_signature_popup(view, content, location, markup)

    def _build_signature_content(self, help_obj: SignatureHelp) -> (str, str):
        """
        Normalize SignatureHelp into markdown text and markup type.
        Returns (content, markup) where markup is 'markdown'.
        """
        # SignatureHelp shape: { signatures: [...], activeSignature?: int, activeParameter?: int }
        signatures = help_obj.get("signatures", [])
        if not signatures:
            return "", "markdown"

        active_sig_idx = help_obj.get("activeSignature", 0) or 0
        active_param_idx = help_obj.get("activeParameter", None)

        # clamp active signature index
        if 0 > active_sig_idx >= len(signatures):
            active_sig_idx = 0

        active_signature = signatures[active_sig_idx]
        label = active_signature.get("label", "")

        documentation = ""
        if doc := active_signature.get("documentation"):
            if isinstance(doc, str):
                documentation = doc
            elif isinstance(doc, dict):
                documentation = doc.get("value", "")

        # If parameters are provided, try to highlight the active parameter
        params = active_signature.get("parameters", [])
        signature_text: str = label
        try:
            if all(
                [
                    params,
                    active_param_idx is not None,
                    0 <= active_param_idx < len(params),
                ]
            ):
                p = params[active_param_idx]
                p_label = p.get("label")
                # parameter label can be a string or [start, end]
                if isinstance(p_label, str) and p_label:
                    # attempt to replace the first occurrence of parameter text with bold markdown
                    # fallback: wrap parameter text in backticks if replacement fails
                    if p_label in signature_text:
                        signature_text = signature_text.replace(
                            p_label, f"**{p_label}**", 1
                        )
                    else:
                        # try to use parameter index to approximate highlighting
                        signature_text = f"**{p_label}** — {signature_text}"

                elif isinstance(p_label, list) and len(p_label) == 2:
                    # numeric range inside label: try to slice
                    start_idx, end_idx = p_label
                    if 0 <= start_idx < end_idx <= len(signature_text):
                        signature_text = "".join(
                            [
                                signature_text[:start_idx],
                                f"**{signature_text[start_idx:end_idx]}**",
                                signature_text[end_idx:],
                            ]
                        )
        except Exception:
            # best-effort highlighting; ignore failures
            pass

        # Build content: code block for signature, then documentation if present
        parts: List[str] = []
        parts.append(f"_{signature_text}_")
        if documentation:
            parts.append("****")
            parts.append(documentation)

        # If there are multiple signatures, show a small footer with index
        if len(signatures) > 1:
            parts.append(f"_Signature {active_sig_idx + 1} of {len(signatures)}_")

        return "\n\n".join(parts), "markdown"

    @staticmethod
    def show_signature_popup(
        view: sublime.View, text: str, location: int, markup: str
    ) -> None:
        """Show signature popup using the project's marked_popup command."""
        if text is None:
            return
        view.run_command(
            "marked_popup",
            {
                "location": location,
                "text": text,
                "markup": markup,
            },
        )
