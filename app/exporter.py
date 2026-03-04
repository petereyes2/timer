import csv
from pathlib import Path

from .utils import hours_from_seconds, fmt_float
from .storage import read_json


def get_stage_lookup(settings):
    return {s.get("id"): s for s in settings.get("stages", [])}


def get_category_lookup(settings):
    return {c.get("id"): c for c in settings.get("categories", [])}


def get_rate_for_stage(stage_entry, stage_def, settings):
    if stage_entry.get("rate_override") is not None:
        return float(stage_entry.get("rate_override"))
    if stage_def and stage_def.get("default_rate") is not None:
        return float(stage_def.get("default_rate"))
    return float(settings.get("default_rate_eur_per_h", 55.0))


def get_session_rate(session, stage_entry, stage_def, settings):
    if session.get("rate_eur_per_h") is not None:
        return float(session.get("rate_eur_per_h"))
    return get_rate_for_stage(stage_entry, stage_def, settings)


def _to_float(value):
    if value in (None, ""):
        return None
    try:
        num = float(value)
        if num <= 0:
            return None
        return num
    except (TypeError, ValueError):
        return None


def get_project_metrics(project, settings):
    words_per_min = float(settings.get("words_per_min", 150))
    input_mode = project.get("project_input_mode") or "wordcount"
    wordcount = _to_float(project.get("project_wordcount"))
    length_min = _to_float(project.get("project_length_min"))

    if input_mode == "wordcount":
        if wordcount is None and length_min is not None:
            wordcount = length_min * words_per_min
        if wordcount is not None and words_per_min > 0:
            length_min = wordcount / words_per_min
    else:
        if length_min is None and wordcount is not None and words_per_min > 0:
            length_min = wordcount / words_per_min
        if length_min is not None and words_per_min > 0:
            wordcount = length_min * words_per_min

    return wordcount, length_min, words_per_min


def build_project_summary_rows(project, settings):
    stage_lookup = get_stage_lookup(settings)
    category_lookup = get_category_lookup(settings)
    category_name = category_lookup.get(project.get("category_id"), {}).get(
        "name", project.get("category_id", "")
    )
    rows = []
    project_wordcount, project_length_min, _ = get_project_metrics(project, settings)

    for entry in project.get("stage_entries", []):
        stage_def = stage_lookup.get(entry.get("stage_id"), {})
        stage_name = stage_def.get("name", entry.get("stage_id", ""))
        sessions = entry.get("sessions", [])
        total_seconds = sum(s.get("duration_seconds", 0) for s in sessions)
        total_hours = hours_from_seconds(total_seconds)
        total_cost = 0.0
        for s in sessions:
            rate = get_session_rate(s, entry, stage_def, settings)
            total_cost += hours_from_seconds(s.get("duration_seconds", 0)) * rate
        avg_rate = 0.0
        if total_hours > 0:
            avg_rate = total_cost / total_hours
        starts = [s.get("start") for s in sessions if s.get("start")]
        ends = [s.get("end") for s in sessions if s.get("end")]
        first_start = min(starts) if starts else ""
        last_end = max(ends) if ends else ""

        net_rate_per_finished_minute = 0.0
        net_rate_per_word = 0.0
        if project_length_min and project_length_min > 0:
            net_rate_per_finished_minute = total_cost / project_length_min
        if project_wordcount and project_wordcount > 0:
            net_rate_per_word = total_cost / project_wordcount

        rows.append(
            {
                "project_id": project.get("project_id", ""),
                "project_name": project.get("name", ""),
                "category": category_name,
                "stage_id": entry.get("stage_id", ""),
                "stage_name": stage_name,
                "total_seconds": int(total_seconds),
                "total_hours": total_hours,
                "rate_eur_per_h": avg_rate,
                "cost_eur": total_cost,
                "net_rate_per_finished_minute": net_rate_per_finished_minute,
                "net_rate_per_word": net_rate_per_word,
                "first_session_start": first_start,
                "last_session_end": last_end,
            }
        )
    return rows


def build_project_session_rows(project, settings):
    stage_lookup = get_stage_lookup(settings)
    category_lookup = get_category_lookup(settings)
    category_name = category_lookup.get(project.get("category_id"), {}).get(
        "name", project.get("category_id", "")
    )
    rows = []
    for entry in project.get("stage_entries", []):
        stage_def = stage_lookup.get(entry.get("stage_id"), {})
        stage_name = stage_def.get("name", entry.get("stage_id", ""))
        for session in entry.get("sessions", []):
            rate = get_session_rate(session, entry, stage_def, settings)
            duration_seconds = session.get("duration_seconds", 0)
            duration_hours = hours_from_seconds(duration_seconds)
            cost = duration_hours * rate
            rows.append(
                {
                    "project_id": project.get("project_id", ""),
                    "project_name": project.get("name", ""),
                    "category": category_name,
                    "stage_id": entry.get("stage_id", ""),
                    "stage_name": stage_name,
                    "session_id": session.get("session_id", ""),
                    "session_start": session.get("start", ""),
                    "session_end": session.get("end", ""),
                    "duration_seconds": int(duration_seconds),
                    "duration_hours": duration_hours,
                    "rate_eur_per_h": rate,
                    "cost_eur": cost,
                }
            )
    return rows


def export_csv(path, header, rows):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=header, delimiter=";")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def export_project_summary_csv(project, settings, path):
    rows = build_project_summary_rows(project, settings)
    header = [
        "project_id",
        "project_name",
        "category",
        "stage_id",
        "stage_name",
        "total_seconds",
        "total_hours",
        "rate_eur_per_h",
        "cost_eur",
        "net_rate_per_finished_minute",
        "net_rate_per_word",
        "first_session_start",
        "last_session_end",
    ]
    export_csv(path, header, rows)


def export_project_sessions_csv(project, settings, path):
    rows = build_project_session_rows(project, settings)
    header = [
        "project_id",
        "project_name",
        "category",
        "stage_id",
        "stage_name",
        "session_id",
        "session_start",
        "session_end",
        "duration_seconds",
        "duration_hours",
        "rate_eur_per_h",
        "cost_eur",
    ]
    export_csv(path, header, rows)


def build_global_summary_rows(library, settings):
    stage_lookup = get_stage_lookup(settings)
    category_lookup = get_category_lookup(settings)
    summary = {}
    sessions = []

    for entry in library.get("projects", []):
        path = entry.get("path")
        if not path:
            continue
        project = read_json(path, None)
        if not project:
            continue
        category_id = project.get("category_id", "")
        category_name = category_lookup.get(category_id, {}).get("name", category_id)
        project_wordcount, project_length_min, _ = get_project_metrics(project, settings)

        for stage_entry in project.get("stage_entries", []):
            stage_id = stage_entry.get("stage_id", "")
            stage_def = stage_lookup.get(stage_id, {})
            stage_name = stage_def.get("name", stage_id)
            key = (category_id, stage_id)
            if key not in summary:
                summary[key] = {
                    "category": category_name,
                    "stage_id": stage_id,
                    "stage_name": stage_name,
                    "projects_count": set(),
                    "total_seconds": 0,
                    "total_cost": 0.0,
                    "total_wordcount": 0.0,
                    "total_length_min": 0.0,
                    "first_session_start": "",
                    "last_session_end": "",
                }
            sum_entry = summary[key]
            sum_entry["projects_count"].add(project.get("project_id"))

            has_time = any(s.get("duration_seconds", 0) > 0 for s in stage_entry.get("sessions", []))
            if has_time:
                if project_wordcount:
                    sum_entry["total_wordcount"] += float(project_wordcount)
                if project_length_min:
                    sum_entry["total_length_min"] += float(project_length_min)

            for session in stage_entry.get("sessions", []):
                duration_seconds = session.get("duration_seconds", 0)
                rate = get_session_rate(session, stage_entry, stage_def, settings)
                cost = hours_from_seconds(duration_seconds) * rate
                sum_entry["total_seconds"] += duration_seconds
                sum_entry["total_cost"] += cost

                start = session.get("start")
                end = session.get("end")
                if start:
                    if not sum_entry["first_session_start"] or start < sum_entry["first_session_start"]:
                        sum_entry["first_session_start"] = start
                if end:
                    if not sum_entry["last_session_end"] or end > sum_entry["last_session_end"]:
                        sum_entry["last_session_end"] = end

                sessions.append(
                    {
                        "project_id": project.get("project_id", ""),
                        "project_name": project.get("name", ""),
                        "category": category_name,
                        "stage_id": stage_id,
                        "stage_name": stage_name,
                        "session_id": session.get("session_id", ""),
                        "session_start": start or "",
                        "session_end": end or "",
                        "duration_seconds": int(duration_seconds),
                        "duration_hours": hours_from_seconds(duration_seconds),
                        "rate_eur_per_h": rate,
                        "cost_eur": cost,
                    }
                )

    rows = []
    for sum_entry in summary.values():
        total_seconds = sum_entry["total_seconds"]
        total_hours = hours_from_seconds(total_seconds)
        avg_rate = 0.0
        if total_hours > 0:
            avg_rate = sum_entry["total_cost"] / total_hours
        net_rate_per_finished_minute = 0.0
        net_rate_per_word = 0.0
        if sum_entry["total_length_min"] > 0:
            net_rate_per_finished_minute = sum_entry["total_cost"] / sum_entry["total_length_min"]
        if sum_entry["total_wordcount"] > 0:
            net_rate_per_word = sum_entry["total_cost"] / sum_entry["total_wordcount"]

        rows.append(
            {
                "category": sum_entry["category"],
                "stage_id": sum_entry["stage_id"],
                "stage_name": sum_entry["stage_name"],
                "projects_count": len(sum_entry["projects_count"]),
                "total_seconds": int(total_seconds),
                "total_hours": total_hours,
                "avg_rate_eur_per_h": avg_rate,
                "total_cost_eur": sum_entry["total_cost"],
                "net_rate_per_finished_minute": net_rate_per_finished_minute,
                "net_rate_per_word": net_rate_per_word,
                "first_session_start": sum_entry["first_session_start"],
                "last_session_end": sum_entry["last_session_end"],
            }
        )

    return rows, sessions


def export_global_summary_csv(library, settings, path):
    rows, _ = build_global_summary_rows(library, settings)
    header = [
        "category",
        "stage_id",
        "stage_name",
        "projects_count",
        "total_seconds",
        "total_hours",
        "avg_rate_eur_per_h",
        "total_cost_eur",
        "net_rate_per_finished_minute",
        "net_rate_per_word",
        "first_session_start",
        "last_session_end",
    ]
    export_csv(path, header, rows)


def export_global_sessions_csv(library, settings, path):
    _, sessions = build_global_summary_rows(library, settings)
    header = [
        "project_id",
        "project_name",
        "category",
        "stage_id",
        "stage_name",
        "session_id",
        "session_start",
        "session_end",
        "duration_seconds",
        "duration_hours",
        "rate_eur_per_h",
        "cost_eur",
    ]
    export_csv(path, header, sessions)


def export_project_html(project, settings, path):
    rows = build_project_summary_rows(project, settings)
    project_wordcount, project_length_min, words_per_min = get_project_metrics(project, settings)
    title = f"Project report - {project.get('name', '')}"
    html = [
        "<html><head><meta charset='utf-8'>",
        f"<title>{title}</title>",
        "<style>",
        "body{font-family:Arial, sans-serif;background:#F0F0F2;color:#352F59;padding:20px;}",
        "table{border-collapse:collapse;width:100%;background:white;}",
        "th,td{border:1px solid #DDDCF2;padding:8px;text-align:left;}",
        "th{background:#BFBDF2;}",
        "</style></head><body>",
        f"<h1>{title}</h1>",
        "<p>",
        f"Project wordcount: {fmt_float(project_wordcount or 0, 0)} | ",
        f"Project length (min): {fmt_float(project_length_min or 0, 2)} | ",
        f"Words per min: {fmt_float(words_per_min, 0)}",
        "</p>",
        "<table><thead><tr>",
        "<th>Stage</th><th>Total Hours</th><th>Avg Rate</th><th>Cost</th><th>Net Rate / Finished Min</th><th>Net Rate / Word</th>",
        "</tr></thead><tbody>",
    ]
    for r in rows:
        html.append(
            "<tr>"
            f"<td>{r['stage_name']}</td>"
            f"<td>{fmt_float(r['total_hours'], 2)}</td>"
            f"<td>{fmt_float(r['rate_eur_per_h'], 2)}</td>"
            f"<td>{fmt_float(r['cost_eur'], 2)}</td>"
            f"<td>{fmt_float(r['net_rate_per_finished_minute'], 4)}</td>"
            f"<td>{fmt_float(r['net_rate_per_word'], 4)}</td>"
            "</tr>"
        )
    html.append("</tbody></table></body></html>")
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text("".join(html), encoding="utf-8")


def export_global_html(library, settings, path):
    rows, _ = build_global_summary_rows(library, settings)
    title = "Global report"
    html = [
        "<html><head><meta charset='utf-8'>",
        f"<title>{title}</title>",
        "<style>",
        "body{font-family:Arial, sans-serif;background:#F0F0F2;color:#352F59;padding:20px;}",
        "table{border-collapse:collapse;width:100%;background:white;}",
        "th,td{border:1px solid #DDDCF2;padding:8px;text-align:left;}",
        "th{background:#BFBDF2;}",
        "</style></head><body>",
        f"<h1>{title}</h1>",
        "<table><thead><tr>",
        "<th>Category</th><th>Stage</th><th>Total Hours</th><th>Avg Rate</th><th>Total Cost</th><th>Net Rate / Finished Min</th><th>Net Rate / Word</th>",
        "</tr></thead><tbody>",
    ]
    for r in rows:
        html.append(
            "<tr>"
            f"<td>{r['category']}</td>"
            f"<td>{r['stage_name']}</td>"
            f"<td>{fmt_float(r['total_hours'], 2)}</td>"
            f"<td>{fmt_float(r['avg_rate_eur_per_h'], 2)}</td>"
            f"<td>{fmt_float(r['total_cost_eur'], 2)}</td>"
            f"<td>{fmt_float(r['net_rate_per_finished_minute'], 4)}</td>"
            f"<td>{fmt_float(r['net_rate_per_word'], 4)}</td>"
            "</tr>"
        )
    html.append("</tbody></table></body></html>")
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text("".join(html), encoding="utf-8")
