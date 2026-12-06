from collections import namedtuple
from typing import List, Optional, Union

import sublime

from ...document import Document
from ...lsprotocol.client import Definition, DefinitionLink, Location
from ...uri import path_to_uri, uri_to_path
from ...utils import on_main_thread, on_new_thread
from ..base_feature import BaseFeature, require_server_capability

PathEncodedStr = str
LineCharacter = namedtuple("LineCharacter", ["line", "character"])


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

        if isinstance(result, list):
            locations = [self._build_location(l) for l in result]
        else:
            locations = [self._build_location(result)]

        view = self.document_definition_target.view
        locations = [l for l in locations if l]
        LocationSelector(view, locations).show_panel()

    @staticmethod
    def _build_location(location: Union[Location, DefinitionLink]) -> PathEncodedStr:
        try:
            if "uri" in location:
                # Location
                uri = location["uri"]
                range = location["range"]
            else:
                # DefinitionLink
                uri = location["targetUri"]
                range = location["targetRange"]

            file_name = uri_to_path(uri)
            start_row, start_col = LineCharacter(**range["start"])
            return f"{file_name}:{start_row+1}:{start_col+1}"

        except Exception as e:
            print(f"[LSP Definition] Error parsing location: {e}")
            return ""


class LocationSelector:
    """Handles quick panel selection and file opening."""

    def __init__(self, active_view: sublime.View, locations: List[PathEncodedStr]):
        self.active_view = active_view
        self.window = active_view.window()
        self._visible_region = active_view.visible_region()
        self._active_selections = list(active_view.sel())
        self._locations = locations
        self._previewed_view = None

    def show_panel(self) -> None:
        items = [(loc, "Definition") for loc in self._locations]
        self.window.show_quick_panel(
            items=items,
            on_select=self.on_select,
            flags=sublime.MONOSPACE_FONT,
            on_highlight=self.on_highlight,
            placeholder="Go to definition...",
        )

    def open_file(self, file_name: PathEncodedStr, preview: bool = False) -> None:
        flags = sublime.ENCODED_POSITION
        if preview:
            flags |= sublime.TRANSIENT
        self._previewed_view = self.window.open_file(file_name, flags=flags)

    def on_select(self, index: int) -> None:
        if index < 0:
            self.on_cancel()
        else:
            self.open_file(self._locations[index])

    def on_highlight(self, index: int) -> None:
        self.open_file(self._locations[index], preview=True)

    def on_cancel(self) -> None:
        self.set_selections()

    def set_selections(self):
        self.window.focus_view(self.active_view)
        self.active_view.run_command("select_all")
        self.active_view.sel().clear()
        self.active_view.sel().add_all(self._active_selections)
        self.active_view.show(self._visible_region)
