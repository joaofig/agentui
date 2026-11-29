from nicegui import ui
from nicegui.observables import ObservableList
from nicemvvm.tools.tasks import ManagedTasks
from nicemvvm.viewmodels.view_model import ViewModel
from nicemvvm.views.view import View

from src.dtos.chat_thread import ChatThreadDTO
from src.views.dialogs.delete_warning_dialog import DeleteWarningDialog


class ChatThreadsView(View):
    def __init__(self, vm: ViewModel):
        super().__init__(vm)

        self.threads = self.vm.get("threads")
        if isinstance(self.threads, ObservableList):
            self.threads.on_change(self._update_list)

        with ui.column().classes("w-full h-full"):
            with (
                ui.button("New", icon="add", on_click=self._new_thread)
                .classes("text-xs")
                .props("no-caps")
            ):
                ui.tooltip("New Session")
            ui.separator()
            self.chat_list = ui.list().classes("h-full w-full")

    def _update_list(self):
        self.chat_list.clear()

        with self.chat_list:
            for thread in self.threads:
                with ui.item(
                    on_click=lambda: self._on_select_thread(thread)
                ):
                    with ui.item_section():
                        ui.item_label(thread.title).classes("truncate")
                    # with ui.item_section().props("side"):
                    #     ui.icon("menu")
                    with ui.context_menu():
                        ui.menu_item(
                            "Delete",
                            on_click=lambda: self._delete_thread(thread),
                        )

    async def _new_thread(self):
        await self.vm.call("new")

    async def _select_thread(self, thread: ChatThreadDTO):
        await self.vm.call("select", thread=thread)

    def _on_select_thread(self, thread: ChatThreadDTO):
        ManagedTasks().create(self.vm.call("select", thread=thread))

    async def _delete_thread(self, thread: ChatThreadDTO):
        confirm = DeleteWarningDialog(
            f"Are you sure you want to delete the session '{thread.title}'?"
        )
        if confirm.show() == "delete":
            await self.vm.call("delete", thread=thread)
