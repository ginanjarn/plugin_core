import logging
import threading
import time
from collections import defaultdict
from functools import wraps
from typing import Any, Dict, List, Optional, Set

import sublime
import sublime_plugin
from sublime import View

from .client import Client
from .document import TextChange
from .features.document_updater import _ApplyTextChangesCommandMixin
from .options import ClientOptions, ServerOptions
from .utils import debounce

LOGGER = logging.getLogger(__name__)


class ScopeSelector(str):
    """Sublime Text scope selector.
    E.g.: source.python, source.c, text.html
    """


class Point(int):
    """"""


COMMAND_MAP: Dict[ScopeSelector, ClientCommand] = defaultdict(lambda: None)


def get_lang_selector(view: View) -> ScopeSelector:
    return view.scope_name(0).split()[0]


def get_client_command(view: View) -> Optional[ClientCommand]:
    """"""
    if not view.file_name():
        return None
    return COMMAND_MAP[get_lang_selector(view)]


def register_language_client(selector: ScopeSelector, lc: LanguageClient) -> None:
    """"""
    # Some server support multiple selectors.
    # For example clangd suport "source.c, source.c++"
    for sel in [s.strip() for s in selector.split(",")]:
        if not sel.startswith(("text", "source")):
            raise ValueError("Selector must start with 'text' or 'source'")
        COMMAND_MAP[sel] = ClientCommand(lc)


def unregister_language_client(selector: ScopeSelector) -> None:
    """"""
    try:
        del COMMAND_MAP[selector]
    except KeyError:
        pass


def ignore_if_not_connected(method):
    @wraps(method)
    def inner(self, *args, **kwargs):
        if not self.client.transport.is_connected():
            return None
        return method(self, *args, **kwargs)

    return inner


def ignore_if_not_ready(method):
    @wraps(method)
    def inner(self, *args, **kwargs):
        if not self.client.is_ready():
            return None
        return method(self, *args, **kwargs)

    return inner


class LanguageClient(Client):
    """Language Client"""

    def __init__(
        self,
        name: str,
        server_options: ServerOptions,
        client_options: ClientOptions,
    ) -> None:
        super().__init__(name, server_options, client_options)


class ClientCommand:
    """Client Command Interface"""

    def __init__(self, client: LanguageClient) -> None:
        self.client = client

        self._run_lock = threading.Lock()
        self._fail_start_count = 0
        self._next_start_time = 0.0

    @debounce(5)
    def start_server(self, view: View):
        if self.client.is_ready():
            return

        thread = threading.Thread(target=self._start_server_task, args=(view,))
        thread.start()

    def _start_server_task(self, view: View):
        if self._run_lock.locked():
            return

        # prevent often failed start
        now = time.monotonic()
        if now < self._next_start_time:
            return

        with self._run_lock:
            try:
                self.client.start_server()
                self.client.connect()

            except Exception as err:
                print("Start server error:", err)
                # failed, set next try
                self._fail_start_count += 1
                self._next_start_time = now + (10 * self._fail_start_count)

            else:
                # server running
                self._fail_start_count = 0

                self.client.initialize(view)
                self.client.wait_initialized()
                self.client.textdocument_didopen(view)

    @ignore_if_not_connected
    def terminate_server(self, view: View):
        self.client.shutdown()

    @ignore_if_not_connected
    def initialize(self, view: View):
        self.client.initialize(view)

    @ignore_if_not_ready
    def document_didopen(self, view: View) -> None:
        self.client.textdocument_didopen(view)

    @ignore_if_not_ready
    def document_didopen_reload(self, view: View) -> None:
        self.client.textdocument_didopen(view, reload=True)

    @ignore_if_not_ready
    def document_didsave(self, view: View) -> None:
        self.client.textdocument_didsave(view)

    @ignore_if_not_ready
    def document_didclose(self, view: View) -> None:
        self.client.textdocument_didclose(view)

    @ignore_if_not_ready
    def document_didchange(self, view: View, changes: List[sublime.TextChange]) -> None:
        # Convert Sublime TextChange to our TextChange dataclass safely
        converted = [self.convert_text_change(c) for c in changes]
        self.client.textdocument_didchange(view, converted)

    def convert_text_change(self, c: sublime.TextChange):
        start = (c.a.row, c.a.col)
        end = (c.b.row, c.b.col)
        return TextChange(start, end, c.str, c.len_utf8)

    @debounce(1.0)
    @ignore_if_not_ready
    def document_hover(
        self, view: View, point: int, hover_zone: sublime.HoverZone
    ) -> None:
        # Pointer may hover on inactive view. Sync opened document to server.
        if view != sublime.active_window().active_view():
            self.client.textdocument_didopen(view)

        row, col = view.rowcol(point)
        self.client.textdocument_hover(view, row, col)

    @ignore_if_not_ready
    def document_completion(
        self, view: View, prefix: str, locations: List[int]
    ) -> Optional[sublime.CompletionList]:
        location = min(locations)

        if self.client.completion_result_available():
            items = self.client.pop_completions()
            if (not items) or self._is_completion_context_changed(
                view, self.completion_trigger_point, location
            ):
                self.hide_completions(view)
                return None
            return sublime.CompletionList(items, flags=sublime.INHIBIT_WORD_COMPLETIONS)

        self.hide_completions(view)
        self.completion_trigger_point = location
        row, col = view.rowcol(location)
        self.client.textdocument_completion(view, row, col)
        return None

    def _is_completion_context_changed(
        self, view: sublime.View, old: int, new: int
    ) -> bool:
        """Check if completion context has changed."""
        if old == new:
            return False
        word = view.word(old)
        return not (new in word and view.substr(word).isidentifier())

    def hide_completions(self, view: sublime.View) -> None:
        view.run_command("hide_auto_complete")

    @ignore_if_not_ready
    def document_code_action(self, view: View, kinds: List[str] = None):
        self.client.textdocument_codeaction(view, view.sel()[0], kinds)

    @ignore_if_not_ready
    def document_definition(self, view: View) -> None:
        self.client.textdocument_definition(view)

    @ignore_if_not_ready
    def document_formatting(self, view: View) -> None:
        self.client.textdocument_formatting(view)

    @ignore_if_not_ready
    def document_prepare_rename(self, view: View) -> None:
        self.client.textdocument_preparerename(view)

    @ignore_if_not_ready
    def document_rename(self, view: View, row: int, column: int, new_name: str) -> None:
        self.client.textdocument_rename(view, row, column, new_name)

    @debounce(1.0)
    @ignore_if_not_ready
    def document_signature_help(self, view: View) -> None:
        self.client.textdocument_signaturehelp(view)

    @ignore_if_not_ready
    def document_symbol(self, view: View) -> None:
        self.client.textdocument_symbol(view)

    @ignore_if_not_ready
    def document_references(self, view: View) -> None:
        self.client.textdocument_references(view)

    @ignore_if_not_ready
    def workspace_execute_command(self, view: View, command: Dict[str, Any]) -> None:
        self.client.workspace_executecommand(command)


class PluginCoreEventListener(sublime_plugin.EventListener):

    def on_activated(self, view: View):
        if command := get_client_command(view):
            command.start_server(view)
            command.document_didopen(view)

    def on_reload_async(self, view: View):
        if command := get_client_command(view):
            command.document_didopen_reload(view)

    def on_post_save(self, view: View):
        if command := get_client_command(view):
            command.document_didsave(view)

    def on_close(self, view: View):
        if command := get_client_command(view):
            command.document_didclose(view)

    def on_query_completions(
        self, view: View, prefix: str, locations: List[Point]
    ) -> Optional[sublime.CompletionList]:
        if command := get_client_command(view):
            return command.document_completion(view, prefix, locations)

    def on_hover(self, view: View, point: Point, hover_zone: sublime.HoverZone):
        if hover_zone != sublime.HoverZone.TEXT:
            return
        if command := get_client_command(view):
            command.document_hover(view, point, hover_zone)

    _signature_trigger_characters: Set[str]
    insert_commands = frozenset({"insert", "insert_snippet", "insert_completion"})

    def on_modified_async(self, view: View) -> None:
        # Only react to insert-like commands to avoid triggering on non-insert edits
        name, *_ = view.command_history(0, True)
        if name not in self.insert_commands:
            return

        # only show in function call
        point = view.sel()[0].begin()
        if not view.match_selector(point, "meta.function-call"):
            return
        if view.is_popup_visible():
            return
        if command := get_client_command(view):
            command.document_signature_help(view)


class PluginCoreTextChangeListener(sublime_plugin.TextChangeListener):

    def on_text_changed(self, changes: List[sublime.TextChange]):
        view = self.buffer.primary_view()
        if command := get_client_command(view):
            command.document_didchange(view, changes)


class PluginCoreApplyTextChangesCommand(
    _ApplyTextChangesCommandMixin, sublime_plugin.TextCommand
):
    def run(self, edit: sublime.Edit, changes: dict):
        self.apply_text_change(edit, changes)


class PluginCoreTextCommand(sublime_plugin.TextCommand):

    def run(
        self, edit: sublime.Edit, action: str, event: Optional[dict] = None, **kwargs
    ):
        command = get_client_command(self.view)
        if command is None:
            return

        action_map = {
            "start_server": command.start_server,
            "terminate_server": command.terminate_server,
            "initialize": command.initialize,
            "document_code_action": command.document_code_action,
            "document_signature_help": command.document_signature_help,
            "document_formatting": command.document_formatting,
            "document_definition": command.document_definition,
            "document_prepare_rename": command.document_prepare_rename,
            "document_rename": command.document_rename,
            "document_symbol": command.document_symbol,
            "document_references": command.document_references,
            "workspace_execute_command": command.workspace_execute_command,
        }

        try:
            runner = action_map[action]
        except KeyError:
            print("Expected actions:", list(action_map.keys()))
            return

        self.move_selection(event, action)
        try:
            runner(self.view, **kwargs)
        except Exception as err:
            LOGGER.exception("command error: %s", err, exc_info=True)

    def move_selection(self, event: Optional[dict], action: str) -> None:
        if not event:
            return
        text_point = event.get("text_point")
        if text_point is None:
            return

        view_sel = self.view.sel
        selection = view_sel()[0]
        if action == "document_code_action" and selection.contains(text_point):
            return

        view_sel().clear()
        view_sel().add(text_point)

    ACTION_CAPABILITY_MAP = defaultdict(
        lambda: None,
        {
            "document_code_action": "codeActionProvider",
            "document_signature_help": "signatureHelpProvider",
            "document_formatting": "documentFormattingProvider",
            "document_definition": "definitionProvider",
            "document_prepare_rename": "renameProvider",
            "document_rename": "renameProvider",
            "document_symbol": "documentSymbolProvider",
        },
    )

    def is_visible(self, action: str = "", **kwargs) -> bool:
        command = get_client_command(self.view)
        if not command:
            return False

        client = command.client
        if not client.is_ready():
            return False

        required_capability = self.ACTION_CAPABILITY_MAP[action]
        if not required_capability:
            return True
        return required_capability in client.session.server_capabilities

    def want_event(self) -> bool:
        return True
