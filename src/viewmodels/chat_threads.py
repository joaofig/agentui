from typing import Any

from loguru import logger
from nicegui import binding
from nicemvvm.tools.observability import GridList
from nicemvvm.viewmodels.view_model import ViewModel

from src.models.chat_thread import ChatThreadModel
from src.services.user import get_user_id

ChatThreadRepository = ChatThreadModel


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
            case "new":
                await self.broadcast("chat", "new_thread")

            case "load":
                await self.load()

            case "select":
                chat_id = kwargs.get("chat_id", 0)
                user_id = kwargs.get("user_id", 0)
                logger.info(
                    f"Selecting thread with chat_id={chat_id} and user_id={user_id}"
                )
                if chat_id and user_id:
                    thread = await self.repo.load(chat_id, user_id)
                    await self.broadcast("chat", "select_thread", thread=thread)

            case "delete":
                chat_id = kwargs.get("chat_id", 0)
                if chat_id and self.user_id:
                    await self.repo.delete(chat_id, self.user_id)
                    await self.load()
                    await self.broadcast("chat", "delete_thread", chat_id=chat_id)

        return None
