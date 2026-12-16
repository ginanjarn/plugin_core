from queue import Queue
from typing import Any, Dict, List, Optional, Union

import sublime

from ...lsprotocol.client import (
    LogMessageParams,
    MessageActionItem,
    ShowMessageParams,
    ShowMessageRequestParams,
)
from ...utils import on_main_thread, on_main_thread_then_return
from ..base_feature import BaseFeature

# LSP MessageType: 1 = Error, 2 = Warning, 3 = Info, 4 = Log
_MESSAGE_TYPE_NAME = {
    1: "ERROR",
    2: "WARNING",
    3: "INFO",
    4: "LOG",
}


class WindowMessageMixin(BaseFeature):
    """Handle LSP window messages and show them in Sublime with sensible UI mapping."""

    def fill_client_capabilities(self, capabilities: dict) -> None:
        super().fill_client_capabilities(capabilities)
        capabilities["window"].update(
            {
                "showMessage": {
                    "messageActionItem": {"additionalPropertiesSupport": False}
                }
            }
        )

    @on_main_thread
    def handle_log_message_notification(
        self, context: Dict[str, Any], params: LogMessageParams
    ) -> None:
        """Print server log messages to console with severity label."""
        try:
            msg_type = params.get("type", 4)
            text = params.get("message", "")
            label = _MESSAGE_TYPE_NAME.get(msg_type, "LOG")
            # Print to console for persistent debugging
            print(f"[LSP {label}] {text}")
        except Exception as e:
            print(f"[LSP LogMessage] Failed to handle log message: {e}")

    @on_main_thread
    def handle_show_message_notification(
        self, context: Dict[str, Any], params: ShowMessageParams
    ) -> None:
        """Show messages to the user."""

        try:
            msg_type = params["type"]
            text = params["message"]
            label = _MESSAGE_TYPE_NAME.get(msg_type, "INFO")
            message = f"LSP {label.title()}: {text}"

            # Choose UI based on severity
            if msg_type == 1:
                sublime.error_message(message)
            elif msg_type == 2:
                sublime.message_dialog(message)
            else:
                sublime.status_message(message)

        except Exception as e:
            print(f"[LSP ShowMessage] Failed to display message: {e}")

    @on_main_thread_then_return
    def handle_show_message_request(
        self, context: dict, params: ShowMessageRequestParams
    ) -> Union[MessageActionItem, None]:
        """Show message to user and prompt user action."""

        try:
            msg_type = params["type"]
            text = params["message"]
            actions: Optional[List[Dict[str, Any]]] = params.get("actions")
            label = _MESSAGE_TYPE_NAME.get(msg_type, "INFO")

            if not actions:
                message = f"LSP {label}: {text}"
                if msg_type in {1, 2}:
                    sublime.message_dialog(message)
                else:
                    sublime.status_message(message)
                return None

            message = "\n\n".join([text, "Select actions?"])
            title = f"LSP {label.title()}"
            select_action = sublime.ok_cancel_dialog(message, "Select", title)
            if select_action:
                item_queue = Queue()
                # Build display list for quick panel
                items = [a.get("title", str(a)) for a in actions]

                def on_done(index: int) -> None:
                    if index < 0:
                        item_queue.put(None)
                    else:
                        item_queue.put(actions[index])

                # Show quick panel on main thread
                window = sublime.active_window()
                window.show_quick_panel(items, on_done, placeholder="Select action")

                # Return selected action
                return item_queue.get()
            return None

        except Exception as e:
            print(f"[LSP ShowMessageRequest] Failed to display message: {e}")
            return None
