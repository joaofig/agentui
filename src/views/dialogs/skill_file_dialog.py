from typing import Any

from nicegui import events, ui
from nicemvvm.viewmodels.view_model import ViewModel
from nicemvvm.views.view import View


def _positive_id(value: Any) -> int:
    """Return a positive integer ID, or zero when the value is invalid.

    Args:
        value: Candidate ID value.

    Returns:
        A positive ID when the value is a whole number above zero.
    """
    if isinstance(value, bool):
        return 0
    try:
        number = float(value)
    except TypeError, ValueError, OverflowError:
        return 0
    return int(number) if number.is_integer() and number > 0 else 0


class SkillFileDialog(View):
    """Dialog for creating or editing a file attached to a skill."""

    def __init__(self, vm: ViewModel) -> None:
        """Build the skill-file editor and connect it to the supplied model.

        Args:
            vm: Skill-file view model that backs the dialog fields.
        """
        super().__init__(vm)

        with ui.dialog() as dialog, ui.card().classes("w-120"):
            with ui.row().classes("w-full bg-gray-200 p-2"):
                ui.label("Skill File Details").classes("text-base")

            ui.input(label="Path").classes("w-full").props("dense").bind_value(
                vm, "path"
            )
            ui.input(label="MIME Type").classes("w-full").props("dense").bind_value(
                vm, "mime"
            )
            self.upload_label = ui.label(
                "Existing content will be retained unless replaced."
                if _positive_id(vm.get("skill_file_id", 0))
                else "No file content selected."
            ).classes("text-sm")
            ui.upload(
                label="Upload file content",
                on_upload=self._on_upload,
                auto_upload=True,
                multiple=False,
            ).classes("w-full")

            with ui.row():
                ui.button("Save", on_click=self.save).props("no-caps")
                ui.button("Cancel", on_click=lambda: dialog.submit("cancel")).props(
                    "no-caps"
                )
            self.dialog = dialog

    async def _on_upload(self, event: events.UploadEventArguments) -> None:
        """Read uploaded bytes without decoding or replacing content on error.

        Args:
            event: NiceGUI upload event containing the uploaded file.
        """
        try:
            content = await event.file.read()
        except Exception:
            ui.notify("The uploaded skill file could not be read.", type="negative")
            return
        if not isinstance(content, bytes):
            ui.notify("The uploaded skill file could not be read.", type="negative")
            return

        self.vm.set("content", content)
        self.upload_label.set_text(f"Uploaded {event.file.name}")

    async def save(self) -> None:
        """Validate file metadata and persist before closing the dialog."""
        path = self.vm.get("path", "")
        skill_id = _positive_id(self.vm.get("skill_id", 0))
        org_id = _positive_id(self.vm.get("org_id", 0))
        if not isinstance(path, str) or not path.strip():
            ui.notify("File path is required.", type="negative")
            return
        if not skill_id or not org_id:
            ui.notify("A valid skill and organization are required.", type="negative")
            return

        self.vm.set("path", path.strip())
        try:
            await self.vm.call("save")
        except Exception as ex:
            ui.notify(f"The skill file could not be saved: {ex}", type="negative")
            return
        self.dialog.submit("save")

    async def show(self) -> str | None:
        """Display the dialog and return the submitted action.

        Returns:
            The submitted action, or None if the dialog was dismissed.
        """
        return await self.dialog
