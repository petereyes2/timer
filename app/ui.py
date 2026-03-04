import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog
from pathlib import Path
from datetime import datetime, timedelta
import os
import sys
import shutil
import subprocess
import webbrowser

from .storage import (
    ensure_app_dirs,
    load_settings,
    save_settings,
    load_library,
    save_library,
    create_project,
    load_project_file,
    save_project,
    upsert_library_entry,
    new_id,
)
from .utils import now_str, parse_dt, format_seconds
from .exporter import (
    export_project_summary_csv,
    export_project_sessions_csv,
    export_global_summary_csv,
    export_global_sessions_csv,
    export_project_html,
    export_global_html,
    build_project_summary_rows,
    build_global_summary_rows,
    get_stage_lookup,
    get_category_lookup,
    get_rate_for_stage,
)


class ProjectDialog(tk.Toplevel):
    def __init__(self, parent, categories, words_per_min):
        super().__init__(parent)
        self.title("New Project")
        self.resizable(False, False)
        self.result = None
        self.words_per_min = words_per_min

        tk.Label(self, text="Project name").grid(row=0, column=0, sticky="w", padx=10, pady=5)
        self.name_var = tk.StringVar()
        tk.Entry(self, textvariable=self.name_var, width=30).grid(row=0, column=1, padx=10, pady=5)

        tk.Label(self, text="Category").grid(row=1, column=0, sticky="w", padx=10, pady=5)
        self.category_var = tk.StringVar()
        self.category_ids = []
        values = []
        for c in categories:
            if c.get("active", True):
                values.append(c.get("name"))
                self.category_ids.append(c.get("id"))
        self.combo = ttk.Combobox(self, textvariable=self.category_var, values=values, state="readonly")
        if values:
            self.combo.current(0)
        self.combo.grid(row=1, column=1, padx=10, pady=5)

        tk.Label(self, text="Input type").grid(row=2, column=0, sticky="w", padx=10, pady=5)
        self.mode_var = tk.StringVar(value="wordcount")
        mode_frame = tk.Frame(self)
        mode_frame.grid(row=2, column=1, sticky="w", padx=10, pady=5)
        tk.Radiobutton(mode_frame, text="Wordcount", variable=self.mode_var, value="wordcount", command=self.update_calc).pack(side="left")
        tk.Radiobutton(mode_frame, text="Length (min)", variable=self.mode_var, value="length", command=self.update_calc).pack(side="left")

        tk.Label(self, text="Value").grid(row=3, column=0, sticky="w", padx=10, pady=5)
        self.value_var = tk.StringVar()
        self.value_var.trace_add("write", lambda *_: self.update_calc())
        tk.Entry(self, textvariable=self.value_var, width=15).grid(row=3, column=1, sticky="w", padx=10, pady=5)

        self.calc_label = tk.Label(self, text=f"Words/min: {self.words_per_min}")
        self.calc_label.grid(row=4, column=0, columnspan=2, sticky="w", padx=10, pady=5)

        btns = tk.Frame(self)
        btns.grid(row=5, column=0, columnspan=2, pady=10)
        tk.Button(btns, text="Create", command=self.on_ok).pack(side="left", padx=5)
        tk.Button(btns, text="Cancel", command=self.on_cancel).pack(side="left", padx=5)

        self.grab_set()
        self.protocol("WM_DELETE_WINDOW", self.on_cancel)

    def on_ok(self):
        name = self.name_var.get().strip()
        if not name:
            messagebox.showerror("Error", "Project name is required")
            return
        idx = self.combo.current()
        if idx < 0:
            messagebox.showerror("Error", "Category is required")
            return
        try:
            value = float(self.value_var.get().strip())
        except ValueError:
            messagebox.showerror("Error", "Value must be a number")
            return
        if value <= 0:
            messagebox.showerror("Error", "Value must be > 0")
            return

        category_id = self.category_ids[idx]
        if self.mode_var.get() == "wordcount":
            wordcount = int(round(value))
            length_min = None
            input_mode = "wordcount"
        else:
            length_min = float(value)
            wordcount = None
            input_mode = "length"
        self.result = (name, category_id, wordcount, length_min, input_mode)
        self.destroy()

    def on_cancel(self):
        self.result = None
        self.destroy()

    def update_calc(self):
        try:
            value = float(self.value_var.get().strip())
        except ValueError:
            value = None
        if value is None or value <= 0:
            self.calc_label.config(text=f"Words/min: {self.words_per_min}")
            return
        if self.mode_var.get() == "wordcount":
            length_min = value / self.words_per_min if self.words_per_min > 0 else 0
            self.calc_label.config(text=f"Calculated length (min): {length_min:.2f} | Words/min: {self.words_per_min}")
        else:
            wordcount = value * self.words_per_min
            self.calc_label.config(text=f"Calculated wordcount: {int(round(wordcount))} | Words/min: {self.words_per_min}")


class ManualTimeDialog(tk.Toplevel):
    def __init__(self, parent, stage_names):
        super().__init__(parent)
        self.title("Add Manual Time")
        self.resizable(False, False)
        self.result = None

        tk.Label(self, text="Stage").grid(row=0, column=0, sticky="w", padx=10, pady=5)
        self.stage_var = tk.StringVar()
        self.stage_names = stage_names
        self.stage_combo = ttk.Combobox(self, textvariable=self.stage_var, values=stage_names, state="readonly")
        if stage_names:
            self.stage_combo.current(0)
        self.stage_combo.grid(row=0, column=1, padx=10, pady=5)

        tk.Label(self, text="Minutes").grid(row=1, column=0, sticky="w", padx=10, pady=5)
        self.minutes_var = tk.StringVar()
        tk.Entry(self, textvariable=self.minutes_var, width=10).grid(row=1, column=1, padx=10, pady=5, sticky="w")

        tk.Label(self, text="Start datetime (YYYY-MM-DD HH:MM:SS)").grid(row=2, column=0, sticky="w", padx=10, pady=5)
        self.dt_var = tk.StringVar(value=now_str())
        tk.Entry(self, textvariable=self.dt_var, width=22).grid(row=2, column=1, padx=10, pady=5, sticky="w")

        btns = tk.Frame(self)
        btns.grid(row=3, column=0, columnspan=2, pady=10)
        tk.Button(btns, text="Add", command=self.on_ok).pack(side="left", padx=5)
        tk.Button(btns, text="Cancel", command=self.on_cancel).pack(side="left", padx=5)

        self.grab_set()
        self.protocol("WM_DELETE_WINDOW", self.on_cancel)

    def on_ok(self):
        if not self.stage_names:
            messagebox.showerror("Error", "No stages available")
            return
        stage_name = self.stage_var.get().strip()
        if not stage_name:
            messagebox.showerror("Error", "Stage is required")
            return
        try:
            minutes = int(self.minutes_var.get().strip())
        except ValueError:
            messagebox.showerror("Error", "Minutes must be an integer")
            return
        if minutes <= 0:
            messagebox.showerror("Error", "Minutes must be > 0")
            return
        dt_str = self.dt_var.get().strip()
        try:
            parse_dt(dt_str)
        except ValueError:
            messagebox.showerror("Error", "Invalid datetime format")
            return
        self.result = (stage_name, minutes, dt_str)
        self.destroy()

    def on_cancel(self):
        self.result = None
        self.destroy()


class GoogleSheetsDialog(tk.Toplevel):
    def __init__(self, parent, settings):
        super().__init__(parent)
        self.title("Google Sheets Settings")
        self.resizable(False, False)
        self.settings = settings

        gs = settings.get("integrations", {}).get("google_sheets", {})

        self.enabled_var = tk.BooleanVar(value=gs.get("enabled", False))
        tk.Checkbutton(self, text="Enable", variable=self.enabled_var).grid(row=0, column=0, sticky="w", padx=10, pady=5)

        tk.Label(self, text="Auth type").grid(row=1, column=0, sticky="w", padx=10, pady=5)
        self.auth_var = tk.StringVar(value=gs.get("auth_type", "service_account"))
        tk.Entry(self, textvariable=self.auth_var, width=30).grid(row=1, column=1, padx=10, pady=5)

        tk.Label(self, text="Client email").grid(row=2, column=0, sticky="w", padx=10, pady=5)
        self.email_var = tk.StringVar(value=gs.get("client_email", ""))
        tk.Entry(self, textvariable=self.email_var, width=40).grid(row=2, column=1, padx=10, pady=5)

        tk.Label(self, text="Private key").grid(row=3, column=0, sticky="nw", padx=10, pady=5)
        self.key_text = tk.Text(self, width=40, height=5)
        self.key_text.insert("1.0", gs.get("private_key", ""))
        self.key_text.grid(row=3, column=1, padx=10, pady=5)

        tk.Label(self, text="Project template ID").grid(row=4, column=0, sticky="w", padx=10, pady=5)
        self.project_tpl_var = tk.StringVar(value=gs.get("project_template_id", ""))
        tk.Entry(self, textvariable=self.project_tpl_var, width=40).grid(row=4, column=1, padx=10, pady=5)

        tk.Label(self, text="Global template ID").grid(row=5, column=0, sticky="w", padx=10, pady=5)
        self.global_tpl_var = tk.StringVar(value=gs.get("global_template_id", ""))
        tk.Entry(self, textvariable=self.global_tpl_var, width=40).grid(row=5, column=1, padx=10, pady=5)

        tk.Label(self, text="Target spreadsheet ID").grid(row=6, column=0, sticky="w", padx=10, pady=5)
        self.target_var = tk.StringVar(value=gs.get("target_spreadsheet_id", ""))
        tk.Entry(self, textvariable=self.target_var, width=40).grid(row=6, column=1, padx=10, pady=5)

        btns = tk.Frame(self)
        btns.grid(row=7, column=0, columnspan=2, pady=10)
        tk.Button(btns, text="Save", command=self.on_save).pack(side="left", padx=5)
        tk.Button(btns, text="Cancel", command=self.on_cancel).pack(side="left", padx=5)

        self.grab_set()
        self.protocol("WM_DELETE_WINDOW", self.on_cancel)

    def on_save(self):
        gs = self.settings.setdefault("integrations", {}).setdefault("google_sheets", {})
        gs["enabled"] = self.enabled_var.get()
        gs["auth_type"] = self.auth_var.get().strip()
        gs["client_email"] = self.email_var.get().strip()
        gs["private_key"] = self.key_text.get("1.0", "end").strip()
        gs["project_template_id"] = self.project_tpl_var.get().strip()
        gs["global_template_id"] = self.global_tpl_var.get().strip()
        gs["target_spreadsheet_id"] = self.target_var.get().strip()
        self.destroy()

    def on_cancel(self):
        self.destroy()


class PreferencesDialog(tk.Toplevel):
    def __init__(self, parent, settings):
        super().__init__(parent)
        self.title("Preferences")
        self.resizable(False, False)
        self.settings = settings

        tk.Label(self, text="Words per minute").grid(row=0, column=0, sticky="w", padx=10, pady=5)
        self.wpm_var = tk.StringVar(value=str(settings.get("words_per_min", 150)))
        tk.Entry(self, textvariable=self.wpm_var, width=10).grid(row=0, column=1, padx=10, pady=5, sticky="w")

        btns = tk.Frame(self)
        btns.grid(row=1, column=0, columnspan=2, pady=10)
        tk.Button(btns, text="Save", command=self.on_save).pack(side="left", padx=5)
        tk.Button(btns, text="Cancel", command=self.on_cancel).pack(side="left", padx=5)

        self.grab_set()
        self.protocol("WM_DELETE_WINDOW", self.on_cancel)

    def on_save(self):
        try:
            wpm = float(self.wpm_var.get().strip())
        except ValueError:
            messagebox.showerror("Error", "Words per minute must be a number")
            return
        if wpm <= 0:
            messagebox.showerror("Error", "Words per minute must be > 0")
            return
        self.settings["words_per_min"] = wpm
        self.destroy()

    def on_cancel(self):
        self.destroy()


class App:
    def __init__(self, root, base_dir):
        self.root = root
        self.base_dir = Path(base_dir)

        ensure_app_dirs(self.base_dir)
        self.settings = load_settings(self.base_dir)
        self.library = load_library(self.base_dir)

        self.project = None
        self.project_path = None
        self.selected_stage_id = None
        self.timer_running = False
        self.timer_last_start = None
        self.timer_stage_id = None

        self.setup_ui()
        self.refresh_all()
        self.root.after(500, self.on_tick)

    def setup_ui(self):
        self.root.title(self.settings.get("app_name", "Project Timer"))
        palette = self.settings.get("ui", {}).get("palette", {})
        bg = palette.get("bg", "#352F59")
        panel = palette.get("panel", "#F0F0F2")
        btn = palette.get("btn", "#9E99BF")
        accent1 = palette.get("accent1", "#BFBDF2")

        self.root.configure(bg=bg)
        style = ttk.Style()
        style.theme_use("clam")
        style.configure("TFrame", background=panel)
        style.configure("TLabel", background=panel, foreground=bg)
        style.configure("TButton", background=btn, foreground=bg)
        style.configure("Treeview", background="white", fieldbackground="white", foreground=bg)
        style.configure("Treeview.Heading", background=accent1, foreground=bg)
        style.map("TButton", background=[("active", accent1)])

        menubar = tk.Menu(self.root)
        ref_menu = tk.Menu(menubar, tearoff=0)
        ref_menu.add_command(label="Preferences", command=self.open_preferences)
        ref_menu.add_command(label="Google Sheets", command=self.open_gs_settings)
        menubar.add_cascade(label="References", menu=ref_menu)
        self.root.config(menu=menubar)

        self.notebook = ttk.Notebook(self.root)
        self.notebook.pack(fill="both", expand=True, padx=10, pady=10)

        self.project_tab = ttk.Frame(self.notebook)
        self.categories_tab = ttk.Frame(self.notebook)
        self.stats_tab = ttk.Frame(self.notebook)

        self.notebook.add(self.project_tab, text="Project")
        self.notebook.add(self.categories_tab, text="Categories & Stages")
        self.notebook.add(self.stats_tab, text="Stats & Exports")

        self.build_project_tab()
        self.build_categories_tab()
        self.build_stats_tab()

    def build_project_tab(self):
        toolbar = ttk.Frame(self.project_tab)
        toolbar.pack(fill="x", pady=5)

        ttk.Button(toolbar, text="New", command=self.new_project).pack(side="left", padx=3)
        ttk.Button(toolbar, text="Open JSON", command=self.open_project).pack(side="left", padx=3)
        ttk.Button(toolbar, text="Save", command=self.save_project).pack(side="left", padx=3)
        ttk.Button(toolbar, text="Save As", command=self.save_project_as).pack(side="left", padx=3)
        ttk.Button(toolbar, text="Close", command=self.close_project).pack(side="left", padx=3)

        self.project_info_label = ttk.Label(self.project_tab, text="No project loaded")
        self.project_info_label.pack(fill="x", pady=5)
        self.project_metrics_label = ttk.Label(self.project_tab, text="")
        self.project_metrics_label.pack(fill="x", pady=2)

        table_frame = ttk.Frame(self.project_tab)
        table_frame.pack(fill="both", expand=True, pady=5)

        self.stage_tree = ttk.Treeview(
            table_frame,
            columns=("stage", "time", "rate", "cost", "net_min", "net_word"),
            show="headings",
            height=8,
        )
        self.stage_tree.heading("stage", text="Stage")
        self.stage_tree.heading("time", text="Time")
        self.stage_tree.heading("rate", text="Rate (EUR/h)")
        self.stage_tree.heading("cost", text="Cost (EUR)")
        self.stage_tree.heading("net_min", text="Net / Finished Min")
        self.stage_tree.heading("net_word", text="Net / Word")
        self.stage_tree.column("stage", width=220)
        self.stage_tree.column("time", width=90)
        self.stage_tree.column("rate", width=90)
        self.stage_tree.column("cost", width=90)
        self.stage_tree.column("net_min", width=120)
        self.stage_tree.column("net_word", width=110)
        self.stage_tree.pack(side="left", fill="both", expand=True)
        self.stage_tree.bind("<<TreeviewSelect>>", self.on_stage_select)

        scrollbar = ttk.Scrollbar(table_frame, orient="vertical", command=self.stage_tree.yview)
        self.stage_tree.configure(yscroll=scrollbar.set)
        scrollbar.pack(side="right", fill="y")

        rate_frame = ttk.Frame(self.project_tab)
        rate_frame.pack(fill="x", pady=5)
        ttk.Button(rate_frame, text="Set Rate Override", command=self.set_rate_override).pack(side="left", padx=3)
        ttk.Button(rate_frame, text="Clear Rate Override", command=self.clear_rate_override).pack(side="left", padx=3)

        timer_frame = ttk.Frame(self.project_tab)
        timer_frame.pack(fill="x", pady=10)
        self.timer_label = ttk.Label(timer_frame, text="Timer: 00:00:00")
        self.timer_label.pack(side="left", padx=5)

        ttk.Button(timer_frame, text="Start", command=self.start_timer).pack(side="left", padx=3)
        ttk.Button(timer_frame, text="Pause", command=self.pause_timer).pack(side="left", padx=3)
        ttk.Button(timer_frame, text="Resume", command=self.resume_timer).pack(side="left", padx=3)
        ttk.Button(timer_frame, text="Stop", command=self.stop_timer).pack(side="left", padx=3)
        ttk.Button(timer_frame, text="Reset", command=self.reset_timer).pack(side="left", padx=3)
        ttk.Button(timer_frame, text="Add Manual Time", command=self.add_manual_time).pack(side="left", padx=3)

        totals_frame = ttk.Frame(self.project_tab)
        totals_frame.pack(fill="x", pady=5)
        self.total_time_label = ttk.Label(totals_frame, text="Total Time: 00:00:00")
        self.total_time_label.pack(side="left", padx=5)
        self.total_cost_label = ttk.Label(totals_frame, text="Total Cost: 0.00 EUR")
        self.total_cost_label.pack(side="left", padx=5)

    def build_categories_tab(self):
        wrapper = ttk.Frame(self.categories_tab)
        wrapper.pack(fill="both", expand=True, pady=5)

        left = ttk.Frame(wrapper)
        right = ttk.Frame(wrapper)
        left.pack(side="left", fill="both", expand=True, padx=5)
        right.pack(side="left", fill="both", expand=True, padx=5)

        ttk.Label(left, text="Categories").pack(anchor="w")
        self.category_list = tk.Listbox(left, height=10)
        self.category_list.pack(fill="both", expand=True)
        self.category_list.bind("<<ListboxSelect>>", self.on_category_select)

        cat_btns = ttk.Frame(left)
        cat_btns.pack(fill="x", pady=5)
        ttk.Button(cat_btns, text="Add", command=self.add_category).pack(side="left", padx=3)
        ttk.Button(cat_btns, text="Rename", command=self.rename_category).pack(side="left", padx=3)
        ttk.Button(cat_btns, text="Deactivate", command=self.deactivate_category).pack(side="left", padx=3)

        ttk.Label(right, text="Stages").pack(anchor="w")
        self.stage_list = ttk.Treeview(right, columns=("stage", "rate", "active"), show="headings", height=10)
        self.stage_list.heading("stage", text="Stage")
        self.stage_list.heading("rate", text="Rate")
        self.stage_list.heading("active", text="Active")
        self.stage_list.column("stage", width=200)
        self.stage_list.column("rate", width=80)
        self.stage_list.column("active", width=60)
        self.stage_list.pack(fill="both", expand=True)

        stg_btns = ttk.Frame(right)
        stg_btns.pack(fill="x", pady=5)
        ttk.Button(stg_btns, text="Add", command=self.add_stage).pack(side="left", padx=3)
        ttk.Button(stg_btns, text="Rename", command=self.rename_stage).pack(side="left", padx=3)
        ttk.Button(stg_btns, text="Set Rate", command=self.set_stage_rate).pack(side="left", padx=3)
        ttk.Button(stg_btns, text="Deactivate", command=self.deactivate_stage).pack(side="left", padx=3)

    def build_stats_tab(self):
        wrapper = ttk.Frame(self.stats_tab)
        wrapper.pack(fill="both", expand=True, pady=5)

        ttk.Label(wrapper, text="Project Summary").pack(anchor="w")
        self.project_stats_tree = ttk.Treeview(
            wrapper,
            columns=("stage", "hours", "rate", "cost", "net_min", "net_word"),
            show="headings",
            height=6,
        )
        self.project_stats_tree.heading("stage", text="Stage")
        self.project_stats_tree.heading("hours", text="Hours")
        self.project_stats_tree.heading("rate", text="Avg Rate")
        self.project_stats_tree.heading("cost", text="Cost")
        self.project_stats_tree.heading("net_min", text="Net/Min")
        self.project_stats_tree.heading("net_word", text="Net/Word")
        self.project_stats_tree.column("stage", width=220)
        self.project_stats_tree.column("hours", width=90)
        self.project_stats_tree.column("rate", width=90)
        self.project_stats_tree.column("cost", width=90)
        self.project_stats_tree.column("net_min", width=90)
        self.project_stats_tree.column("net_word", width=90)
        self.project_stats_tree.pack(fill="x", pady=5)

        ttk.Label(wrapper, text="Global Summary").pack(anchor="w", pady=(10, 0))
        self.global_stats_tree = ttk.Treeview(
            wrapper,
            columns=("category", "stage", "hours", "rate", "cost", "net_min", "net_word"),
            show="headings",
            height=6,
        )
        self.global_stats_tree.heading("category", text="Category")
        self.global_stats_tree.heading("stage", text="Stage")
        self.global_stats_tree.heading("hours", text="Hours")
        self.global_stats_tree.heading("rate", text="Avg Rate")
        self.global_stats_tree.heading("cost", text="Cost")
        self.global_stats_tree.heading("net_min", text="Net/Min")
        self.global_stats_tree.heading("net_word", text="Net/Word")
        self.global_stats_tree.column("category", width=120)
        self.global_stats_tree.column("stage", width=200)
        self.global_stats_tree.column("hours", width=90)
        self.global_stats_tree.column("rate", width=90)
        self.global_stats_tree.column("cost", width=90)
        self.global_stats_tree.column("net_min", width=90)
        self.global_stats_tree.column("net_word", width=90)
        self.global_stats_tree.pack(fill="x", pady=5)

        export_frame = ttk.Frame(wrapper)
        export_frame.pack(fill="x", pady=10)
        ttk.Button(export_frame, text="CSV Project Summary", command=self.export_project_summary).pack(side="left", padx=3)
        ttk.Button(export_frame, text="CSV Project Sessions", command=self.export_project_sessions).pack(side="left", padx=3)
        ttk.Button(export_frame, text="CSV Global Summary", command=self.export_global_summary).pack(side="left", padx=3)
        ttk.Button(export_frame, text="CSV Global Sessions", command=self.export_global_sessions).pack(side="left", padx=3)
        ttk.Button(export_frame, text="HTML Project", command=self.export_project_html).pack(side="left", padx=3)
        ttk.Button(export_frame, text="HTML Global", command=self.export_global_html).pack(side="left", padx=3)
        ttk.Button(export_frame, text="Export Google Sheets", command=self.export_google_sheets).pack(side="left", padx=3)

    def open_gs_settings(self):
        dialog = GoogleSheetsDialog(self.root, self.settings)
        self.root.wait_window(dialog)
        save_settings(self.base_dir, self.settings)

    def open_preferences(self):
        dialog = PreferencesDialog(self.root, self.settings)
        self.root.wait_window(dialog)
        save_settings(self.base_dir, self.settings)
        self.refresh_project_view()

    def refresh_all(self):
        self.refresh_categories_tab()
        self.refresh_project_view()
        self.refresh_stats_tab()

    def refresh_project_view(self):
        selected = set(self.stage_tree.selection())
        for item in self.stage_tree.get_children():
            self.stage_tree.delete(item)
        if not self.project:
            self.project_info_label.config(text="No project loaded")
            self.project_metrics_label.config(text="")
            self.total_time_label.config(text="Total Time: 00:00:00")
            self.total_cost_label.config(text="Total Cost: 0.00 EUR")
            return

        cat_lookup = get_category_lookup(self.settings)
        cat_name = cat_lookup.get(self.project.get("category_id"), {}).get("name", "")
        info = f"Project: {self.project.get('name')} | Category: {cat_name}"
        if self.project_path:
            info += f" | File: {self.project_path}"
        self.project_info_label.config(text=info)
        words_per_min = float(self.settings.get("words_per_min", 150))
        input_mode = self.project.get("project_input_mode") or "wordcount"
        wordcount = self.project.get("project_wordcount")
        length_min = self.project.get("project_length_min")
        if wordcount is not None and wordcount <= 0:
            wordcount = None
        if length_min is not None and length_min <= 0:
            length_min = None
        if input_mode == "wordcount":
            if wordcount is None and length_min is not None and words_per_min > 0:
                wordcount = length_min * words_per_min
            if wordcount is not None and words_per_min > 0:
                length_min = wordcount / words_per_min
        else:
            if length_min is None and wordcount is not None and words_per_min > 0:
                length_min = wordcount / words_per_min
            if length_min is not None and words_per_min > 0:
                wordcount = length_min * words_per_min
        wc_display = f"{int(round(wordcount))}" if wordcount is not None else "n/a"
        length_display = f"{length_min:.2f}" if length_min is not None else "n/a"
        self.project_metrics_label.config(
            text=f"Wordcount: {wc_display} | Length (min): {length_display} | WPM: {words_per_min:.0f}"
        )

        stage_lookup = get_stage_lookup(self.settings)
        total_seconds = 0
        total_cost = 0.0

        for entry in self.project.get("stage_entries", []):
            stage_id = entry.get("stage_id")
            stage_def = stage_lookup.get(stage_id, {})
            stage_name = stage_def.get("name", stage_id)
            stage_seconds = sum(s.get("duration_seconds", 0) for s in entry.get("sessions", []))
            if self.timer_running and self.timer_stage_id == stage_id:
                stage_seconds += int((datetime.now() - self.timer_last_start).total_seconds())
            rate = get_rate_for_stage(entry, stage_def, self.settings)
            hours = stage_seconds / 3600.0
            cost = hours * rate
            total_seconds += stage_seconds
            total_cost += cost
            net_per_min = 0.0
            net_per_word = 0.0
            if length_min and length_min > 0:
                net_per_min = cost / length_min
            if wordcount and wordcount > 0:
                net_per_word = cost / wordcount
            self.stage_tree.insert(
                "",
                "end",
                iid=stage_id,
                values=(
                    stage_name,
                    format_seconds(stage_seconds),
                    f"{rate:.2f}",
                    f"{cost:.2f}",
                    f"{net_per_min:.4f}",
                    f"{net_per_word:.4f}",
                ),
            )
            if stage_id in selected:
                self.stage_tree.selection_add(stage_id)

        self.total_time_label.config(text=f"Total Time: {format_seconds(total_seconds)}")
        self.total_cost_label.config(text=f"Total Cost: {total_cost:.2f} EUR")

    def refresh_categories_tab(self):
        self.category_list.delete(0, tk.END)
        self.category_ids = []
        for c in self.settings.get("categories", []):
            name = c.get("name", "")
            if not c.get("active", True):
                name = f"{name} [inactive]"
            self.category_list.insert(tk.END, name)
            self.category_ids.append(c.get("id"))
        if self.category_ids:
            self.category_list.selection_set(0)
            self.on_category_select()

    def refresh_stages_list(self, category_id):
        for item in self.stage_list.get_children():
            self.stage_list.delete(item)
        for s in self.settings.get("stages", []):
            if s.get("category_id") != category_id:
                continue
            active = s.get("active", True)
            self.stage_list.insert(
                "",
                "end",
                iid=s.get("id"),
                values=(s.get("name"), f"{s.get('default_rate', 0):.2f}", "Yes" if active else "No"),
            )

    def refresh_stats_tab(self):
        for item in self.project_stats_tree.get_children():
            self.project_stats_tree.delete(item)
        for item in self.global_stats_tree.get_children():
            self.global_stats_tree.delete(item)

        if self.project:
            rows = build_project_summary_rows(self.project, self.settings)
            for r in rows:
                self.project_stats_tree.insert(
                    "",
                    "end",
                    values=(
                        r["stage_name"],
                        f"{r['total_hours']:.2f}",
                        f"{r['rate_eur_per_h']:.2f}",
                        f"{r['cost_eur']:.2f}",
                        f"{r['net_rate_per_finished_minute']:.4f}",
                        f"{r['net_rate_per_word']:.4f}",
                    ),
                )

        rows, _ = build_global_summary_rows(self.library, self.settings)
        for r in rows:
            self.global_stats_tree.insert(
                "",
                "end",
                values=(
                    r["category"],
                    r["stage_name"],
                    f"{r['total_hours']:.2f}",
                    f"{r['avg_rate_eur_per_h']:.2f}",
                    f"{r['total_cost_eur']:.2f}",
                    f"{r['net_rate_per_finished_minute']:.4f}",
                    f"{r['net_rate_per_word']:.4f}",
                ),
            )

    def on_stage_select(self, event=None):
        selected = self.stage_tree.selection()
        if not selected:
            self.selected_stage_id = None
            return
        self.selected_stage_id = selected[0]

    def on_category_select(self, event=None):
        selection = self.category_list.curselection()
        if not selection:
            return
        idx = selection[0]
        category_id = self.category_ids[idx]
        self.refresh_stages_list(category_id)

    def new_project(self):
        dialog = ProjectDialog(
            self.root,
            self.settings.get("categories", []),
            float(self.settings.get("words_per_min", 150)),
        )
        self.root.wait_window(dialog)
        if not dialog.result:
            return
        name, category_id, wordcount, length_min, input_mode = dialog.result
        self.project = create_project(name, category_id, self.settings, wordcount, length_min, input_mode)
        self.project_path = None
        self.timer_running = False
        self.timer_last_start = None
        self.timer_stage_id = None
        self.selected_stage_id = None
        self.refresh_project_view()
        self.refresh_stats_tab()

    def open_project(self):
        path = filedialog.askopenfilename(filetypes=[("JSON", "*.json")])
        if not path:
            return
        project = load_project_file(path, self.settings)
        if not project:
            messagebox.showerror("Error", "Failed to load project")
            return
        self.project = project
        self.project_path = path
        self.timer_running = False
        self.timer_last_start = None
        self.timer_stage_id = None
        self.selected_stage_id = None
        self.refresh_project_view()
        self.refresh_stats_tab()

    def save_project(self):
        if not self.project:
            messagebox.showerror("Error", "No project loaded")
            return
        if not self.project_path:
            self.save_project_as()
            return
        save_project(self.project, self.project_path)
        upsert_library_entry(self.library, self.project, self.project_path)
        save_library(self.base_dir, self.library)
        self.refresh_project_view()

    def save_project_as(self):
        if not self.project:
            messagebox.showerror("Error", "No project loaded")
            return
        path = filedialog.asksaveasfilename(defaultextension=".json", filetypes=[("JSON", "*.json")])
        if not path:
            return
        self.project_path = path
        self.save_project()

    def close_project(self):
        self.project = None
        self.project_path = None
        self.selected_stage_id = None
        self.timer_running = False
        self.timer_last_start = None
        self.timer_stage_id = None
        self.refresh_all()

    def get_stage_entry(self, stage_id):
        for entry in self.project.get("stage_entries", []):
            if entry.get("stage_id") == stage_id:
                return entry
        return None

    def add_session(self, stage_id, start_dt, end_dt, source):
        if not self.project:
            return
        if end_dt <= start_dt:
            return
        entry = self.get_stage_entry(stage_id)
        if not entry:
            entry = {"stage_id": stage_id, "rate_override": None, "sessions": []}
            self.project.setdefault("stage_entries", []).append(entry)
        stage_lookup = get_stage_lookup(self.settings)
        stage_def = stage_lookup.get(stage_id, {})
        rate = get_rate_for_stage(entry, stage_def, self.settings)
        session = {
            "session_id": new_id("ses"),
            "start": start_dt.strftime("%Y-%m-%d %H:%M:%S"),
            "end": end_dt.strftime("%Y-%m-%d %H:%M:%S"),
            "duration_seconds": int((end_dt - start_dt).total_seconds()),
            "source": source,
            "rate_eur_per_h": rate,
        }
        entry.setdefault("sessions", []).append(session)

    def maybe_auto_save(self):
        if self.project_path:
            save_project(self.project, self.project_path)
            upsert_library_entry(self.library, self.project, self.project_path)
            save_library(self.base_dir, self.library)

    def start_timer(self):
        if not self.project:
            messagebox.showerror("Error", "No project loaded")
            return
        if not self.selected_stage_id:
            messagebox.showerror("Error", "Select a stage")
            return
        if self.timer_running:
            return
        self.timer_running = True
        self.timer_last_start = datetime.now()
        self.timer_stage_id = self.selected_stage_id
        self.project["timer_state"] = {
            "current_stage_id": self.timer_stage_id,
            "is_running": True,
            "last_start": now_str(),
        }

    def pause_timer(self):
        if not self.timer_running:
            return
        now = datetime.now()
        self.add_session(self.timer_stage_id, self.timer_last_start, now, "timer")
        self.timer_running = False
        self.timer_last_start = None
        if self.project:
            self.project["timer_state"] = {
                "current_stage_id": self.timer_stage_id,
                "is_running": False,
                "last_start": None,
            }
        self.maybe_auto_save()
        self.refresh_project_view()
        self.refresh_stats_tab()

    def resume_timer(self):
        if not self.project:
            return
        if self.timer_running:
            return
        if not self.timer_stage_id:
            if not self.selected_stage_id:
                messagebox.showerror("Error", "Select a stage")
                return
            self.timer_stage_id = self.selected_stage_id
        self.timer_running = True
        self.timer_last_start = datetime.now()
        self.project["timer_state"] = {
            "current_stage_id": self.timer_stage_id,
            "is_running": True,
            "last_start": now_str(),
        }

    def stop_timer(self):
        if not self.project:
            return
        if self.timer_running:
            self.pause_timer()
        self.timer_stage_id = None
        if self.project:
            self.project["timer_state"] = {
                "current_stage_id": None,
                "is_running": False,
                "last_start": None,
            }
        self.refresh_project_view()

    def reset_timer(self):
        if not self.project:
            return
        if not self.selected_stage_id:
            messagebox.showerror("Error", "Select a stage")
            return
        if not messagebox.askyesno("Confirm", "Reset all sessions for this stage?"):
            return
        entry = self.get_stage_entry(self.selected_stage_id)
        if entry:
            entry["sessions"] = []
        self.maybe_auto_save()
        self.refresh_project_view()
        self.refresh_stats_tab()

    def add_manual_time(self):
        if not self.project:
            messagebox.showerror("Error", "No project loaded")
            return
        stage_lookup = get_stage_lookup(self.settings)
        stage_names = []
        stage_by_name = {}
        for entry in self.project.get("stage_entries", []):
            stage_def = stage_lookup.get(entry.get("stage_id"), {})
            name = stage_def.get("name", entry.get("stage_id"))
            stage_names.append(name)
            stage_by_name[name] = entry.get("stage_id")

        dialog = ManualTimeDialog(self.root, stage_names)
        self.root.wait_window(dialog)
        if not dialog.result:
            return
        stage_name, minutes, dt_str = dialog.result
        stage_id = stage_by_name.get(stage_name)
        start_dt = parse_dt(dt_str)
        end_dt = start_dt + timedelta(minutes=minutes)
        self.add_session(stage_id, start_dt, end_dt, "manual")
        self.maybe_auto_save()
        self.refresh_project_view()
        self.refresh_stats_tab()

    def set_rate_override(self):
        if not self.project:
            return
        if not self.selected_stage_id:
            messagebox.showerror("Error", "Select a stage")
            return
        value = simpledialog.askstring("Rate Override", "Rate EUR/h")
        if value is None:
            return
        try:
            rate = float(value)
        except ValueError:
            messagebox.showerror("Error", "Invalid rate")
            return
        entry = self.get_stage_entry(self.selected_stage_id)
        if entry:
            entry["rate_override"] = rate
        self.maybe_auto_save()
        self.refresh_project_view()
        self.refresh_stats_tab()

    def clear_rate_override(self):
        if not self.project:
            return
        if not self.selected_stage_id:
            messagebox.showerror("Error", "Select a stage")
            return
        entry = self.get_stage_entry(self.selected_stage_id)
        if entry:
            entry["rate_override"] = None
        self.maybe_auto_save()
        self.refresh_project_view()
        self.refresh_stats_tab()

    def add_category(self):
        name = simpledialog.askstring("Add Category", "Category name")
        if not name:
            return
        self.settings.setdefault("categories", []).append(
            {"id": new_id("cat"), "name": name.strip(), "active": True}
        )
        save_settings(self.base_dir, self.settings)
        self.refresh_categories_tab()

    def rename_category(self):
        sel = self.category_list.curselection()
        if not sel:
            return
        idx = sel[0]
        category_id = self.category_ids[idx]
        name = simpledialog.askstring("Rename Category", "New name")
        if not name:
            return
        for c in self.settings.get("categories", []):
            if c.get("id") == category_id:
                c["name"] = name.strip()
        save_settings(self.base_dir, self.settings)
        self.refresh_categories_tab()

    def deactivate_category(self):
        sel = self.category_list.curselection()
        if not sel:
            return
        idx = sel[0]
        category_id = self.category_ids[idx]
        for c in self.settings.get("categories", []):
            if c.get("id") == category_id:
                c["active"] = False
        save_settings(self.base_dir, self.settings)
        self.refresh_categories_tab()

    def add_stage(self):
        sel = self.category_list.curselection()
        if not sel:
            return
        idx = sel[0]
        category_id = self.category_ids[idx]
        name = simpledialog.askstring("Add Stage", "Stage name")
        if not name:
            return
        rate_value = simpledialog.askstring("Add Stage", "Default rate EUR/h", initialvalue="55")
        try:
            rate = float(rate_value)
        except (ValueError, TypeError):
            messagebox.showerror("Error", "Invalid rate")
            return
        self.settings.setdefault("stages", []).append(
            {
                "id": new_id("stg"),
                "category_id": category_id,
                "name": name.strip(),
                "default_rate": rate,
                "active": True,
            }
        )
        save_settings(self.base_dir, self.settings)
        self.refresh_categories_tab()

    def rename_stage(self):
        sel = self.stage_list.selection()
        if not sel:
            return
        stage_id = sel[0]
        name = simpledialog.askstring("Rename Stage", "New name")
        if not name:
            return
        for s in self.settings.get("stages", []):
            if s.get("id") == stage_id:
                s["name"] = name.strip()
        save_settings(self.base_dir, self.settings)
        self.refresh_categories_tab()
        self.refresh_project_view()

    def set_stage_rate(self):
        sel = self.stage_list.selection()
        if not sel:
            return
        stage_id = sel[0]
        rate_value = simpledialog.askstring("Set Rate", "Default rate EUR/h")
        if rate_value is None:
            return
        try:
            rate = float(rate_value)
        except ValueError:
            messagebox.showerror("Error", "Invalid rate")
            return
        for s in self.settings.get("stages", []):
            if s.get("id") == stage_id:
                s["default_rate"] = rate
        save_settings(self.base_dir, self.settings)
        self.refresh_categories_tab()
        self.refresh_project_view()

    def deactivate_stage(self):
        sel = self.stage_list.selection()
        if not sel:
            return
        stage_id = sel[0]
        for s in self.settings.get("stages", []):
            if s.get("id") == stage_id:
                s["active"] = False
        save_settings(self.base_dir, self.settings)
        self.refresh_categories_tab()
        self.refresh_project_view()

    def export_project_summary(self):
        if not self.project:
            messagebox.showerror("Error", "No project loaded")
            return
        path = filedialog.asksaveasfilename(defaultextension=".csv", filetypes=[("CSV", "*.csv")])
        if not path:
            return
        export_project_summary_csv(self.project, self.settings, path)
        messagebox.showinfo("Export", "Project summary CSV exported")

    def export_project_sessions(self):
        if not self.project:
            messagebox.showerror("Error", "No project loaded")
            return
        path = filedialog.asksaveasfilename(defaultextension=".csv", filetypes=[("CSV", "*.csv")])
        if not path:
            return
        export_project_sessions_csv(self.project, self.settings, path)
        messagebox.showinfo("Export", "Project sessions CSV exported")

    def export_global_summary(self):
        path = filedialog.asksaveasfilename(defaultextension=".csv", filetypes=[("CSV", "*.csv")])
        if not path:
            return
        export_global_summary_csv(self.library, self.settings, path)
        messagebox.showinfo("Export", "Global summary CSV exported")

    def export_global_sessions(self):
        path = filedialog.asksaveasfilename(defaultextension=".csv", filetypes=[("CSV", "*.csv")])
        if not path:
            return
        export_global_sessions_csv(self.library, self.settings, path)
        messagebox.showinfo("Export", "Global sessions CSV exported")

    def export_project_html(self):
        if not self.project:
            messagebox.showerror("Error", "No project loaded")
            return
        path = filedialog.asksaveasfilename(defaultextension=".html", filetypes=[("HTML", "*.html")])
        if not path:
            return
        export_project_html(self.project, self.settings, path)
        self.open_html_in_chrome(path)
        messagebox.showinfo("Export", "Project HTML exported and opened in Chrome")

    def export_global_html(self):
        path = filedialog.asksaveasfilename(defaultextension=".html", filetypes=[("HTML", "*.html")])
        if not path:
            return
        export_global_html(self.library, self.settings, path)
        self.open_html_in_chrome(path)
        messagebox.showinfo("Export", "Global HTML exported and opened in Chrome")

    def export_google_sheets(self):
        messagebox.showinfo("Info", "Google Sheets export will be added after API setup")

    def on_tick(self):
        if self.timer_running and self.timer_last_start:
            elapsed = int((datetime.now() - self.timer_last_start).total_seconds())
            self.timer_label.config(text=f"Timer: {format_seconds(elapsed)}")
            self.refresh_project_view()
        self.root.after(1000, self.on_tick)

    def open_html_in_chrome(self, path):
        try:
            target = str(Path(path).resolve())
            if sys.platform == "darwin":
                subprocess.Popen(["open", "-a", "Google Chrome", target])
                return
            if sys.platform.startswith("win"):
                candidates = [
                    os.path.expandvars(r"%ProgramFiles%\\Google\\Chrome\\Application\\chrome.exe"),
                    os.path.expandvars(r"%ProgramFiles(x86)%\\Google\\Chrome\\Application\\chrome.exe"),
                ]
                for exe in candidates:
                    if os.path.exists(exe):
                        subprocess.Popen([exe, target])
                        return
                webbrowser.open(target)
                return
            for cmd in ("google-chrome", "chromium", "chromium-browser"):
                if shutil.which(cmd):
                    subprocess.Popen([cmd, target])
                    return
            webbrowser.open(target)
        except Exception:
            webbrowser.open(str(path))


def run_app():
    base_dir = Path(__file__).resolve().parent.parent
    root = tk.Tk()
    App(root, base_dir)
    root.mainloop()
