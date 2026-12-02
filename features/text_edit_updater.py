from collections import namedtuple
from dataclasses import asdict
from pathlib import Path
from typing import List

import sublime

from ..document import TextChange
from ..lsprotocol.lsprotocol import TextEdit
from ..options import ClientOptions
from ..session import Session

PathStr = str
LineCharacter = namedtuple("LineCharacter", ["line", "character"])


class TextEditUpdater:

    def __init__(self, session: Session, options: ClientOptions):
        self.session = session
        self.options = options

    def apply_text_edits(self, file_name: str, edits: List[TextEdit]):
        text_changes = [rpc_to_textchange(c) for c in edits]
        if document := self.session.get_document_with_name(file_name):
            view = document.view
            self._apply_view_changes(view, text_changes)
            view.run_command("save")
        else:
            TextFile(file_name).apply_text_changes(text_changes)

    def _apply_view_changes(self, view: sublime.View, text_changes: List[TextChange]):
        view.run_command(
            "plugin_core_apply_text_changes",
            {"changes": [asdict(c) for c in text_changes]},
        )


def apply_text_edits(
    session: Session, options: ClientOptions, file_name: str, edits: List[TextEdit]
) -> None:
    """apply text_edits"""
    TextEditUpdater(session, options).apply_text_edits(file_name, edits)


def rpc_to_textchange(change: TextEdit) -> TextChange:
    """"""
    return TextChange(
        LineCharacter(**change["range"]["start"]),
        LineCharacter(**change["range"]["end"]),
        change["newText"],
        None,
    )


class TextFile:

    def __init__(self, file_name: PathStr) -> None:
        self.path = Path(file_name)

    def apply_text_changes(self, text_changes: List[TextChange]) -> None:
        try:
            old_text = self.path.read_text()
        except FileNotFoundError:
            old_text = ""

        new_text = self._apply_text_changes(old_text, text_changes)
        self.path.write_text(new_text)

    def _apply_text_changes(self, source: str, text_changes: List[TextChange]) -> str:
        line_end = "\n"
        lines = source.split(line_end)

        # Apply text_changes from last to begin to ensure text changes don't
        # break change location
        sorted_changes = sorted(
            text_changes, key=lambda change: change.start, reverse=True
        )
        for change in sorted_changes:
            srow, scol = change.start
            erow, ecol = change.end

            insert = lines[srow][:scol] + change.text + lines[erow][ecol:]
            lines = lines[:srow] + [insert] + lines[erow + 1 :]

        return line_end.join(lines)
