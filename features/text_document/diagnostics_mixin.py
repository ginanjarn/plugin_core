from collections import namedtuple

import sublime
from sublime import View

from ...lsprotocol.client import PublishDiagnosticsParams
from ...uri import uri_to_path
from ...utils import on_main_thread
from ..base_feature import BaseFeature
from .diagnostic_reporter import Diagnostic, ReportManager, Settings

LineCharacter = namedtuple("LineCharacter", ["line", "character"])


def load_settings(basename: str) -> Settings:
    settings = sublime.load_settings(basename)
    return Settings(
        bool(settings.get("highlight_text")),
        bool(settings.get("status_message")),
        bool(settings.get("report_panel")),
    )


class DocumentDiagnosticsMixin(BaseFeature):
    """Handles diagnostics notifications from the language server."""

    def fill_client_capabilities(self, capabilities: dict) -> None:
        super().fill_client_capabilities(capabilities)
        capabilities["textDocument"].update(
            {
                "diagnostic": {
                    "relatedInformation": False,
                    "tagSupport": {"valueSet": [1, 2]},
                    "codeDescriptionSupport": False,
                    "dataSupport": False,
                    "dynamicRegistration": False,
                    "relatedDocumentSupport": False,
                },
                "publishDiagnostics": {
                    "relatedInformation": False,
                    "tagSupport": {"valueSet": [1, 2]},
                    "codeDescriptionSupport": False,
                    "dataSupport": False,
                    "versionSupport": False,
                },
            }
        )

    @on_main_thread
    def handle_publish_diagnostics_notification(
        self, context: dict, params: PublishDiagnosticsParams
    ) -> None:
        file_name = uri_to_path(params["uri"])
        diagnostics = params.get("diagnostics", [])

        if not self.session.diagnostic_reporter:
            settings = load_settings(self.client_options.settings_basename)
            self.session.diagnostic_reporter = ReportManager(self.client_name, settings)

        documents = self.session.get_documents(lambda doc: doc.file_name == file_name)
        for document in documents:
            document.diagnostics = diagnostics
            items = [self.from_rpc(document.view, d) for d in diagnostics]
            self.session.diagnostic_reporter.report(document.view, items)

    def from_rpc(self, view: View, diagnostic: dict, /) -> Diagnostic:
        """Convert LSP diagnostic dict into a Diagnostic object."""
        try:
            start = LineCharacter(**diagnostic["range"]["start"])
            end = LineCharacter(**diagnostic["range"]["end"])
            region = sublime.Region(view.text_point(*start), view.text_point(*end))
        except Exception as e:
            print(f"[LSP Diagnostics] Invalid range: {e}")
            region = sublime.Region(0, 1)

        # Build message with optional source, code, and tags
        message = diagnostic.get("message", "")
        if source := diagnostic.get("source"):
            message += f" ({source})"
        if code := diagnostic.get("code"):
            message += f" [code: {code}]"
        if tags := diagnostic.get("tags"):
            message += f" [tags: {', '.join(map(str, tags))}]"

        # Ensure region is visible even if empty
        if region.empty():
            point = region.a
            # EOF
            if point >= view.size():
                region = sublime.Region(point - 1, point)
            else:
                region = sublime.Region(point, point + 1)

        severity = diagnostic.get("severity", 2)  # default to 'warning' if missing
        return Diagnostic(severity, region, message)
