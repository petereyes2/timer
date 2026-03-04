import json
import uuid
from pathlib import Path

from .utils import now_str

DEFAULT_SETTINGS = {
    "app_name": "Project Timer",
    "default_rate_eur_per_h": 55.0,
    "words_per_min": 150,
    "categories": [
        {"id": "cat_livre_audio", "name": "Livre audio", "active": True},
        {"id": "cat_montage_video", "name": "Montage video", "active": True},
        {"id": "cat_dubbing_institutionnel", "name": "Dubbing institutionnel", "active": True},
        {"id": "cat_sous_titrage", "name": "Sous-titrage", "active": True},
    ],
    "stages": [
        {
            "id": "stg_format_script",
            "category_id": "cat_livre_audio",
            "name": "Format script",
            "default_rate": 55.0,
            "active": True,
        },
        {
            "id": "stg_translation",
            "category_id": "cat_livre_audio",
            "name": "Translation",
            "default_rate": 55.0,
            "active": True,
        },
        {
            "id": "stg_generation_mp3",
            "category_id": "cat_livre_audio",
            "name": "Generation MP3 (relecture et edition)",
            "default_rate": 55.0,
            "active": True,
        },
        {
            "id": "stg_pp_audio",
            "category_id": "cat_livre_audio",
            "name": "PP audio",
            "default_rate": 55.0,
            "active": True,
        },
        {
            "id": "stg_pao_illustration",
            "category_id": "cat_livre_audio",
            "name": "PAO illustration",
            "default_rate": 55.0,
            "active": True,
        },
        {
            "id": "stg_com_admin",
            "category_id": "cat_livre_audio",
            "name": "Com et administratif",
            "default_rate": 55.0,
            "active": True,
        },
    ],
    "integrations": {
        "google_sheets": {
            "enabled": False,
            "auth_type": "service_account",
            "client_email": "",
            "private_key": "",
            "project_template_id": "",
            "global_template_id": "",
            "target_spreadsheet_id": "",
        }
    },
    "ui": {
        "palette": {
            "bg": "#352F59",
            "panel": "#F0F0F2",
            "btn": "#9E99BF",
            "accent1": "#BFBDF2",
            "accent2": "#DDDCF2",
        }
    },
}


def ensure_app_dirs(base_dir):
    data_dir = base_dir / "data"
    projects_dir = base_dir / "projects"
    exports_dir = base_dir / "exports"
    data_dir.mkdir(parents=True, exist_ok=True)
    projects_dir.mkdir(parents=True, exist_ok=True)
    exports_dir.mkdir(parents=True, exist_ok=True)


def read_json(path, default=None):
    if not Path(path).exists():
        return default
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=True)


def load_settings(base_dir):
    path = base_dir / "data" / "settings.json"
    if not path.exists():
        write_json(path, DEFAULT_SETTINGS)
    data = read_json(path, DEFAULT_SETTINGS)
    if "words_per_min" not in data:
        data["words_per_min"] = DEFAULT_SETTINGS["words_per_min"]
    if "default_rate_eur_per_h" not in data:
        data["default_rate_eur_per_h"] = DEFAULT_SETTINGS["default_rate_eur_per_h"]
    if "ui" not in data:
        data["ui"] = DEFAULT_SETTINGS["ui"]
    return data


def save_settings(base_dir, settings):
    path = base_dir / "data" / "settings.json"
    write_json(path, settings)


def load_library(base_dir):
    path = base_dir / "data" / "library.json"
    if not path.exists():
        write_json(path, {"projects": []})
    return read_json(path, {"projects": []})


def save_library(base_dir, library):
    path = base_dir / "data" / "library.json"
    write_json(path, library)


def new_id(prefix):
    return f"{prefix}_{uuid.uuid4().hex[:8]}"


def create_project(name, category_id, settings, wordcount=None, length_min=None, input_mode=None):
    project_id = new_id("prj")
    now = now_str()
    stage_entries = []
    for stage in settings.get("stages", []):
        if stage.get("category_id") == category_id and stage.get("active", True):
            stage_entries.append(
                {"stage_id": stage["id"], "rate_override": None, "sessions": []}
            )
    return {
        "project_id": project_id,
        "name": name,
        "category_id": category_id,
        "project_wordcount": wordcount,
        "project_length_min": length_min,
        "project_input_mode": input_mode,
        "created_at": now,
        "updated_at": now,
        "stage_entries": stage_entries,
        "timer_state": {"current_stage_id": None, "is_running": False, "last_start": None},
    }


def sync_project_stages(project, settings):
    category_id = project.get("category_id")
    existing = {entry.get("stage_id") for entry in project.get("stage_entries", [])}
    for stage in settings.get("stages", []):
        if stage.get("category_id") != category_id:
            continue
        if not stage.get("active", True):
            continue
        if stage.get("id") not in existing:
            project.setdefault("stage_entries", []).append(
                {"stage_id": stage["id"], "rate_override": None, "sessions": []}
            )
    if "timer_state" not in project:
        project["timer_state"] = {"current_stage_id": None, "is_running": False, "last_start": None}
    if "project_input_mode" not in project:
        if project.get("project_wordcount") not in (None, ""):
            project["project_input_mode"] = "wordcount"
        elif project.get("project_length_min") not in (None, ""):
            project["project_input_mode"] = "length"
        else:
            project["project_input_mode"] = "wordcount"
    return project


def load_project_file(path, settings):
    project = read_json(path, None)
    if not project:
        return None
    return sync_project_stages(project, settings)


def save_project(project, path):
    project["updated_at"] = now_str()
    write_json(path, project)


def upsert_library_entry(library, project, path):
    projects = library.setdefault("projects", [])
    for entry in projects:
        if entry.get("project_id") == project.get("project_id"):
            entry["name"] = project.get("name")
            entry["category_id"] = project.get("category_id")
            entry["path"] = str(path)
            entry["updated_at"] = project.get("updated_at")
            return
    projects.append(
        {
            "project_id": project.get("project_id"),
            "name": project.get("name"),
            "category_id": project.get("category_id"),
            "path": str(path),
            "created_at": project.get("created_at"),
            "updated_at": project.get("updated_at"),
        }
    )
