from .rendering import render_csv


class ExportService:
    def __init__(self, state=None):
        self.state = state or {"completed_exports": []}

    def create_export(self, report, rows):
        content = render_csv(report, rows)
        self.state.setdefault("completed_exports", []).append({"report": report, "content": content})
        return content
