from collections import defaultdict
from typing import Any, Dict, Iterator, List, Optional, Tuple, Union

import sublime

from ...lsprotocol.client import DocumentSymbol, SymbolInformation
from ...uri import path_to_uri
from ...utils import on_main_thread, on_new_thread
from ..base_feature import BaseFeature, require_server_capability
from .panels import LineCharacter, LocationItem, Range, SelectLocationPanel


class DocumentSymbolMixin(BaseFeature):
    """Request document symbols and present them in a quick panel with previews."""

    document_symbol_target: Optional[object]

    def fill_client_capabilities(self, capabilities: dict) -> None:
        super().fill_client_capabilities(capabilities)
        capabilities["textDocument"].update(
            {
                "documentSymbol": {
                    "dynamicRegistration": False,
                    "symbolKind": {
                        "valueSet": [
                            1,
                            2,
                            3,
                            4,
                            5,
                            6,
                            7,
                            8,
                            9,
                            10,
                            11,
                            12,
                            13,
                            14,
                            15,
                            16,
                            17,
                            18,
                            19,
                            20,
                            21,
                            22,
                            23,
                            24,
                            25,
                            26,
                        ]
                    },
                    "hierarchicalDocumentSymbolSupport": False,
                    "tagSupport": {"valueSet": [1]},
                    "labelSupport": False,
                }
            }
        )

    @on_new_thread
    @require_server_capability("documentSymbolProvider")
    def textdocument_symbol(self, view: sublime.View) -> None:
        """Request document symbols if supported by the server."""

        document = self.session.get_document(view)
        if not document:
            return

        self.document_symbol_target = document
        self.document_symbol_request(
            {"textDocument": {"uri": path_to_uri(document.file_name)}},
        )

    @on_main_thread
    def handle_document_symbol_result(
        self,
        context: Dict[str, Any],
        result: Union[List[SymbolInformation], List[DocumentSymbol], None],
    ) -> None:
        """Handle server response and show symbol selector if still relevant."""
        if not (result and self.document_symbol_target):
            return

        try:
            view = self.document_symbol_target.view
            locations = self._load_symbol_locations(view, result)
            if not locations:
                sublime.status_message("LSP: No symbols found")
                return

            panel = SelectLocationPanel(locations, "Symbols")
            panel.show()

        except Exception as e:
            print(f"[LSP DocumentSymbol] Error handling result: {e}")

    def _load_symbol_locations(
        self,
        view: sublime.View,
        result: Union[List[SymbolInformation], List[DocumentSymbol]],
    ) -> List[LocationItem]:

        # Heuristic: SymbolInformation entries have 'location' key
        if result and isinstance(result[0], dict) and "location" in result[0]:
            return list(self.load_symbol_from_info(view, result))
        return list(self.load_document_symbols(view, result))

    def load_document_symbols(
        self,
        view: sublime.View,
        symbols: List[DocumentSymbol],
        container: Optional[str] = None,
    ) -> Iterator[LocationItem]:
        try:
            for symbol in symbols:
                name = symbol.get("name", "<unknown>")
                kind = symbol.get("kind", 0)
                range_ = symbol.get("range") or symbol.get("selectionRange")
                if not range_:
                    continue

                symbol_range = Range(**range_)
                pos = LineCharacter(**symbol_range.start)
                file_name = f"{view.file_name()}:{pos.line+1}:{pos.character+1}"

                yield LocationItem(
                    self._build_label(name, kind, container),
                    file_name,
                    symbol_range,
                )

                # recurse into children if present
                if child := symbol.get("children"):
                    yield from self.load_document_symbols(view, child, name)

        except Exception as e:
            print(f"[LSP DocumentSymbol] Skipping malformed DocumentSymbol: {e}")

    def load_symbol_from_info(
        self, view: sublime.View, infos: List[SymbolInformation]
    ) -> Iterator[LocationItem]:
        try:
            for info in infos:
                name = info.get("name", "<unknown>")
                kind = info.get("kind", 0)
                container = info.get("containerName")
                range_ = info.get("location", {}).get("range") or info.get("range")
                if not range_:
                    continue

                symbol_range = Range(**range_)
                pos = LineCharacter(**symbol_range.start)
                file_name = f"{view.file_name()}:{pos.line+1}:{pos.character+1}"

                yield LocationItem(
                    self._build_label(name, kind, container),
                    file_name,
                    symbol_range,
                )

        except Exception as e:
            print(f"[LSP DocumentSymbol] Skipping malformed SymbolInformation: {e}")

    KIND_NAME_MAP = defaultdict(
        lambda: "Symbol",
        {
            1: "File",
            2: "Module",
            3: "Namespace",
            4: "Package",
            5: "Class",
            6: "Method",
            7: "Property",
            8: "Field",
            9: "Constructor",
            10: "Enum",
            11: "Interface",
            12: "Function",
            13: "Variable",
            14: "Constant",
            15: "String",
            16: "Number",
            17: "Boolean",
            18: "Array",
        },
    )

    def _build_label(
        self, name: str, kind: int, container: Optional[str] = None
    ) -> Tuple[str, str]:
        info = [self.KIND_NAME_MAP[kind]]
        if container:
            info.append(container)
        return (name, " -- ".join(info))
