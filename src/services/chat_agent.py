import asyncio
import os
from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import Annotated, Any

import pydantic_monty as pm
from dotenv import load_dotenv
from haystack.components.agents import Agent
from haystack.components.generators.chat import OpenAIChatGenerator
from haystack.dataclasses import ChatMessage, ChatRole, StreamingChunk
from haystack.skill_stores.types import SkillStore
from haystack.tools import SkillToolset, tool
from haystack.utils import Secret
from haystack_integrations.tools.monty import MontyPythonTool
from haystack_integrations.tools.monty.python_tool import _format_output
from nicemvvm.tools.messenger import Messenger
from nicemvvm.tools.user import get_user_name
from pydantic_monty import (
    CollectString,
    MontyCrashedError,
    MontyRuntimeError,
    MontySyntaxError,
    MontyTypingError,
)

from dtos.chat_thread import ChatThreadDTO
from services.chat_tools import get_current_time
from src.services.mojeek_search import create_mojeek_search_tool
from src.services.rag_service import RagService
from src.services.user import get_org_id, get_user_id

SYSTEM_PROMPT = (
    "\n"
    "You are a deep research assistant.\n"
    "You create comprehensive research reports to answer the user's questions.\n"
    "You use the 'web_search' tool to answer any questions about topics "
    "you don't know about.\n"
    "You perform multiple searches until you have the information you need "
    "to answer the question.\n"
    "Make sure you research different aspects of the question.\n"
    "Use markdown to format your response.\n"
    "When you use information from the websearch results, cite your sources "
    "using markdown links.\n"
    "Also search the local knowledge base, and cite your sources "
    "using markdown links.\n"
    "The markdown links should be formatted as "
    "'/api/organizations/{org_id}/rag-documents/{rag_doc_id}/download'.\n"
    "It is important that you cite accurately.\n"
    "You can run Python code using the `run_python` tool.\n"
    "This tool uses Pydantic's Monty Python tool (`https://pydantic.dev/docs/`), "
    "so it has limited Python support.\n"
)


class PythonTool(MontyPythonTool):
    def __init__(
        self,
        *,
        name: str = "run_python",
        description: str | None = None,
        resource_limits: pm.ResourceLimits | None = None,
        inputs: dict | None = None,
        external_lookup: dict[str, Any] | None = None,
        type_check: bool = False,
        type_check_stubs: str = "",
        max_output_chars: int = 20_000,
    ) -> None:
        super().__init__(
            name=name,
            description=description,
            resource_limits=resource_limits,
            type_check=type_check,
            max_output_chars=max_output_chars,
        )
        self.type_check_stubs = type_check_stubs
        self.inputs = inputs
        self.external_lookup = external_lookup

    def _invoke(self, code: str) -> str:
        pool = self._get_pool()
        collector = CollectString()
        result = None
        error = None
        try:
            with pool.checkout(
                limits=self._resource_limits,
                type_check=self._type_check,
                type_check_stubs=self.type_check_stubs,
            ) as session:
                result = session.feed_run(
                    code,
                    print_callback=collector,
                    inputs=self.inputs,
                    external_lookup=self.external_lookup,
                )
        except (MontySyntaxError, MontyRuntimeError, MontyTypingError) as e:
            error = e.display()
        except MontyCrashedError as e:
            # Code stuck inside a long-running builtin, such as a huge integer power,
            # can't be interrupted by the sandbox's own time limit; the pool then
            # kills the worker and replaces it.
            if e.timed_out:
                error = (
                    "TimeoutError: the code exceeded the time limit and the sandbox "
                    f"was stopped ({e})"
                )
            else:
                error = f"The sandbox process crashed and was restarted ({e})"
        return _format_output(
            output=collector.output,
            result=result,
            error=error,
            max_chars=self._max_output_chars,
        )


@tool
def retrieve_org_id() -> int:
    """Retrieve the organization ID for the current user."""
    return get_org_id()


@tool
def search_knowledge_base(
    query: Annotated[
        str,
        "The search query or keywords to look up in the remote PostgreSQL "
        "knowledge base.",
    ],
    limit: Annotated[
        int, "Maximum number of relevant document passages to retrieve (default: 5)"
    ] = 5,
) -> str:
    """Search for relevant documents and text chunks in the remote PostgreSQL
    database using hybrid vector and keyword search."""
    rag_service = RagService()
    org_id = get_org_id()
    return rag_service.search_and_format(org_id=org_id, query=query, limit=limit)


@tool
def list_knowledge_base_documents(
    limit: Annotated[
        int, "Maximum number of document entries to list (default: 20)"
    ] = 20,
) -> str:
    """List all documents currently indexed in the remote PostgreSQL database."""
    rag_service = RagService()
    org_id = get_org_id()
    return asyncio.run(rag_service.list_documents_formatted(org_id=org_id, limit=limit))


@tool
def get_document_details(
    document_id: Annotated[int, "The numeric ID of the document to inspect in detail."],
) -> str:
    """Retrieve all content chunks and page details for a specific document
    by its ID."""
    rag_service = RagService()
    return asyncio.run(
        rag_service.get_document_details_formatted(document_id=document_id)
    )


class ChatAgent:
    def __init__(self, skill_store: SkillStore):
        load_dotenv()
        self.messenger = Messenger()
        self.messages: list[ChatMessage] = [ChatMessage.from_system(SYSTEM_PROMPT)]
        self.task: asyncio.Task | None = None
        self.partial: list[str] = []
        self.org_id = get_org_id()
        self.user_id = get_user_id()
        self.chat_id = 0
        self.rag_service = RagService()
        self.skills_toolset = SkillToolset(skill_store)

        web_search = create_mojeek_search_tool(
            top_k=5,
            search_params={"lb": "EN", "lbb": 100, "dlen": 300},
            # allowed_domains=[".daimlertruck.com"],   # optional, max 25
            raise_on_failure=False,  # agent gets "No results found." instead of a crash
        )

        chat_generator = OpenAIChatGenerator(
            api_key=Secret.from_env_var("OPENAI_API_KEY"),
            model=os.getenv("AGENT_CHAT_MODEL") or "Qwen/Qwen3.8-27B",
            api_base_url=os.getenv("OPENAI_API_URL"),
            streaming_callback=self._streaming_callback,
        )
        monty_python = PythonTool()
        monty_python.warm_up()
        self.agent = Agent(
            chat_generator=chat_generator,
            tools=[
                monty_python,
                web_search,
                get_current_time,
                search_knowledge_base,
                list_knowledge_base_documents,
                get_document_details,
                self.skills_toolset,
            ],
            # max_agent_steps=10,
        )
        self.agent.warm_up()

    @property
    def thread(self) -> ChatThreadDTO:
        """Return the current thread with messages serialized for persistence.

        Returns:
            The agent's thread as a chat thread DTO.
        """
        return ChatThreadDTO(
            chat_id=self.chat_id,
            user_id=self.user_id,
            title=self.messages[0].text or "",
            content=[message.to_dict() for message in self.messages],
            updated_on=datetime.now().astimezone(),
            updated_by=get_user_name(),
        )

    @thread.setter
    def thread(self, thread: ChatThreadDTO) -> None:
        """Restore the agent's message history from a persisted thread.

        Args:
            thread: The thread DTO containing serialized message dictionaries.
        """
        self.chat_id = thread.chat_id
        self.user_id = thread.user_id
        self.messages = [
            ChatMessage.from_dict(message) for message in thread.content or []
        ]
        self.partial.clear()

    async def _streaming_callback(self, chunk: StreamingChunk) -> None:
        if chunk.content:
            self.partial.append(chunk.content)
        await self.messenger.broadcast("stream_reply", chunk=chunk)

    def subscribe(
        self, message: str, handler: Callable[..., None | Awaitable[None]]
    ) -> None:
        self.messenger.subscribe(message, handler)

    async def ask_async(self, prompt: str) -> None:
        user_msg = ChatMessage.from_user(prompt)
        self.messages.append(user_msg)
        self.partial.clear()
        self.task = asyncio.create_task(self.agent.run_async(messages=self.messages))

        try:
            if self.task:
                result = await self.task

                # result["messages"] holds the full turn: user msg, tool calls,
                # tool results and the final reply. Drop the system message, since
                # the Agent re-adds system_prompt on every run.
                self.messages = [
                    m for m in result["messages"] if not m.is_from(ChatRole.SYSTEM)
                ]

                await self.messenger.broadcast("reply", reply=self.messages[-1])

        except asyncio.CancelledError:
            cancel_message = ChatMessage.from_assistant(text="User interrupted.")
            await self.messenger.broadcast("reply", reply=cancel_message)

        # Keep the REPL alive on API/tool errors
        except Exception:  # noqa: BLE001
            self.messages.pop()

    def stop(self) -> None:
        if self.task and not self.task.done():
            self.task.cancel()
