from os import PathLike
from pathlib import Path
from typing import List, Optional, Union

import sublime

from ...document import Document
from ...lsprotocol.client import Location
from ...uri import path_to_uri, uri_to_path
from ...utils import on_main_thread, on_new_thread
from ..base_feature import BaseFeature, require_server_capability
from .panels import LineCharacter, LocationItem, Range, SelectLocationPanel


class DocumentReferenceMixin(BaseFeature):
    """Handles LSP references requests and results."""

    document_references_target: Optional[Document]

    def fill_client_capabilities(self, capabilities: dict) -> None:
        super().fill_client_capabilities(capabilities)
        capabilities["textDocument"].update(
            {"references": {"dynamicRegistration": False, "linkSupport": False}}
        )

    @on_new_thread
    @require_server_capability("referencesProvider")
    def textdocument_references(self, view: sublime.View) -> None:

        document = self.session.get_document(view)
        if document:
            self.document_references_target = document
            row, col = view.rowcol(view.sel()[0].end())
            self.references_request(
                {
                    "position": {"character": col, "line": row},
                    "textDocument": {"uri": path_to_uri(document.file_name)},
                }
            )

    @on_main_thread
    def handle_references_result(
        self, context: dict, result: Union[List[Location], None]
    ) -> None:
        if not (result and self.document_references_target):
            return

        root_path = self.session.workspace_folders[0].rootPath
        locations = [self._build_location(loc, root_path) for loc in result]
        panel = SelectLocationPanel(locations, "References")
        panel.show()

    @staticmethod
    def _build_location(location: Location, workspace_folder: PathLike) -> LocationItem:
        try:
            uri = location["uri"]
            loc_range = Range(location["range"])

            file_name = uri_to_path(uri)
            line, character = LineCharacter(**loc_range.start)
            file_name = f"{file_name}:{line+1}:{character+1}"

            try:
                label = str(Path(file_name).relative_to(Path(workspace_folder).parent))
            except ValueError:
                label = file_name
            return LocationItem(label, file_name, loc_range)

        except Exception as e:
            print(f"[LSP References] Error parsing location: {e}")
            return ""
