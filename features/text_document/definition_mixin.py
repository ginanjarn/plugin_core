from os import PathLike
from pathlib import Path
from typing import List, Optional, Union

import sublime

from ...document import Document
from ...lsprotocol.client import Definition, DefinitionLink, Location
from ...uri import path_to_uri, uri_to_path
from ...utils import on_main_thread, on_new_thread
from ..base_feature import BaseFeature, require_server_capability
from .panels import LineCharacter, LocationItem, Range, SelectLocationPanel


class DocumentDefinitionMixin(BaseFeature):
    """Handles LSP definition requests and results."""

    document_definition_target: Optional[Document]

    def fill_client_capabilities(self, capabilities: dict) -> None:
        super().fill_client_capabilities(capabilities)
        capabilities["textDocument"].update(
            {"definition": {"dynamicRegistration": False, "linkSupport": False}}
        )

    @on_new_thread
    @require_server_capability("definitionProvider")
    def textdocument_definition(self, view: sublime.View) -> None:

        document = self.session.get_document(view)
        if document:
            self.document_definition_target = document
            row, col = view.rowcol(view.sel()[0].end())
            self.definition_request(
                {
                    "position": {"character": col, "line": row},
                    "textDocument": {"uri": path_to_uri(document.file_name)},
                }
            )

    @on_main_thread
    def handle_definition_result(
        self, context: dict, result: Union[Definition, List[DefinitionLink], None]
    ) -> None:
        if not (result and self.document_definition_target):
            return

        locations = []
        if isinstance(result, list):
            locations.extend(result)
        else:
            locations.append(result)

        view = self.document_definition_target.view
        wsfolders = [w.rootPath for w in self.session.workspace_folders]
        active_ws_folder = max(
            [p for p in wsfolders if view.file_name().startswith(str(p))]
        )
        locations = [self._build_location(loc, active_ws_folder) for loc in locations]
        panel = SelectLocationPanel(locations, "Definitions")
        panel.show()

    @staticmethod
    def _build_location(
        location: Union[Location, DefinitionLink], workspace_folder: PathLike
    ) -> LocationItem:
        try:
            if "uri" in location:
                # Location
                uri = location["uri"]
                range_ = Range(**location["range"])
            else:
                # DefinitionLink
                uri = location["targetUri"]
                range_ = Range(**location["targetRange"])

            file_name = uri_to_path(uri)
            start_row, start_col = LineCharacter(**range_.start)
            file_name = f"{file_name}:{start_row+1}:{start_col+1}"

            try:
                label = str(Path(file_name).relative_to(Path(workspace_folder).parent))
            except ValueError:
                label = file_name
            return LocationItem(label, file_name, range_)

        except Exception as e:
            print(f"[LSP Definition] Error parsing location: {e}")
            return ""
