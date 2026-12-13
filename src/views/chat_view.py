from typing import cast

from nicegui import ui
from nicemvvm.viewmodels.view_model import ViewModel
from nicemvvm.views.view import View

from src.views.thread_view import ChatThreadView
from views.dialogs.export_format_dialog import ExportFormatDialog


class ChatView(View):
    # _md_bound: bool = False

    def __init__(self, vm: ViewModel):
        super().__init__(vm)

        with (
            ui.column().classes("w-full h-full"),
            ui.splitter(horizontal=True, value=80).classes("w-full h-full") as splitter,
        ):
            with splitter.before, ui.row().classes("w-full h-full"):
                self.chat_thread = ChatThreadView(vm, "w-full h-full")

            with splitter.after, ui.row().classes("w-full h-full"):
                with ui.column().classes("flex-1 h-full pl-4"):
                    ui.textarea("").classes("w-full h-full").on(
                        "keydown.enter", self._send_prompt
                    ).props("clearable autofocus").bind_value(
                        vm, "prompt"
                    ).bind_enabled_from(vm, "enabled")
                # .props("clearable autofocus hide-bottom-space dense borderless") \
                with ui.column().classes("flex-none"):
                    ui.button("Submit", on_click=self._send_prompt).classes("m-4")
                    ui.spinner(size="lg").bind_visibility_from(vm, "busy")
                    ui.button("Export", on_click=self._export_thread).classes("m-4")

    async def _send_prompt(self):
        await self.vm.call("ask")

    async def _export_thread(self):
        dialog = ExportFormatDialog()
        result = await dialog.show()
        match result:
            case "docx":
                document: bytes = cast(bytes, await self.vm.call("export_docx"))
                ui.download.content(document, filename="chat_thread.docx")
            case "pdf":
                document: bytes = cast(bytes, await self.vm.call("export_pdf"))
                ui.download.content(document, filename="chat_thread.pdf")



