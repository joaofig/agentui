import os
import uuid
from datetime import datetime

from dotenv import load_dotenv
from nicegui import app, context, ui
from nicemvvm.tools.user import record_user_activity
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import RedirectResponse

from src.dtos.user_account import UserAccountDTO, hash_password
from src.models.user_account import UserAccountModel
from src.repositories.postgres.pool import PostgresPool
from src.routes.document_thumbnail import router as document_thumbnail_router
from src.viewmodels.user_account import UserAccountViewModel
from src.views.admin.dialogs.password_dialog import PasswordDialog
from src.views.main_view import chat_view

# Top-level static routes like /favicon.ico must be unrestricted; otherwise the
# middleware redirects them to /login.
unrestricted_page_routes = {"/favicon.ico", "/login", "/static"}


@app.add_middleware
class AuthMiddleware(BaseHTTPMiddleware):
    """This middleware restricts access to all NiceGUI pages.

    It redirects the user to the login page if they are not authenticated.
    """

    async def dispatch(self, request: Request, call_next):
        last_activity_time = app.storage.user.get(
            "last_activity_time", datetime.now().isoformat()
        )
        last_activity_seconds = (
            datetime.now() - datetime.fromisoformat(last_activity_time)
        ).total_seconds()
        path = request.url.path
        if (
            app.storage.user.get("authenticated", False)
            and last_activity_seconds
            <= 5 * 60  # 5 minutes of inactivity sends you to the login page
            or path in unrestricted_page_routes
            or path.startswith("/_nicegui")
        ):
            record_user_activity()
            return await call_next(request)
        return RedirectResponse(f"/login?redirect_to={path}")


app.include_router(document_thumbnail_router)
app.on_startup(PostgresPool().open)
app.on_shutdown(PostgresPool().close)


async def change_password(user: UserAccountDTO) -> bool:
    vm = UserAccountViewModel()
    vm.copy(user)
    dialog = PasswordDialog(vm)
    result = await dialog.show()
    if result == "save":
        if vm.password_1 != vm.password_2:
            ui.notify("Passwords do not match", color="negative")
            return False
        user.pass_hash = hash_password(vm.password_1)
        user.change_pass = False
        vm.copy(user)
        await vm.save()
        return True
    return False


@ui.page("/login")
async def login(redirect_to: str = "/") -> RedirectResponse | None:
    if app.storage.user.get("authenticated", False):
        return RedirectResponse("/")

    last_login_time = app.storage.user.get("login_time", None)
    if last_login_time is not None:
        time_since_last_login = datetime.now() - last_login_time
        if time_since_last_login.total_seconds() > 5 * 60:  # 5 minutes
            ui.notify("You have been logged out due to inactivity.", color="negative")
            return RedirectResponse("/")

    async def try_login() -> None:
        model = UserAccountModel()
        pass_hash = hash_password(password.value or "")
        user: UserAccountDTO | None = await model.get_user(
            username.value or "user", pass_hash
        )

        if user is not None:
            app.storage.user.update(
                username=username.value,
                user_role=user.user_role,
                user_id=user.user_id,
                org_id=user.org_id,
                authenticated=True,
                login_time=datetime.now(),
            )

            username.value = ""
            password.value = ""
            if user.change_pass:
                if await change_password(user):
                    ui.notify("Password changed successfully", color="positive")
                    ui.navigate.to(
                        redirect_to
                    )  # go back to where the user wanted to go
                else:
                    ui.notify("Password change failed", color="negative")
                    ui.navigate.to("/login")
            else:
                ui.navigate.to(redirect_to)  # go back to where the user wanted to go
        else:
            ui.notify("Wrong username or password", color="negative")

    ui.label("AI Agent").classes("text-h2 text-center w-full")

    with ui.card().classes("absolute-center items-stretch"):
        username = (
            ui.input("User name")
            .props("autofocus")
            .on("keydown.enter", lambda: password.run_method("focus"))
        )
        password = ui.input("Password", password=True, password_toggle_button=True).on(
            "keydown.enter", try_login
        )
        ui.button("Log In", on_click=try_login)

    return None


def add_inactivity_timeout(timeout_seconds: float, on_timeout):
    """Redirects/logs out after `timeout_seconds` of no user activity."""
    ui.add_body_html(f"""
    <script>
    (function() {{
        let timer;
        function reset() {{
            clearTimeout(timer);
            timer = setTimeout(
                () => emitEvent('inactivity_timeout'), {timeout_seconds * 1000});
        }}
        ['mousemove', 'keydown', 'click', 'scroll', 'touchstart'].forEach(evt =>
            document.addEventListener(evt, reset, true));
        reset();
    }})();
    </script>
    """)
    ui.on("inactivity_timeout", on_timeout)
    app.storage.user.update(last_activity_time=datetime.now().isoformat())


def logout():
    app.storage.user.clear()
    ui.navigate.to("/login")


@ui.page("/chat")
def chat():
    chat_view()


@ui.page("/")
def index():
    ui.add_css("""
    .custom-scroll-area .q-scrollarea__content {
        padding: 0px 12px 0px 4px !important;
        gap: 0px !important;
    }
    .edit-view-field .q-field {
        padding-top: 4px !important;
    }
    .small-menu .q-item {
        min-height: 24px;
        padding: 4px 8px;
        font-size: 12px;
    }
    """)

    context.client.content.classes("p-0")
    ui.page_title("Document Agent")
    add_inactivity_timeout(300, logout)  # 5 minutes of inactivity
    chat_view()


app.add_static_file(
    local_file=os.path.join(
        os.path.dirname(__file__), "src/images", "support_agent_24dp_1F1F1F.png"
    ),
    url_path="/favicon.ico",
)
app.add_static_file(
    local_file=os.path.join(
        os.path.dirname(__file__), "static", "sw.js"
    ),
    url_path="/sw.js",
)
load_dotenv()
ui.run(
    host="0.0.0.0",
    port=int(os.environ.get("PORT", 8080)),
    favicon="/favicon.ico",
    title="AI Agent",
    reload=True,
    storage_secret=str(uuid.uuid4()),
)
