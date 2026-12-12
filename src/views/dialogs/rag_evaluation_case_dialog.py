from typing import Any

from nicegui import events, ui
from nicemvvm.viewmodels.view_model import ViewModel
from nicemvvm.views.view import View


class RagEvaluationCaseDialog(View):
    """Dialog for creating or editing a RAG evaluation case."""

    def __init__(self, vm: ViewModel) -> None:
        """Build the case editor and connect its fields to the view model.

        Args:
            vm: Case view model that backs the dialog fields.
        """
        super().__init__(vm)
        self.reference_contexts_enabled = vm.get("reference_contexts") is not None
        contexts = vm.get("reference_contexts")
        self.context_values = [] if contexts is None else list(contexts)
        self.context_inputs: list[Any] = []

        with ui.dialog() as dialog, ui.card().classes("w-120"):
            with ui.row().classes("w-full bg-gray-200 p-2"):
                ui.label("Evaluation Case Details").classes("text-base")

            ui.input(label="Title").classes("w-full").props("dense").bind_value(
                vm, "title"
            )
            ui.textarea(label="Description").classes("w-full").props(
                "dense"
            ).bind_value(vm, "description")
            ui.textarea(label="User Input").classes("w-full").props(
                "dense autogrow"
            ).bind_value(vm, "user_input")
            ui.textarea(label="Reference").classes("w-full").props(
                "dense autogrow"
            ).bind_value(vm, "reference")

            ui.checkbox(
                "Reference contexts",
                value=self.reference_contexts_enabled,
                on_change=self._on_reference_contexts_changed,
            )
            self.contexts_container = ui.column().classes("w-full")
            self._render_contexts()

            with ui.row():
                ui.button("Save", on_click=self.save).props("no-caps")
                ui.button("Cancel", on_click=lambda: dialog.submit("cancel")).props(
                    "no-caps"
                )
            self.dialog = dialog

    def _render_contexts(self) -> None:
        """Render one independently editable textarea for each context."""
        self.contexts_container.clear()
        self.context_inputs = []
        with self.contexts_container:
            for index, context in enumerate(self.context_values):
                with ui.row().classes("w-full items-start"):
                    context_input = (
                        ui.textarea(label=f"Context {index + 1}", value=context)
                        .classes("flex-1")
                        .props("dense autogrow")
                    )
                    self.context_inputs.append(context_input)
                    ui.button(
                        icon="delete",
                        on_click=lambda context_index=index: self._remove_context(
                            context_index
                        ),
                    ).props("flat round dense color=red")
            ui.button("Add context", on_click=self._add_context).props("no-caps")
        self.contexts_container.set_visibility(self.reference_contexts_enabled)

    def _collect_contexts(self) -> list[str]:
        """Return the current textarea values without splitting multiline text.

        Returns:
            Context values in their displayed order.
        """
        return [context_input.value for context_input in self.context_inputs]

    def _add_context(self) -> None:
        """Append an empty, independently editable context field."""
        self.context_values = self._collect_contexts()
        self.context_values.append("")
        self._render_contexts()

    def _remove_context(self, index: int) -> None:
        """Remove a context field while preserving the other current values.

        Args:
            index: Position of the context field to remove.
        """
        self.context_values = self._collect_contexts()
        if 0 <= index < len(self.context_values):
            self.context_values.pop(index)
        self._render_contexts()

    def _on_reference_contexts_changed(
        self, event: events.ValueChangeEventArguments
    ) -> None:
        """Show or hide the editable list while retaining its current values.

        Args:
            event: Checkbox value-change event.
        """
        self.reference_contexts_enabled = bool(event.value)
        self.contexts_container.set_visibility(self.reference_contexts_enabled)

    async def save(self) -> None:
        """Validate and save the case before closing the dialog."""
        title = str(self.vm.get("title", "") or "").strip()
        user_input = self.vm.get("user_input", "")
        try:
            organization_value = float(self.vm.get("org_id", 0))
        except TypeError, ValueError, OverflowError:
            organization_value = 0.0

        if not title:
            ui.notify("Title is required.", type="negative")
            return
        if not isinstance(user_input, str) or not user_input.strip():
            ui.notify("User input is required.", type="negative")
            return
        if not organization_value.is_integer() or organization_value < 1:
            ui.notify("A valid organization ID is required.", type="negative")
            return

        self.vm.set("title", title)
        self.vm.set("org_id", int(organization_value))
        self.vm.set(
            "reference_contexts",
            self._collect_contexts() if self.reference_contexts_enabled else None,
        )
        try:
            await self.vm.call("save")
        except Exception as ex:
            ui.notify(f"The evaluation case could not be saved: {ex}", type="negative")
            return
        self.dialog.submit("save")

    async def show(self) -> str | None:
        """Display the dialog and return the submitted action.

        Returns:
            The submitted action, or None if the dialog was dismissed.
        """
        return await self.dialog
