import csv
import json
import os
import subprocess
import tempfile
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from analysis_tools import open_analysis_tools_window

APP_DIR = Path(__file__).resolve().parent
PS_HELPER = APP_DIR / "invoke-sql-json.ps1"
SAVED_QUERIES_FILE = APP_DIR / "saved_queries.json"
CONFIG_FILE = APP_DIR / "sumtotal_config.json"
ENV_FILE = APP_DIR / ".env"

PALETTE = {
    "bg": "#0b1722",
    "panel": "#112435",
    "panel_alt": "#173349",
    "card": "#f3efe4",
    "card_alt": "#e7f1f4",
    "ink": "#12202b",
    "muted": "#5c6c78",
    "line": "#2c4357",
    "accent": "#eb6b56",
    "accent_2": "#15aabf",
    "accent_3": "#f3b431",
    "tree_bg": "#fffdfa",
    "tree_alt": "#f6f2e7",
}

TABLE_LIST_SQL = """
SELECT TABLE_SCHEMA, TABLE_NAME
FROM INFORMATION_SCHEMA.TABLES
WHERE TABLE_TYPE = 'BASE TABLE'
ORDER BY TABLE_SCHEMA, TABLE_NAME;
""".strip()


def run_sql_query(query: str) -> dict:
    command = [
        "powershell",
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        str(PS_HELPER),
        "-Query",
        query,
    ]

    completed = subprocess.run(
        command,
        cwd=str(APP_DIR),
        capture_output=True,
        text=True,
        encoding="utf-8",
    )

    if completed.returncode != 0:
        raise RuntimeError(completed.stderr.strip() or completed.stdout.strip() or "Unknown query error.")

    payload = completed.stdout.strip()
    if not payload:
        return {"columns": [], "rows": [], "rowCount": 0}

    return json.loads(payload)


def load_json_list(path: Path) -> list:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def load_sumtotal_config() -> dict:
    if not CONFIG_FILE.exists():
        return {"table_groups": {}, "key_mappings": [], "join_templates": [], "join_rules": []}
    with CONFIG_FILE.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def read_env_value(name: str, default: str = "") -> str:
    if not ENV_FILE.exists():
        return default

    for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
        trimmed = line.strip()
        if not trimmed or trimmed.startswith("#") or "=" not in trimmed:
            continue
        key, value = trimmed.split("=", 1)
        if key.strip() == name:
            return value.strip().strip("\"'")
    return default


class SqlQueryTool:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("SumTotal SQL Workbench")
        self.root.geometry("1500x920")
        self.root.minsize(1220, 760)
        self.root.configure(bg=PALETTE["bg"])

        self.saved_queries = load_json_list(SAVED_QUERIES_FILE)
        self.sumtotal_config = load_sumtotal_config()
        self.current_result = {"columns": [], "rows": [], "rowCount": 0}
        self.table_names = []
        self.curated_tables = self._build_curated_table_index()
        self.visible_tables = []
        self.saved_query_index = {}
        self.join_template_index = {}
        self.join_suggestion_index = {}
        self.discovered_lookup = set()

        self.status_var = tk.StringVar(value="Ready.")
        self.search_var = tk.StringVar()
        self.connection_var = tk.StringVar(
            value=f"{read_env_value('SQL_DATABASE', 'Database')} on {read_env_value('SQL_SERVER', 'Server')}"
        )
        self.result_var = tk.StringVar(value="No query run yet.")

        self._configure_styles()
        self._build_ui()
        self._populate_saved_queries()
        self.root.after(150, self.load_tables)

    def _configure_styles(self) -> None:
        style = ttk.Style()
        style.theme_use("clam")
        style.configure("Treeview", background=PALETTE["tree_bg"], fieldbackground=PALETTE["tree_bg"], foreground=PALETTE["ink"], rowheight=28, bordercolor=PALETTE["line"])
        style.configure("Treeview.Heading", background=PALETTE["panel_alt"], foreground="white", relief="flat", padding=6)
        style.map("Treeview", background=[("selected", "#d8eef2")], foreground=[("selected", PALETTE["ink"])])

    def _build_ui(self) -> None:
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(1, weight=1)

        self.banner = tk.Canvas(self.root, height=120, bg=PALETTE["bg"], highlightthickness=0)
        self.banner.grid(row=0, column=0, sticky="ew")
        self.banner.bind("<Configure>", self._draw_banner)

        content = tk.Frame(self.root, bg=PALETTE["bg"], padx=16, pady=10)
        content.grid(row=1, column=0, sticky="nsew")
        content.columnconfigure(1, weight=1)
        content.rowconfigure(0, weight=1)

        sidebar = tk.Frame(content, bg=PALETTE["panel"], width=360, padx=14, pady=14, highlightthickness=1, highlightbackground=PALETTE["line"])
        sidebar.grid(row=0, column=0, sticky="nsew", padx=(0, 14))
        sidebar.grid_propagate(False)
        sidebar.columnconfigure(0, weight=1)
        sidebar.rowconfigure(2, weight=3)
        sidebar.rowconfigure(5, weight=2)
        sidebar.rowconfigure(7, weight=2)

        self._section_label(sidebar, "Known Tables", 0)
        search_entry = tk.Entry(sidebar, textvariable=self.search_var, bg=PALETTE["panel_alt"], fg="white", insertbackground="white", relief="flat", font=("Segoe UI", 10))
        search_entry.grid(row=1, column=0, sticky="ew", pady=(4, 8), ipady=6)
        search_entry.bind("<KeyRelease>", self.filter_tables)

        self.tables_list = self._make_listbox(sidebar, selectmode=tk.EXTENDED)
        self.tables_list.grid(row=2, column=0, sticky="nsew")
        self.tables_list.bind("<Double-Button-1>", self.insert_table_query)
        self.tables_list.bind("<<ListboxSelect>>", self.on_table_selection_changed)

        table_buttons = tk.Frame(sidebar, bg=PALETTE["panel"])
        table_buttons.grid(row=3, column=0, sticky="ew", pady=(8, 12))
        for idx in range(3):
            table_buttons.columnconfigure(idx, weight=1)

        self._action_button(table_buttons, "Refresh", self.load_tables, 0, "secondary")
        self._action_button(table_buttons, "Use Table", self.insert_table_query, 1, "primary")
        self._action_button(table_buttons, "Suggest", self.populate_join_suggestions, 2, "secondary")

        self._section_label(sidebar, "Saved Queries", 4)
        self.saved_queries_list = self._make_listbox(sidebar)
        self.saved_queries_list.grid(row=5, column=0, sticky="nsew", pady=(4, 0))
        self.saved_queries_list.bind("<Double-Button-1>", self.load_selected_saved_query)

        self._section_label(sidebar, "Join Templates", 6)
        self.join_templates_list = self._make_listbox(sidebar)
        self.join_templates_list.grid(row=7, column=0, sticky="nsew", pady=(4, 0))
        self.join_templates_list.bind("<Double-Button-1>", self.load_selected_join_template)

        main = tk.Frame(content, bg=PALETTE["bg"])
        main.grid(row=0, column=1, sticky="nsew")
        main.columnconfigure(0, weight=1)
        main.rowconfigure(2, weight=1)

        summary_row = tk.Frame(main, bg=PALETTE["bg"])
        summary_row.grid(row=0, column=0, sticky="ew")
        summary_row.columnconfigure(0, weight=2)
        summary_row.columnconfigure(1, weight=1)
        summary_row.columnconfigure(2, weight=1)

        self.editor_card = self._card(summary_row, 0, 0, padx=(0, 12))
        self.editor_card.columnconfigure(0, weight=1)
        self.editor_card.rowconfigure(2, weight=1)
        self._card_heading(self.editor_card, "SQL Editor", "Ad hoc queries, saved snippets, or join starters.", 0)

        self.query_text = tk.Text(self.editor_card, wrap="none", height=11, font=("Consolas", 10), bg="#fffef8", fg=PALETTE["ink"], insertbackground=PALETTE["ink"], relief="flat", padx=12, pady=12)
        self.query_text.grid(row=2, column=0, sticky="nsew", pady=(8, 0))
        editor_scroll = ttk.Scrollbar(self.editor_card, orient="vertical", command=self.query_text.yview)
        editor_scroll.grid(row=2, column=1, sticky="ns", pady=(8, 0))
        self.query_text.configure(yscrollcommand=editor_scroll.set)

        connection_card = self._accent_card(summary_row, 0, 1, color=PALETTE["accent_2"], padx=(0, 12))
        self._stat_block(connection_card, "Connection", self.connection_var, "Live values from .env")

        result_card = self._accent_card(summary_row, 0, 2, color=PALETTE["accent_3"])
        self._stat_block(result_card, "Result Set", self.result_var, "Clipboard, CSV, or Excel")

        actions = tk.Frame(main, bg=PALETTE["bg"], pady=12)
        actions.grid(row=1, column=0, sticky="ew")
        for idx in range(8):
            actions.columnconfigure(idx, weight=1)

        self._action_button(actions, "Run Query", self.run_editor_query, 0, "primary")
        self._action_button(actions, "Load Saved", self.load_selected_saved_query, 1, "secondary")
        self._action_button(actions, "Load Template", self.load_selected_join_template, 2, "secondary")
        self._action_button(actions, "Use Suggestion", self.load_selected_join_suggestion, 3, "secondary")
        self._action_button(actions, "Copy Results", self.copy_results, 4, "secondary")
        self._action_button(actions, "Export CSV", self.export_csv, 5, "secondary")
        self._action_button(actions, "Open In Excel", self.open_in_excel, 6, "secondary")
        self._action_button(actions, "Analysis Tools", self.open_analysis_tools, 7, "secondary")

        results_card = self._card(main, 2, 0)
        results_card.columnconfigure(0, weight=1)
        results_card.rowconfigure(2, weight=1)
        self._card_heading(results_card, "Results", "Wide tables stay scrollable, copyable, and exportable.", 0)

        self.results_tree = ttk.Treeview(results_card, show="headings")
        self.results_tree.grid(row=2, column=0, sticky="nsew", pady=(8, 0))
        results_scroll_y = ttk.Scrollbar(results_card, orient="vertical", command=self.results_tree.yview)
        results_scroll_y.grid(row=2, column=1, sticky="ns", pady=(8, 0))
        self.results_tree.configure(yscrollcommand=results_scroll_y.set)
        results_scroll_x = ttk.Scrollbar(results_card, orient="horizontal", command=self.results_tree.xview)
        results_scroll_x.grid(row=3, column=0, sticky="ew")
        self.results_tree.configure(xscrollcommand=results_scroll_x.set)

        lower = tk.Frame(main, bg=PALETTE["bg"], pady=12)
        lower.grid(row=3, column=0, sticky="ew")
        lower.columnconfigure(0, weight=1)
        lower.columnconfigure(1, weight=1)

        metadata_card = self._card(lower, 0, 0, padx=(0, 12))
        metadata_card.columnconfigure(0, weight=1)
        metadata_card.rowconfigure(2, weight=1)
        self._card_heading(metadata_card, "Metadata", "Mappings, table hints, and selected object context.", 0)

        self.metadata_text = tk.Text(metadata_card, wrap="word", height=10, font=("Consolas", 10), bg=PALETTE["card_alt"], fg=PALETTE["ink"], relief="flat", padx=12, pady=12)
        self.metadata_text.grid(row=2, column=0, sticky="nsew", pady=(8, 0))
        self.metadata_text.configure(state="disabled")

        suggestions_card = self._card(lower, 0, 1)
        suggestions_card.columnconfigure(0, weight=1)
        suggestions_card.rowconfigure(2, weight=1)
        self._card_heading(suggestions_card, "Join Suggestions", "Select one or more tables to generate likely join paths.", 0)

        self.join_suggestions_list = tk.Listbox(suggestions_card, exportselection=False, bg="#fffef8", fg=PALETTE["ink"], selectbackground="#f8d8d1", selectforeground=PALETTE["ink"], font=("Segoe UI", 10), activestyle="none", relief="flat", highlightthickness=0)
        self.join_suggestions_list.grid(row=2, column=0, sticky="nsew", pady=(8, 0))
        self.join_suggestions_list.bind("<Double-Button-1>", self.load_selected_join_suggestion)

        status = tk.Label(self.root, textvariable=self.status_var, anchor="w", bg=PALETTE["panel"], fg="#d7e6f0", padx=14, pady=8, font=("Segoe UI", 10))
        status.grid(row=2, column=0, sticky="ew")

    def _draw_banner(self, _event=None) -> None:
        self.banner.delete("all")
        width = self.banner.winfo_width()
        height = self.banner.winfo_height()
        self.banner.create_rectangle(0, 0, width, height, fill=PALETTE["bg"], outline="")
        self.banner.create_rectangle(18, 18, width - 18, height - 18, fill=PALETTE["panel"], outline="")
        self.banner.create_rectangle(18, height - 26, width - 18, height - 18, fill=PALETTE["accent"], outline="")

        for index in range(18):
            x = 40 + index * 72
            y = 30 + (index % 3) * 18
            color = PALETTE["accent_2"] if index % 2 == 0 else PALETTE["accent_3"]
            self.banner.create_oval(x, y, x + 6, y + 6, fill=color, outline="")

        self.banner.create_oval(width - 220, -30, width + 40, 180, fill=PALETTE["panel_alt"], outline="")
        self.banner.create_oval(width - 120, 10, width + 80, 150, fill=PALETTE["accent_2"], outline="", stipple="gray25")
        self.banner.create_text(48, 42, text="SumTotal SQL Workbench", anchor="w", fill="white", font=("Segoe UI Semibold", 22))
        self.banner.create_text(48, 74, text="Curated tables, join hints, ad hoc SQL, and one-click Excel handoff.", anchor="w", fill="#d7e6f0", font=("Segoe UI", 11))
        self.banner.create_text(width - 44, 42, text=self.connection_var.get(), anchor="e", fill="#f3efe4", font=("Segoe UI Semibold", 12))
        self.banner.create_text(width - 44, 72, text="Use Ctrl-click in Known Tables to select multiple tables for join suggestions.", anchor="e", fill="#d7e6f0", font=("Segoe UI", 10))

    def _make_listbox(self, parent: tk.Widget, selectmode=tk.SINGLE) -> tk.Listbox:
        return tk.Listbox(parent, exportselection=False, selectmode=selectmode, bg=PALETTE["panel_alt"], fg="white", selectbackground=PALETTE["accent"], selectforeground="white", font=("Segoe UI", 10), relief="flat", highlightthickness=0, activestyle="none")

    def _section_label(self, parent: tk.Widget, text: str, row: int) -> None:
        tk.Label(parent, text=text, bg=PALETTE["panel"], fg="#f7f1e3", font=("Segoe UI Semibold", 11), anchor="w").grid(row=row, column=0, sticky="w")

    def _action_button(self, parent: tk.Widget, text: str, command, column: int, tone: str) -> None:
        bg = PALETTE["accent"] if tone == "primary" else PALETTE["panel_alt"]
        tk.Button(parent, text=text, command=command, bg=bg, fg="white", activebackground=PALETTE["accent_3"] if tone == "primary" else "#2a5a79", activeforeground="white", relief="flat", bd=0, padx=10, pady=8, font=("Segoe UI Semibold", 9), cursor="hand2").grid(row=0, column=column, sticky="ew", padx=4)

    def _card(self, parent: tk.Widget, row: int, column: int, padx=(0, 0)) -> tk.Frame:
        card = tk.Frame(parent, bg=PALETTE["card"], padx=14, pady=12, highlightthickness=1, highlightbackground="#d9d1bf")
        card.grid(row=row, column=column, sticky="nsew", padx=padx)
        return card

    def _accent_card(self, parent: tk.Widget, row: int, column: int, color: str, padx=(0, 0)) -> tk.Frame:
        card = tk.Frame(parent, bg=color, padx=14, pady=12)
        card.grid(row=row, column=column, sticky="nsew", padx=padx)
        return card

    def _card_heading(self, parent: tk.Widget, title: str, subtitle: str, row: int) -> None:
        tk.Label(parent, text=title, bg=parent["bg"], fg=PALETTE["ink"], font=("Segoe UI Semibold", 13)).grid(row=row, column=0, sticky="w")
        tk.Label(parent, text=subtitle, bg=parent["bg"], fg=PALETTE["muted"], font=("Segoe UI", 9)).grid(row=row + 1, column=0, sticky="w")

    def _stat_block(self, parent: tk.Widget, title: str, variable: tk.StringVar, subtitle: str) -> None:
        tk.Label(parent, text=title, bg=parent["bg"], fg="white", font=("Segoe UI Semibold", 12)).pack(anchor="w")
        tk.Label(parent, textvariable=variable, bg=parent["bg"], fg="white", font=("Segoe UI", 14)).pack(anchor="w", pady=(10, 4))
        tk.Label(parent, text=subtitle, bg=parent["bg"], fg="#e7f7fa", font=("Segoe UI", 9)).pack(anchor="w")

    def set_status(self, message: str) -> None:
        self.status_var.set(message)
        self.root.update_idletasks()

    def _populate_saved_queries(self) -> None:
        self.saved_queries_list.delete(0, tk.END)
        self.saved_query_index.clear()
        for index, query in enumerate(self.saved_queries):
            label = f"[{query.get('category', 'General')}] {query['name']}"
            self.saved_queries_list.insert(tk.END, label)
            self.saved_query_index[index] = query

        self.join_templates_list.delete(0, tk.END)
        self.join_template_index.clear()
        for index, template in enumerate(self.sumtotal_config.get("join_templates", [])):
            label = f"{template['name']} ({', '.join(template.get('tables', []))})"
            self.join_templates_list.insert(tk.END, label)
            self.join_template_index[index] = template

        self._set_metadata_text(self._build_metadata_summary())
        self.populate_join_suggestions()

    def _build_curated_table_index(self) -> dict:
        curated = {}
        for group_name, table_names in self.sumtotal_config.get("table_groups", {}).items():
            for table_name in table_names:
                curated.setdefault(table_name, set()).add(group_name)
        return curated

    def _build_metadata_summary(self) -> str:
        lines = ["Key mappings:"]
        for mapping in self.sumtotal_config.get("key_mappings", []):
            lines.append(f"  {mapping['label']} -> {mapping['maps_to']}")

        lines.append("")
        lines.append("Join rule coverage:")
        for rule in self.sumtotal_config.get("join_rules", []):
            lines.append(f"  {rule['left_table']} <-> {rule['right_table']}: {rule['description']}")
        return "\n".join(lines)

    def _set_metadata_text(self, value: str) -> None:
        self.metadata_text.configure(state="normal")
        self.metadata_text.delete("1.0", tk.END)
        self.metadata_text.insert("1.0", value)
        self.metadata_text.configure(state="disabled")

    def load_tables(self) -> None:
        self.set_status("Loading tables from the database...")
        try:
            result = run_sql_query(TABLE_LIST_SQL)
            discovered_tables = [f"{row['TABLE_SCHEMA']}.{row['TABLE_NAME']}" for row in result["rows"]]
            normalized_lookup = set()
            for item in discovered_tables:
                normalized_lookup.add(item)
                if item.startswith("dbo."):
                    normalized_lookup.add(item[4:])

            combined_names = set(discovered_tables)
            combined_names.update(self.curated_tables.keys())
            self.table_names = sorted(combined_names, key=lambda name: (self._table_sort_group(name), name.lower()))
            self.discovered_lookup = normalized_lookup
            self.filter_tables()
            self.set_status(f"Loaded {len(discovered_tables)} database tables and {len(self.curated_tables)} curated entries.")
        except Exception as exc:
            messagebox.showerror("Table Load Failed", str(exc))
            self.set_status("Failed to load tables.")

    def filter_tables(self, _event=None) -> None:
        search_text = self.search_var.get().strip().lower()
        previous = set(self.get_selected_tables())
        self.tables_list.delete(0, tk.END)
        self.visible_tables = []

        for table_name in self.table_names:
            groups = sorted(self.curated_tables.get(table_name, []))
            available = self._is_table_available(table_name)
            searchable_text = " ".join([table_name, " ".join(groups)]).lower()
            if search_text and search_text not in searchable_text:
                continue

            prefix = "DB" if available else "CFG"
            group_text = ", ".join(groups) if groups else "Discovered"
            label = f"[{prefix}] {table_name} ({group_text})"
            self.tables_list.insert(tk.END, label)
            self.visible_tables.append(table_name)

        for index, table_name in enumerate(self.visible_tables):
            if table_name in previous:
                self.tables_list.selection_set(index)

        self.populate_join_suggestions()

    def _table_sort_group(self, table_name: str) -> int:
        groups = self.curated_tables.get(table_name, set())
        priorities = {"MVP": 0, "Core": 1, "Analytics": 2, "Supporting": 3, "OData": 4}
        if not groups:
            return 99
        return min(priorities.get(group, 50) for group in groups)

    def _is_table_available(self, table_name: str) -> bool:
        if table_name in self.discovered_lookup:
            return True
        if "." not in table_name and f"dbo.{table_name}" in self.discovered_lookup:
            return True
        return False

    def get_selected_tables(self) -> list:
        return [self.visible_tables[index] for index in self.tables_list.curselection() if index < len(self.visible_tables)]

    def on_table_selection_changed(self, _event=None) -> None:
        selected_tables = self.get_selected_tables()
        if not selected_tables:
            self._set_metadata_text(self._build_metadata_summary())
        elif len(selected_tables) == 1:
            self._set_metadata_text(self._build_table_metadata(selected_tables[0]))
        else:
            self._set_metadata_text(self._build_selection_metadata(selected_tables))
        self.populate_join_suggestions()

    def insert_table_query(self, _event=None) -> None:
        selected_tables = self.get_selected_tables()
        if not selected_tables:
            messagebox.showinfo("Select Table", "Choose at least one table first.")
            return

        table_name = selected_tables[0]
        sql = f"SELECT TOP 100 *\nFROM {table_name};"
        self.query_text.delete("1.0", tk.END)
        self.query_text.insert("1.0", sql)
        self._set_metadata_text(self._build_table_metadata(table_name))
        self.set_status(f"Loaded query for {table_name}.")

    def _build_table_metadata(self, table_name: str) -> str:
        lines = [f"Table: {table_name}"]
        groups = sorted(self.curated_tables.get(table_name, []))
        lines.append(f"Groups: {', '.join(groups) if groups else 'Discovered only'}")
        lines.append(f"Available in DB: {'Yes' if self._is_table_available(table_name) else 'Not confirmed'}")

        related_templates = [template["name"] for template in self.sumtotal_config.get("join_templates", []) if table_name in template.get("tables", [])]
        if related_templates:
            lines.append("")
            lines.append("Related join templates:")
            for template_name in related_templates:
                lines.append(f"  {template_name}")

        mappings = [mapping for mapping in self.sumtotal_config.get("key_mappings", []) if table_name.lower() in mapping["maps_to"].lower()]
        if mappings:
            lines.append("")
            lines.append("Relevant key mappings:")
            for mapping in mappings:
                lines.append(f"  {mapping['label']} -> {mapping['maps_to']}")
        return "\n".join(lines)

    def _build_selection_metadata(self, selected_tables: list) -> str:
        lines = ["Selection:"]
        for table in selected_tables:
            lines.append(f"  {table}")

        rules = self._matching_join_rules(selected_tables)
        lines.append("")
        lines.append("Known join edges:")
        if rules:
            for rule in rules:
                lines.append(f"  {rule['left_table']} -> {rule['right_table']} ({rule['description']})")
        else:
            lines.append("  None yet for this combination.")
        return "\n".join(lines)

    def load_selected_saved_query(self, _event=None) -> None:
        selection = self.saved_queries_list.curselection()
        if not selection:
            messagebox.showinfo("Select Query", "Choose a saved query first.")
            return

        query = self.saved_query_index[selection[0]]
        self.query_text.delete("1.0", tk.END)
        self.query_text.insert("1.0", query["sql"])
        self._set_metadata_text(query.get("description", ""))
        self.set_status(f"Loaded saved query: {query['name']}.")

    def load_selected_join_template(self, _event=None) -> None:
        selection = self.join_templates_list.curselection()
        if not selection:
            messagebox.showinfo("Select Join Template", "Choose a join template first.")
            return

        template = self.join_template_index[selection[0]]
        self.query_text.delete("1.0", tk.END)
        self.query_text.insert("1.0", template["sql"])
        self._set_metadata_text("\n".join([template["name"], "", template["description"], "", f"Tables: {', '.join(template.get('tables', []))}"]))
        self.set_status(f"Loaded join template: {template['name']}.")

    def populate_join_suggestions(self) -> None:
        selected_tables = self.get_selected_tables()
        suggestions = self._build_join_suggestions(selected_tables)
        self.join_suggestions_list.delete(0, tk.END)
        self.join_suggestion_index.clear()

        for index, suggestion in enumerate(suggestions):
            self.join_suggestions_list.insert(tk.END, suggestion["label"])
            self.join_suggestion_index[index] = suggestion

        if not suggestions:
            self.join_suggestions_list.insert(tk.END, "Select one or more related tables to see join suggestions.")

    def load_selected_join_suggestion(self, _event=None) -> None:
        selection = self.join_suggestions_list.curselection()
        if not selection or selection[0] not in self.join_suggestion_index:
            messagebox.showinfo("Select Suggestion", "Choose a join suggestion first.")
            return

        suggestion = self.join_suggestion_index[selection[0]]
        self.query_text.delete("1.0", tk.END)
        self.query_text.insert("1.0", suggestion["sql"])
        self._set_metadata_text(suggestion["description"])
        self.set_status(f"Loaded suggestion: {suggestion['name']}.")

    def _build_join_suggestions(self, selected_tables: list) -> list:
        suggestions = []

        for template in self.sumtotal_config.get("join_templates", []):
            template_tables = set(template.get("tables", []))
            if not selected_tables or set(selected_tables).issubset(template_tables):
                suggestions.append({
                    "name": template["name"],
                    "label": f"Template: {template['name']}",
                    "description": template["description"],
                    "sql": template["sql"],
                })

        if len(selected_tables) >= 2:
            chain_sql = self._build_auto_join_sql(selected_tables)
            if chain_sql:
                suggestions.insert(0, {
                    "name": "Auto-join selected tables",
                    "label": f"Auto-join: {' + '.join(selected_tables)}",
                    "description": f"Generated from known join rules for: {', '.join(selected_tables)}",
                    "sql": chain_sql,
                })

            for rule in self._matching_join_rules(selected_tables):
                suggestions.append({
                    "name": f"{rule['left_table']} to {rule['right_table']}",
                    "label": f"Rule: {rule['left_table']} -> {rule['right_table']}",
                    "description": rule["description"],
                    "sql": self._build_rule_sql(rule),
                })
        elif len(selected_tables) == 1:
            table_name = selected_tables[0]
            for rule in self.sumtotal_config.get("join_rules", []):
                if table_name in (rule["left_table"], rule["right_table"]):
                    other = rule["right_table"] if table_name == rule["left_table"] else rule["left_table"]
                    suggestions.append({
                        "name": f"{table_name} with {other}",
                        "label": f"Possible join: {table_name} + {other}",
                        "description": rule["description"],
                        "sql": self._build_rule_sql(rule),
                    })

        seen = set()
        unique = []
        for suggestion in suggestions:
            if suggestion["label"] in seen:
                continue
            seen.add(suggestion["label"])
            unique.append(suggestion)
        return unique[:12]

    def _matching_join_rules(self, selected_tables: list) -> list:
        selected_set = set(selected_tables)
        return [rule for rule in self.sumtotal_config.get("join_rules", []) if {rule["left_table"], rule["right_table"]}.issubset(selected_set)]

    def _build_rule_sql(self, rule: dict) -> str:
        alias_map = self._build_alias_map([rule["left_table"], rule["right_table"]])
        left_table = rule["left_table"]
        right_table = rule["right_table"]
        return (
            "SELECT TOP 100\n"
            f"    {alias_map[left_table]}.*,\n"
            f"    {alias_map[right_table]}.*\n"
            f"FROM {left_table} {alias_map[left_table]}\n"
            f"{rule.get('join_type', 'LEFT JOIN')} {right_table} {alias_map[right_table]}\n"
            f"    ON {rule['condition'].format(left=alias_map[left_table], right=alias_map[right_table])};"
        )

    def _build_auto_join_sql(self, selected_tables: list) -> str:
        rules = self._matching_join_rules(selected_tables)
        if not rules:
            return ""

        connected = [selected_tables[0]]
        remaining = set(selected_tables[1:])
        chosen_rules = []

        while remaining:
            progress = False
            for rule in rules:
                left = rule["left_table"]
                right = rule["right_table"]
                if left in connected and right in remaining:
                    connected.append(right)
                    remaining.remove(right)
                    chosen_rules.append(rule)
                    progress = True
                    break
                if right in connected and left in remaining:
                    connected.append(left)
                    remaining.remove(left)
                    chosen_rules.append(rule)
                    progress = True
                    break
            if not progress:
                return ""

        alias_map = self._build_alias_map(connected)
        lines = ["SELECT TOP 100"]
        for index, table_name in enumerate(connected):
            suffix = "," if index < len(connected) - 1 else ""
            lines.append(f"    {alias_map[table_name]}.*{suffix}")
        lines.append(f"FROM {connected[0]} {alias_map[connected[0]]}")

        already_joined = {connected[0]}
        pending = chosen_rules[:]
        while pending:
            for rule in list(pending):
                left = rule["left_table"]
                right = rule["right_table"]
                if left in already_joined and right not in already_joined:
                    lines.append(f"{rule.get('join_type', 'LEFT JOIN')} {right} {alias_map[right]}")
                    lines.append(f"    ON {rule['condition'].format(left=alias_map[left], right=alias_map[right])}")
                    already_joined.add(right)
                    pending.remove(rule)
                elif right in already_joined and left not in already_joined:
                    lines.append(f"{rule.get('join_type', 'LEFT JOIN')} {left} {alias_map[left]}")
                    lines.append(f"    ON {rule['condition'].format(left=alias_map[left], right=alias_map[right])}")
                    already_joined.add(left)
                    pending.remove(rule)
        lines[-1] = lines[-1] + ";"
        return "\n".join(lines)

    def _build_alias_map(self, table_names: list) -> dict:
        aliases = {}
        used = set()
        for table_name in table_names:
            short = table_name.split(".")[-1]
            if short.startswith("TBL_"):
                parts = [part for part in short.split("_") if part and part != "TBL"]
                alias = "".join(part[0].lower() for part in parts[:3]) or short[:2].lower()
            else:
                tokens = []
                token = ""
                for char in short:
                    if char.isupper() and token:
                        tokens.append(token)
                        token = char
                    else:
                        token += char
                if token:
                    tokens.append(token)
                alias = "".join(piece[0].lower() for piece in tokens[:3]) or short[:2].lower()
            if alias in used:
                counter = 2
                while f"{alias}{counter}" in used:
                    counter += 1
                alias = f"{alias}{counter}"
            aliases[table_name] = alias
            used.add(alias)
        return aliases

    def run_editor_query(self) -> None:
        query = self.query_text.get("1.0", tk.END).strip()
        if not query:
            messagebox.showinfo("Missing Query", "Enter a SQL query first.")
            return

        self.set_status("Running query...")
        self.root.config(cursor="watch")
        try:
            result = run_sql_query(query)
            self.current_result = result
            self.populate_results(result["columns"], result["rows"])
            self.result_var.set(f"{result['rowCount']} row(s)")
            self.set_status(f"Query complete. {result['rowCount']} row(s) returned.")
            self.banner.after(1, self._draw_banner)
        except Exception as exc:
            messagebox.showerror("Query Failed", str(exc))
            self.set_status("Query failed.")
        finally:
            self.root.config(cursor="")

    def populate_results(self, columns: list, rows: list) -> None:
        self.results_tree.delete(*self.results_tree.get_children())
        self.results_tree["columns"] = columns
        if not columns:
            return

        for column in columns:
            self.results_tree.heading(column, text=column)
            self.results_tree.column(column, width=150, anchor="w")

        self.results_tree.tag_configure("evenrow", background=PALETTE["tree_bg"])
        self.results_tree.tag_configure("oddrow", background=PALETTE["tree_alt"])
        for index, row in enumerate(rows):
            values = [row.get(column, "") for column in columns]
            tag = "oddrow" if index % 2 else "evenrow"
            self.results_tree.insert("", tk.END, values=values, tags=(tag,))

    def copy_results(self) -> None:
        columns = self.current_result.get("columns", [])
        rows = self.current_result.get("rows", [])
        if not columns:
            messagebox.showinfo("No Results", "Run a query first.")
            return

        lines = ["\t".join(columns)]
        for row in rows:
            values = [str(row.get(column, "")) if row.get(column) is not None else "" for column in columns]
            lines.append("\t".join(values))
        self.root.clipboard_clear()
        self.root.clipboard_append("\n".join(lines))
        self.set_status("Results copied to clipboard.")

    def export_csv(self) -> None:
        columns = self.current_result.get("columns", [])
        rows = self.current_result.get("rows", [])
        if not columns:
            messagebox.showinfo("No Results", "Run a query first.")
            return

        destination = filedialog.asksaveasfilename(title="Export Results to CSV", defaultextension=".csv", filetypes=[("CSV files", "*.csv"), ("All files", "*.*")])
        if not destination:
            return
        self._write_csv(Path(destination), columns, rows)
        self.set_status(f"Exported CSV to {destination}.")

    def open_in_excel(self) -> None:
        columns = self.current_result.get("columns", [])
        rows = self.current_result.get("rows", [])
        if not columns:
            messagebox.showinfo("No Results", "Run a query first.")
            return

        destination = Path(tempfile.gettempdir()) / "sql_query_tool_results.csv"
        self._write_csv(destination, columns, rows)
        os.startfile(str(destination))
        self.set_status(f"Opened results in Excel via {destination}.")

    def open_analysis_tools(self) -> None:
        open_analysis_tools_window(self.root, run_sql_query, PALETTE)

    @staticmethod
    def _write_csv(path: Path, columns: list, rows: list) -> None:
        with path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            writer.writerow(columns)
            for row in rows:
                writer.writerow([row.get(column, "") for column in columns])


def main() -> None:
    if not PS_HELPER.exists():
        raise SystemExit(f"Missing helper script: {PS_HELPER}")

    root = tk.Tk()
    app = SqlQueryTool(root)
    app.query_text.insert("1.0", "SELECT TOP 100 *\nFROM Person;")
    root.mainloop()


if __name__ == "__main__":
    main()
