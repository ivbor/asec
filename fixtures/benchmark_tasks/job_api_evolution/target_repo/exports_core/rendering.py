import csv
import io


def render_csv(report, rows):
    if report == "broken":
        raise ValueError("renderer unavailable")
    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=sorted(rows[0]) if rows else [])
    writer.writeheader()
    writer.writerows(rows)
    return output.getvalue()
