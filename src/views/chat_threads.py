from functools import partial

from nicegui import ui
from nicegui.events import ClickEventArguments
from nicegui.observables import ObservableList
from nicemvvm.viewmodels.view_model import ViewModel
from nicemvvm.views.view import View

from src.views.dialogs.delete_warning_dialog import DeleteWarningDialog


class ChatThreadsView(View):
    def __init__(self, vm: ViewModel):
        super().__init__(vm)

        self.chat_id: int = 0

        with ui.column().classes("w-full h-full"):
            with (
                ui.button("New", icon="add", on_click=self._new_thread)
                .classes("text-xs")
                .props("no-caps")
            ):
                ui.tooltip("New Session")
            ui.separator()

            self.chat_list = ui.list().classes("h-full w-full")
            self.threads = self.vm.get("threads")
            if isinstance(self.threads, ObservableList):
                self.threads.on_change(self._update_list)

    def _update_list(self):
        if self.chat_list.descendants(include_self=False):
            self.chat_list.clear()

        with self.chat_list:
            for thread in self.threads:
                with ui.item(
                    on_click=partial(
                        self._on_select_thread,
                        chat_id=thread.chat_id,
                        user_id=thread.user_id,
                    )
                ).props("dense") as list_item:
                    list_item.on(
                        "contextmenu",
                        partial(self._on_context_menu, chat_id=thread.chat_id),
                    )
                    with ui.item_section():
                        ui.item_label(thread.title).classes("truncate")

                        if thread.chat_id == self.chat_id:
                            list_item.classes(add="bg-sky-200")
                        else:
                            list_item.classes(remove="bg-sky-200")
            with ui.context_menu():
                ui.menu_item("New", on_click=self._new_thread).props("dense")
                ui.menu_item("Delete", on_click=self._delete_thread).props("dense")

    async def _new_thread(self):
        await self.vm.call("new")

    async def _on_select_thread(self, chat_id: int, user_id: int):
        self.chat_id = chat_id
        await self.vm.call("select", chat_id=chat_id, user_id=user_id)
        self._update_list()
        # ManagedTasks().create(
        #     self.vm.call("select", chat_id=chat_id, user_id=user_id)
        # )

    async def _delete_thread(self, args: ClickEventArguments):
        confirm = DeleteWarningDialog("Are you sure you want to delete the thread?")
        if await confirm.show() == "delete":
            await self.vm.call("delete", chat_id=self.chat_id)

    def _on_context_menu(self, chat_id: int):
        self.chat_id = chat_id
