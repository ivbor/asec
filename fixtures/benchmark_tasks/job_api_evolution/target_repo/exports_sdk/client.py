from exports_core import ExportService


class ExportClient:
    def __init__(self, service):
        self.service = service

    def create_export(self, report, rows):
        return self.service.create_export(report, rows)
