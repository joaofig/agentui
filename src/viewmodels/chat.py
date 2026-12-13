from typing import Any, cast

from haystack.dataclasses import ChatMessage, StreamingChunk
from haystack.skill_stores.types import SkillStore
from nicegui import binding
from nicemvvm.tools.observability import GridList
from nicemvvm.viewmodels.view_model import ViewModel

from src.dtos.chat_thread import ChatThreadDTO
from src.models.chat_thread import ChatThreadModel
from src.services.chat_agent import ChatAgent
from src.services.user import get_user_id

ChatThreadRepository = ChatThreadModel


@binding.bindable_dataclass
class ChatViewModel(ViewModel):
    def __init__(self, skill_store: SkillStore):
        super().__init__()

        self.thread = GridList()
        self.prompt: str = ""
        self.stream_text: str = ""
        self.stream_visible: bool = False
        self.reason_text: str = ""
        self.reason_visible: bool = False
        self.chat_agent = ChatAgent(skill_store)
        self.chat_agent.subscribe("stream_reply", self._on_stream_reply)
        self.chat_agent.subscribe("reply", self._on_final_reply)
        self.enabled: bool = True
        self.busy: bool = False

        self.repo = ChatThreadRepository()

        self.subscribe(
            channel="chat", message="select_thread", handler=self._on_thread_selected
        )
        self.subscribe(
            channel="chat", message="new_thread", handler=self._on_new_thread
        )

    async def _on_call(self, msg: str, **kwargs) -> Any:
        match msg:
            case "export_docx":
                chat_id = self.chat_agent.chat_id
                user_id = get_user_id()
                if chat_id and user_id:
                    return await self.repo.export_docx(chat_id, user_id)

            case "export_pdf":
                chat_id = self.chat_agent.chat_id
                user_id = get_user_id()
                if chat_id and user_id:
                    return await self.repo.export_pdf(chat_id, user_id)

            case "ask":
                if self.prompt:
                    self.enabled = False
                    self.busy = True
                    self.stream_text = ""
                    self.stream_visible = True
                    self.thread.append(ChatMessage.from_user(self.prompt))
                    await self.chat_agent.ask_async(self.prompt)
        return None

    async def _on_stream_reply(self, **kwargs):
        if "chunk" in kwargs:
            chunk = cast(StreamingChunk, kwargs["chunk"])
            if chunk:
                self.stream_text += chunk.content
                self.stream_visible = True

                if chunk.reasoning and chunk.reasoning.reasoning_text:
                    self.reason_text = chunk.reasoning.reasoning_text
                    self.reason_visible = True
                else:
                    self.reason_text = ""
                    self.reason_visible = False

    async def _on_final_reply(self, **kwargs):
        if "reply" in kwargs:
            reply = cast(ChatMessage, kwargs["reply"])
            if reply:
                self.thread.append(reply)
        self.prompt = ""
        self.enabled = True
        self.busy = False
        self.stream_text = ""
        self.stream_visible = False
        self.reason_text = ""
        self.reason_visible = False

        saved = await self.repo.save(self.chat_agent.thread)
        self.chat_agent.thread = ChatThreadDTO.from_dict(saved)
        await self.broadcast("chat_threads", "load")

    async def _on_thread_selected(self, **kwargs):
        if "thread" in kwargs:
            arg = cast(ChatThreadDTO, kwargs["thread"])
            if arg:
                thread = await self.repo.load(arg.chat_id, arg.user_id)
                if thread:
                    self.chat_agent.thread = thread
                    self.thread.replace(
                        [ChatMessage.from_dict(msg) for msg in (thread.content or [])]
                    )

    async def _on_new_thread(self, **kwargs):
        self.chat_agent.thread = ChatThreadDTO(user_id=get_user_id())
        self.thread.clear()
