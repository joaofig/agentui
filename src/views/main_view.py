from nicegui import app, ui
from nicemvvm.tools.tasks import ManagedTasks
from nicemvvm.tools.user import logout

from src.viewmodels.rag_document_list import RagDocumentListViewModel
from src.viewmodels.skill_list import SkillListViewModel
from src.views.admin.admin_panel import AdminPanel
from src.views.chat_panel import ChatPanel
from src.views.rag_doc_panel import RagDocumentPanel
from src.views.skill_panel import SkillPanel


def common_header() -> ui.column:
    with ui.column().classes("w-full h-screen") as container:
        with ui.row().classes("w-full flex-1"):
            with ui.button(icon='menu').classes("text-xs").props("padding=xs"):
                with ui.menu() as menu:
                    ui.menu_item("Chat", on_click=lambda: ui.navigate.to("/chat"))
                    ui.menu_item("Documents", on_click=lambda: ui.navigate.to("/docs"))
                    ui.menu_item("Skills", on_click=lambda: ui.navigate.to("/skills"))
                    ui.menu_item("Admin", on_click=lambda: ui.navigate.to("/admin"))
                    ui.separator()
                    ui.menu_item("Logout", on_click=logout)
        ui.separator()
        # with ui.row().classes("w-full flex-1 justify-end"):
        #     with ui.button(text="Logout", on_click=logout).classes("text-xs mr-4 mt-2").props("padding=xs"):
        #         ui.tooltip("Log Out")
    return container


def chat_view():
    with common_header():
        ChatPanel()


@ui.page("/docs")
def docs_view():
    with common_header():
        rag_doc_list_vm = RagDocumentListViewModel()
        RagDocumentPanel(rag_doc_list_vm)
        ManagedTasks().create(rag_doc_list_vm.call("load"))


@ui.page("/skills")
def skills_view():
    with common_header():
        skill_list_vm = SkillListViewModel()
        SkillPanel(skill_list_vm)
        ManagedTasks().create(skill_list_vm.call("load"))


@ui.page("/admin")
def admin_view():
    with common_header():
        user_role = app.storage.user.get("user_role", "User")
        if user_role == "Admin":
            AdminPanel()
