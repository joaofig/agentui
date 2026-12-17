from nicegui import app, context, ui
from nicemvvm.tools.tasks import ManagedTasks
from nicemvvm.tools.user import add_inactivity_timeout, logout

from src.viewmodels.rag_document_list import RagDocumentListViewModel
from src.viewmodels.rag_evaluation_case_list import RagEvaluationCaseListViewModel
from src.viewmodels.skill_file_list import SkillFileListViewModel
from src.viewmodels.skill_list import SkillListViewModel
from src.views.admin.admin_panel import AdminPanel
from src.views.chat_panel import ChatPanel
from src.views.rag_doc_panel import RagDocumentPanel
from src.views.rag_evaluation_case_panel import RagEvaluationCasePanel
from src.views.skill_panel import SkillPanel


def common_header(title: str = "") -> ui.column:
    context.client.content.classes("p-0")
    page_title = f"Document Agent - {title}" if len(title) else "Document Agent"
    ui.page_title(page_title)
    add_inactivity_timeout(300, logout)  # 5 minutes of inactivity

    with ui.column().classes("w-full h-screen p-4") as container:
        with ui.row():
            with (
                ui.column(),
                ui.button(icon="menu").classes("text-xs").props("padding=xs"),
                ui.menu().props("dense"),
            ):
                ui.menu_item("Chat", on_click=lambda: ui.navigate.to("/chat")).props(
                    "dense"
                )
                ui.menu_item(
                    "Documents", on_click=lambda: ui.navigate.to("/docs")
                ).props("dense")
                ui.menu_item(
                    "Skills", on_click=lambda: ui.navigate.to("/skills")
                ).props("dense")
                ui.menu_item(
                    "Evaluation Cases",
                    on_click=lambda: ui.navigate.to("/evaluation-cases"),
                ).props("dense")
                ui.menu_item("Admin", on_click=lambda: ui.navigate.to("/admin")).props(
                    "dense"
                )
                ui.separator()
                ui.menu_item("Logout", on_click=logout).props("dense")
            with ui.column():
                ui.label(page_title).classes("font-bold text-xl")
        ui.separator()
    return container


def chat_view():
    with common_header("Chat"):
        ChatPanel()


@ui.page("/docs")
def docs_view():
    with common_header("Documents"):
        rag_doc_list_vm = RagDocumentListViewModel()
        RagDocumentPanel(rag_doc_list_vm)
        ManagedTasks().create(rag_doc_list_vm.call("load"))


@ui.page("/skills")
def skills_view():
    with common_header("Skills"):
        skill_list_vm = SkillListViewModel()
        skill_file_list_vm = SkillFileListViewModel()
        SkillPanel(skill_list_vm, skill_file_list_vm)
        ManagedTasks().create(skill_list_vm.call("load"))


@ui.page("/evaluation-cases")
def evaluation_cases_view():
    with common_header("RAGAS"):
        case_list_vm = RagEvaluationCaseListViewModel()
        RagEvaluationCasePanel(case_list_vm)
        ManagedTasks().create(case_list_vm.call("load"))


@ui.page("/admin")
def admin_view():
    with common_header("Admin"):
        user_role = app.storage.user.get("user_role", "User")
        if user_role == "Admin":
            AdminPanel()
