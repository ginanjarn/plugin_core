from abc import ABC, abstractmethod
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from threading import Lock
from typing import Dict, List

import sublime
from sublime import View

from .panels import OutputPanel


@dataclass(slots=True)
class Diagnostic:
    severity: int
    region: sublime.Region
    message: str


class AbstractReporter(ABC):

    @abstractmethod
    def show(self, view: View, diagnostics: List[Diagnostic]) -> None:
        """show report"""

    @abstractmethod
    def clear(self) -> None:
        """clear report"""


@dataclass
class Settings:
    highlight_text: bool = True
    status_message: bool = True
    report_panel: bool = False


class ReportManager:
    """"""

    PUBLISH_KEY = "publish_diagnostic"
    CLEAR_KEY = "clear_diagnostic"

    def __init__(self, manager_id: str, settings: Settings) -> None:
        self._diagnostics_map: Dict[View, List[Diagnostic]] = defaultdict(list)
        self._active_view: View = None
        self._lock = Lock()

        self._reporters: List[AbstractReporter] = []
        self._update_reporters(manager_id, settings)

    def _update_reporters(self, manager_id: str, settings: Settings):
        self.reset()
        key = f"{manager_id}_DIAGNOSTIC"

        if settings.highlight_text:
            self._reporters.append(HighlightText(key))
        if settings.status_message:
            self._reporters.append(StatusMessage(key))
        if settings.report_panel:
            self._reporters.append(ReportPanel(manager_id))

    def reset(self):
        # clear existing reports
        for r in self._reporters:
            r.clear()
        self._reporters.clear()
        self._active_view = None
        self._diagnostics_map.clear()

    def report(self, view: View, diagnostics: List[Diagnostic]):
        """Report diagnostics"""
        with self._lock:
            self._diagnostics_map[view] = diagnostics
            self._show(view=view, force=True)

    def get_diagnostics(self, view: View) -> List[Diagnostic]:
        """Get diagnostics"""
        with self._lock:
            return self._diagnostics_map[view]

    def delete(self, view: sublime.View):
        try:
            del self._diagnostics_map[view]
        except KeyError:
            pass

    def show(self, view: View):
        """Show report on view"""
        self._show(view=view)

    def _show(self, *, view: View, force: bool = False):
        _is_show = False
        if view != self._active_view:
            _is_show = True
        elif force:
            _is_show = True

        if not _is_show:
            return

        self._active_view = view
        diagnostic_items = self._diagnostics_map[view]
        for r in self._reporters:
            r.show(view, diagnostic_items)


class HighlightText(AbstractReporter):
    def __init__(self, region_key: str) -> None:
        self._region_key = region_key

    add_regions_args = {
        "scope": "string",
        "icon": "circle",
        "flags": sublime.DRAW_NO_FILL
        | sublime.DRAW_NO_OUTLINE
        | sublime.DRAW_SQUIGGLY_UNDERLINE,
    }

    def show(self, view: View, diagnostics: List[Diagnostic]):
        regions = [d.region for d in diagnostics]
        view.add_regions(
            key=self._region_key,
            regions=regions,
            **self.add_regions_args,
        )

    def clear(self):
        for window in sublime.windows():
            for view in window.views():
                view.erase_regions(self._region_key)


class StatusMessage(AbstractReporter):
    def __init__(self, status_key: str) -> None:
        self._status_key = status_key

    def show(self, view: View, diagnostics: List[Diagnostic]):
        err_count = len([d for d in diagnostics if d.severity == 1])
        warn_count = len(diagnostics) - err_count
        view.set_status(self._status_key, f"Errors {err_count}, Warnings {warn_count}")

    def clear(self):
        for window in sublime.windows():
            for view in window.views():
                view.erase_status(self._status_key)


class ReportPanel(AbstractReporter):
    def __init__(self, panel_name: str) -> None:
        self._panel = OutputPanel(panel_name)

    def show(self, view: View, diagnostics: List[Diagnostic]):
        content = "\n".join([self.build_line(view, d) for d in diagnostics])
        self._panel.set_text(content)
        self._panel.show()

    def build_line(self, view: View, item: Diagnostic):
        short_name = Path(view.file_name()).name
        row, col = view.rowcol(item.region.begin())
        return f"{short_name}:{row+1}:{col} {item.message}"

    def clear(self):
        self._panel.destroy()
