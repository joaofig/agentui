from nicegui import ui


class ExportFormatDialog:
    def __init__(self):
        with ui.dialog() as dialog, ui.card():
            with ui.row():
                ui.icon("save_as", color="blue", size="md")
                ui.label("Select export format:").classes("text-lg font-bold")

            with ui.row().classes("justify-end"):
                ui.button("docx", on_click=lambda: dialog.submit("docx"))
                ui.button("pdf", on_click=lambda: dialog.submit("pdf"))
                ui.button("Cancel", on_click=dialog.close)
            self.dialog = dialog

    async def show(self):
        result = await self.dialog
        return result

    def close(self):
        self.dialog.close()
