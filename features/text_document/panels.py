"""panels"""

from collections import namedtuple
from dataclasses import asdict, dataclass
from typing import List, Optional, Tuple, Union

import sublime
from sublime import View

from ...document import TextChange

PathEncodedStr = str
Range = namedtuple("Range", ["start", "end"])
LineCharacter = namedtuple("LineCharacter", ["line", "character"])


class OutputPanel:

    _settings = {"gutter": False, "word_wrap": False}

    def __init__(self, panel_name: str):
        self.panel_name = panel_name
        self.panel: View = None

    def _create_panel(self):
        self.panel = sublime.active_window().create_output_panel(self.panel_name)
        self.panel.settings().update(self._settings)
        self.panel.set_read_only(False)

    def set_text(self, text: str):
        if not (self.panel and self.panel.is_valid()):
            self._create_panel()

        start = (0, 0)
        end = self.panel.rowcol(self.panel.size())

        change = TextChange(start, end, text, None)
        self.panel.run_command(
            "plugin_core_apply_text_changes",
            {"changes": [asdict(change)]},
        )

    def insert_text(self, text: str) -> None:
        if not (self.panel and self.panel.is_valid()):
            self._create_panel()

        self.panel.run_command("insert", {"characters": text})

    def show(self) -> None:
        """show output panel"""
        if not self.panel:
            return
        self.panel.window().run_command(
            "show_panel", {"panel": f"output.{self.panel_name}"}
        )

    def destroy(self):
        """destroy output panel"""
        if not self.panel:
            return
        self.panel.window().destroy_output_panel(self.panel_name)


@dataclass(slots=True)
class LocationItem:
    """"""

    label: Union[str, Tuple[str, str]]
    """visible text in quickpanel item"""
    file_name: PathEncodedStr
    location_range: Optional[Range] = None


class SelectLocationPanel:
    """Select location panel"""

    def __init__(
        self,
        locations: List[LocationItem],
        placeholder: str = "",
    ):
        self.window = sublime.active_window()
        self.active_view = self.window.active_view()

        self._locations = locations
        self._placeholder = placeholder or "Select location"
        self._active_selections = list(self.active_view.sel())

    def show(self) -> None:
        items = [loc.label for loc in self._locations]
        self.window.show_quick_panel(
            items=items,
            on_select=self.on_select,
            flags=sublime.MONOSPACE_FONT,
            on_highlight=self.on_highlight,
            placeholder=self._placeholder,
        )

    def open_location(self, location: LocationItem, preview: bool = False) -> None:
        flags = sublime.ENCODED_POSITION
        if preview:
            flags |= sublime.TRANSIENT
            self.window.open_file(location.file_name, flags=flags)
            return

        view = self.window.open_file(location.file_name, flags=flags)
        if range_ := location.location_range:
            region = self.get_region(view, range_)
            self.set_selections(view, [region])

    def on_select(self, index: int) -> None:
        if index < 0:
            self.on_cancel()
        else:
            self.open_location(self._locations[index])

    def on_highlight(self, index: int) -> None:
        self.open_location(self._locations[index], preview=True)

    def on_cancel(self) -> None:
        self.set_selections(self.active_view, self._active_selections)

    def get_region(self, view: View, range_: Range) -> sublime.Region:
        a = view.text_point(*LineCharacter(**range_.start))
        b = view.text_point(*LineCharacter(**range_.end))
        return sublime.Region(a, b)

    def set_selections(self, view: View, regions: List[sublime.Region]):
        self.window.focus_view(view)
        view.run_command("select_all")
        view.sel().clear()
        view.sel().add_all(regions)
        view.show(regions[0].begin())
