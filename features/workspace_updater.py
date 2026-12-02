from pathlib import Path
from typing import Dict, List, Union

import sublime

from ..lsprotocol.lsprotocol import (
    CreateFile,
    DeleteFile,
    DocumentUri,
    RenameFile,
    TextDocumentEdit,
    TextEdit,
    WorkspaceEdit,
)
from ..options import ClientOptions
from ..session import Session
from ..uri import uri_to_path
from .text_edit_updater import apply_text_edits


class WorkspaceUpdater:
    """Workspace Updater"""

    def __init__(self, session: Session, options: ClientOptions):
        self.session = session
        self.options = options

    def apply(self, edit: WorkspaceEdit):
        if changes := edit.get("changes"):
            self._apply_changes(changes)
        if document_changes := edit.get("documentChanges"):
            self.apply_document_changes(document_changes)

    def _apply_changes(self, changes: Dict[DocumentUri, List[TextEdit]]):
        for uri, edits in changes.items():
            file_name = uri_to_path(uri)
            apply_text_edits(self.session, self.options, file_name, edits)

    def apply_document_changes(
        self, changes: List[Union[TextDocumentEdit, CreateFile, RenameFile, DeleteFile]]
    ):
        for change in changes:
            if "kind" in change:
                # CreateFile | RenameFile | DeleteFile
                self._apply_resource_change(change)
            else:
                # TextDocumentEdit
                self._apply_text_document_edit(change)

    def _apply_resource_change(self, resource_changes: dict) -> None:
        resource_change_map = {
            "create": self._create_file,
            "rename": self._rename_file,
            "delete": self._delete_file,
        }
        kind = resource_changes["kind"]
        resource_change_map[kind](resource_changes)

    def _apply_text_document_edit(self, text_document_edit: TextDocumentEdit):
        file_name = uri_to_path(text_document_edit["textDocument"]["uri"])
        edits = text_document_edit["edits"]
        apply_text_edits(self.session, self.options, file_name, edits)

    @staticmethod
    def _create_file(resource_changes: CreateFile):
        file_name = uri_to_path(resource_changes["textDocument"]["uri"])
        Path(file_name).touch(exist_ok=True)

    @staticmethod
    def _rename_file(resource_changes: RenameFile):
        old = uri_to_path(resource_changes["oldUri"])
        new = uri_to_path(resource_changes["newUri"])
        Path(old).rename(new)

        window = sublime.active_window()
        active_view = window.active_view()

        if not window.find_open_file(old):
            # document not opened
            return

        for view in [v for v in window.views() if v.file_name() == old]:
            view.close()

        window.open_file(new)
        # refocus to active view
        if active_view.file_name() != old:
            window.focus_view(active_view)

    @staticmethod
    def _delete_file(resource_changes: DeleteFile):
        file_name = uri_to_path(resource_changes["textDocument"]["uri"])
        Path(file_name).unlink()

        window = sublime.active_window()
        # close opened view
        for view in [v for v in window.views() if v.file_name() == file_name]:
            view.close()


def apply_workspace_edit(
    session: Session, options: ClientOptions, edit: WorkspaceEdit
) -> None:
    """apply workspace_edit"""
    WorkspaceUpdater(session, options).apply(edit)
