from nicegui import ui
from nicemvvm.tools.tasks import ManagedTasks

from src.services.mem_skill_store import MemSkillStore
from src.services.user import get_org_id
from src.views.chat_view import ChatView
from src.viewmodels.chat import ChatViewModel
from src.viewmodels.chat_threads import ChatThreadsViewModel
from src.views.chat_threads import ChatThreadsView


class ChatPanel:
    def __init__(self):

        with ui.splitter(value=10.0).classes("w-full h-full") as splitter:
            with splitter.before:
                threads_vm = ChatThreadsViewModel()
                ManagedTasks().create(threads_vm.load())
                ChatThreadsView(threads_vm)

            with splitter.after:
                skill_store = MemSkillStore(org_id=get_org_id())
                ManagedTasks().create(skill_store.load())
                chat_vm = ChatViewModel(skill_store)
                ChatView(chat_vm)
