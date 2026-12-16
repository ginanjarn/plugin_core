import logging
from typing import Any, Dict

from ...lsprotocol.client import ApplyWorkspaceEditParams, ApplyWorkspaceEditResult
from ...utils import on_main_thread_then_return
from ..base_feature import BaseFeature
from ..workspace_updater import apply_workspace_edit

LOGGER = logging.getLogger(__name__)


class WorkspaceApplyEditMixin(BaseFeature):
    """
    Handle workspace/applyEdit requests from the server.

    Returns an ApplyWorkspaceEditResult-like dict:
      - applied: bool
      - failureReason: optional str (when applied is False)
      - failedChange: optional object (when available)
    """

    def fill_client_capabilities(self, capabilities: dict) -> None:
        super().fill_client_capabilities(capabilities)
        capabilities["workspace"].update(
            {
                "applyEdit": True,
                "workspaceEdit": {
                    "documentChanges": True,
                    "resourceOperations": ["create", "rename", "delete"],
                    "failureHandling": "abort",
                    "normalizesLineEndings": True,
                    "changeAnnotationSupport": {"groupsOnLabel": False},
                    "metadataSupport": False,
                    "snippetEditSupport": False,
                },
            }
        )

    @on_main_thread_then_return
    def handle_apply_workspace_edit_request(
        self, context: Dict[str, Any], params: ApplyWorkspaceEditParams
    ) -> ApplyWorkspaceEditResult:

        result = {"applied": False}
        if not isinstance(params, dict):
            raise ValueError("Invalid params type: %s" % type(params))

        edit = params.get("edit")
        if not edit:
            raise ValueError("Missing 'edit' in params")

        try:
            # apply_workspace_edit is expected to raise on failure
            apply_workspace_edit(self.session, self.client_options, edit)

        except Exception as err:
            LOGGER.error("applyWorkspaceEdit failed: %s", err, exc_info=True)
            reason = str(err) or "Unknown error applying workspace edit"
            result["failureReason"] = reason
        else:
            LOGGER.debug("applyWorkspaceEdit applied successfully")
            result["applied"] = True

        return result
