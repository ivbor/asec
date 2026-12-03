def preview_export(client, report, rows):
    return client.create_export(report, rows).splitlines()[0]
