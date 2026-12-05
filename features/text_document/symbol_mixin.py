from collections import namedtuple
from typing import Any, Dict, List, Optional, Tuple, Union

import sublime

from ...lsprotocol.client import DocumentSymbol, SymbolInformation
from ...uri import path_to_uri
from ...utils import on_main_thread, on_new_thread
from ..base_feature import BaseFeature, require_server_capability

LineCharacter = namedtuple("LineCharacter", ["line", "character"])
Symbol = namedtuple("Symbol", ["name", "kind", "region", "container_name"])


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
            symbols = self._flatten_symbols(view, result)
            if not symbols:
                sublime.status_message("LSP: No symbols found")
                return

            selector = SymbolSelector(view, symbols)
            selector.show_panel()
        except Exception as e:
            print(f"[LSP DocumentSymbol] Error handling result: {e}")

    def _flatten_symbols(
        self,
        view: sublime.View,
        result: Union[List[SymbolInformation], List[DocumentSymbol]],
    ) -> List[Symbol]:
        """
        Convert SymbolInformation or hierarchical DocumentSymbol list into a flat list of Symbol tuples.
        Preserves container names for display.
        """
        symbols: List[Symbol] = []

        def add_symbol_from_info(
            info: Dict[str, Any], container: Optional[str] = None
        ) -> None:
            try:
                if location := info.get("location"):
                    start = LineCharacter(**location["range"]["start"])
                    end = LineCharacter(**location["range"]["end"])
                else:
                    start = LineCharacter(**info["range"]["start"])
                    end = LineCharacter(**info["range"]["end"])

                name = info.get("name", "<unknown>")
                kind = info.get("kind", 0)
                region = sublime.Region(view.text_point(*start), view.text_point(*end))
                symbols.append(Symbol(name, kind, region, container))

            except Exception as e:
                print(f"[LSP DocumentSymbol] Skipping malformed SymbolInformation: {e}")

        def add_document_symbol(
            ds: Dict[str, Any], container: Optional[str] = None
        ) -> None:
            try:
                symbol_range = ds.get("range", {}) or ds.get("selectionRange", {})
                start = LineCharacter(**symbol_range["start"])
                end = LineCharacter(**symbol_range["end"])

                name = ds.get("name", "<unknown>")
                kind = ds.get("kind", 0)
                region = sublime.Region(view.text_point(*start), view.text_point(*end))
                symbols.append(Symbol(name, kind, region, container))

                # recurse into children if present
                for child in ds.get("children", []) or []:
                    add_document_symbol(child, container=name)

            except Exception as e:
                print(f"[LSP DocumentSymbol] Skipping malformed DocumentSymbol: {e}")

        # Determine whether result is SymbolInformation list or DocumentSymbol list
        if not isinstance(result, list):
            return symbols

        # Heuristic: SymbolInformation entries have 'location' key
        if result and isinstance(result[0], dict) and "location" in result[0]:
            for info in result:
                add_symbol_from_info(info)
        else:
            for ds in result:
                add_document_symbol(ds)

        return symbols


class SymbolSelector:
    """Quick panel UI for selecting and previewing symbols."""

    def __init__(self, view: sublime.View, symbols: List[Symbol]):
        self.view = view
        self.window = view.window()
        self.active_selections = list(view.sel())
        self.symbols = symbols

        # Build display items as (main, annotation)
        self.items: List[Tuple[str, str]] = []
        for s in symbols:
            # show container name as annotation when available
            container = f" — {s.container_name}" if s.container_name else ""
            kind_name = self._kind_name(s.kind)
            annotation = f"{kind_name}{container}"
            self.items.append((s.name, annotation))

    def show_panel(self) -> None:
        # Sublime accepts list of strings or list of tuples (main, annotation)
        self.window.show_quick_panel(
            items=self.items,
            on_select=self.on_select,
            flags=sublime.MONOSPACE_FONT,
            on_highlight=self.on_highlight,
            placeholder="Symbols",
        )

    def _kind_name(self, kind: int) -> str:
        # Minimal mapping; extend as needed
        mapping = {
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
        }
        return mapping.get(kind, "Symbol")

    def on_select(self, index: int) -> None:
        self._show_symbol(index)

    def on_highlight(self, index: int) -> None:
        self._show_symbol(index)

    def _show_symbol(self, index: int = -1) -> None:
        regions = self.active_selections
        if index >= 0:
            symbol = self.symbols[index]
            regions = [symbol.region]

        self._set_selections(regions)

    def _set_selections(self, regions: List[sublime.Region]) -> None:
        """Set selection"""

        self.window.focus_view(self.view)
        self.view.run_command("select_all")

        self.view.sel().clear()
        self.view.sel().add_all(regions)
        self.view.show(regions[0])
