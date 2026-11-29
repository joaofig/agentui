from typing import Any

from nicegui import binding
from nicemvvm.tools.observability import GridList
from nicemvvm.viewmodels.view_model import ViewModel

from src.repositories.postgres.chat_thread import ChatThreadRepository
from src.services.user import get_user_id


@binding.bindable_dataclass
class ChatThreadsViewModel(ViewModel):
    def __init__(self):
        super().__init__()
        self.threads = GridList()
        self.repo = ChatThreadRepository()
        self.user_id = get_user_id()

        self.subscribe(channel="chat_threads", message="load", handler=self.load)

    async def load(self):
        threads = await self.repo.list(self.user_id)
        self.threads.replace(threads)

    async def _on_call(self, msg: str, **kwargs) -> Any:
        match msg:
            case "load":
                await self.load()
            case "select":
                thread = kwargs.get("thread")
                if thread:
                    await self.broadcast("chat", "select_thread", thread=thread)
        return None
