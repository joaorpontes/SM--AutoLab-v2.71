from __future__ import annotations

import re
import tkinter as tk
from collections.abc import Callable, Mapping
from tkinter import messagebox, ttk

import customtkinter as ctk

from spreadsheet_model import (
    COLUMN_LETTERS,
    COLUMN_NAMES,
    DEFAULT_VISIBLE_ROWS,
    MAX_ROWS,
    CellChange,
    SpreadsheetModel,
    SpreadsheetValidationError,
    parse_clipboard,
)

SaveCallback = Callable[[dict[str, str], bool], bool]


def _color(value) -> str:
    if isinstance(value, (tuple, list)):
        return value[1] if ctk.get_appearance_mode().lower() == "dark" else value[0]
    return str(value)


class SpreadsheetEditor:
    """Editor tabular com cabeçalhos fixos e edição segura por célula."""

    def __init__(
        self,
        parent,
        cells: Mapping[str, object] | None,
        on_save: SaveCallback,
        on_close: Callable[[], None],
        palette,
    ):
        self.parent = parent
        self.model = SpreadsheetModel(cells)
        self.on_save = on_save
        self.on_close = on_close
        self.palette = palette
        self.window = ctk.CTkToplevel(parent)
        self.tree: ttk.Treeview | None = None
        self._active_cell = (0, 0)
        self._selection_mode = ("cell", 0)
        self._undo_stack: list[list[CellChange]] = []
        self._redo_stack: list[list[CellChange]] = []
        self._editor: ttk.Entry | None = None
        self._selection_label: tk.Label | None = None
        self._range_labels: list[tk.Label] = []
        self._dirty = False
        self._closing = False
        self._row_count = DEFAULT_VISIBLE_ROWS
        self.address_var = tk.StringVar(value="A1")
        self._build()

    def _build(self):
        window = self.window
        window.title("Planilha — SM AutoLab")
        window.geometry("1280x760")
        window.minsize(900, 560)
        window.transient(self.parent)
        window.configure(fg_color=self.palette.BG)
        window.protocol("WM_DELETE_WINDOW", self._request_close)

        header = ctk.CTkFrame(window, fg_color=self.palette.CARD, corner_radius=0, height=82)
        header.pack(fill="x")
        header.pack_propagate(False)

        left = ctk.CTkFrame(header, fg_color="transparent")
        left.pack(side="left", fill="y", padx=(22, 8), pady=13)
        ctk.CTkLabel(
            left,
            text="Planilha",
            text_color=self.palette.TEXT,
            font=("Segoe UI", 22, "bold"),
        ).pack(side="left", padx=(0, 14))

        self.undo_button = ctk.CTkButton(
            left,
            text="↶",
            command=self.undo,
            width=38,
            height=34,
            corner_radius=6,
            fg_color="transparent",
            hover_color=("#EDEDED", "#3A4147"),
            text_color=self.palette.TEXT,
            font=("Segoe UI Symbol", 19, "bold"),
        )
        self.undo_button.pack(side="left", padx=2)
        self.redo_button = ctk.CTkButton(
            left,
            text="↷",
            command=self.redo,
            width=38,
            height=34,
            corner_radius=6,
            fg_color="transparent",
            hover_color=("#EDEDED", "#3A4147"),
            text_color=self.palette.TEXT,
            font=("Segoe UI Symbol", 19, "bold"),
        )
        self.redo_button.pack(side="left", padx=2)

        ctk.CTkLabel(
            left,
            text="Ir para",
            text_color=self.palette.SUBTEXT,
            font=("Segoe UI", 11),
        ).pack(side="left", padx=(14, 5))
        self.address_entry = ctk.CTkEntry(
            left,
            textvariable=self.address_var,
            width=68,
            height=32,
            corner_radius=5,
            border_color=self.palette.BORDER,
            fg_color=self.palette.CARD,
            text_color=self.palette.TEXT,
            justify="center",
            font=("Segoe UI", 11, "bold"),
        )
        self.address_entry.pack(side="left")
        self.address_entry.bind("<Return>", self._go_to_address)

        self.counter_label = ctk.CTkLabel(
            left,
            text="0 linhas preenchidas",
            text_color=self.palette.SUBTEXT,
            font=("Segoe UI", 11),
        )
        self.counter_label.pack(side="left", padx=(14, 0))

        actions = ctk.CTkFrame(header, fg_color="transparent")
        actions.pack(side="right", padx=22, pady=13)
        ctk.CTkButton(
            actions,
            text="Limpar",
            command=self.clear,
            width=96,
            height=44,
            corner_radius=7,
            fg_color=self.palette.CARD,
            hover_color=("#FDECEC", "#3A2424"),
            border_width=1,
            border_color=self.palette.ERROR,
            text_color=self.palette.ERROR,
            font=("Segoe UI", 12, "bold"),
        ).pack(side="left", padx=(0, 8))
        ctk.CTkButton(
            actions,
            text="Salvar e Sair",
            command=lambda: self.save(False),
            width=135,
            height=44,
            corner_radius=7,
            fg_color=self.palette.CARD,
            hover_color=("#F3F3F3", "#3A4147"),
            border_width=1,
            border_color=self.palette.BORDER,
            text_color=self.palette.TEXT,
            font=("Segoe UI", 12, "bold"),
        ).pack(side="left", padx=4)
        ctk.CTkButton(
            actions,
            text="Salvar e Iniciar",
            command=lambda: self.save(True),
            width=168,
            height=44,
            corner_radius=7,
            fg_color=self.palette.ACCENT,
            hover_color=self.palette.ACCENT_HOVER,
            text_color="#FFFFFF",
            font=("Segoe UI", 13, "bold"),
        ).pack(side="left", padx=(8, 0))

        body = ctk.CTkFrame(window, fg_color=self.palette.BG, corner_radius=0)
        body.pack(fill="both", expand=True, padx=14, pady=(14, 8))
        body.grid_rowconfigure(0, weight=1)
        body.grid_columnconfigure(0, weight=1)

        style = ttk.Style(window)
        style_name = f"AutoLab{id(self)!s}.Treeview"
        style.configure(
            style_name,
            background=_color(self.palette.CARD),
            fieldbackground=_color(self.palette.CARD),
            foreground=_color(self.palette.TEXT),
            bordercolor=_color(self.palette.BORDER),
            lightcolor=_color(self.palette.BORDER),
            darkcolor=_color(self.palette.BORDER),
            rowheight=29,
            font=("Segoe UI", 10),
        )
        style.configure(
            f"{style_name}.Heading",
            background=_color(("#F1F1F1", "#343B41")),
            foreground=_color(self.palette.TEXT),
            bordercolor=_color(self.palette.BORDER),
            relief="flat",
            font=("Segoe UI", 10, "bold"),
            padding=(6, 7),
        )
        style.map(
            style_name,
            background=[("selected", _color(("#D9ECFA", "#184A70")))],
            foreground=[("selected", _color(self.palette.TEXT))],
        )

        tree = ttk.Treeview(
            body,
            columns=("qtd", "senha", "item"),
            show="tree headings",
            selectmode="browse",
            style=style_name,
        )
        self.tree = tree
        tree.heading("#0", text="Linha", anchor="center")
        tree.heading("qtd", text="Qtd", anchor="center", command=lambda: self._select_column(0))
        tree.heading("senha", text="Senha", anchor="center", command=lambda: self._select_column(1))
        tree.heading("item", text="Item", anchor="center", command=lambda: self._select_column(2))
        tree.column("#0", width=58, minwidth=58, stretch=False, anchor="center")
        tree.column("qtd", width=105, minwidth=80, stretch=False, anchor="center")
        tree.column("senha", width=220, minwidth=140, stretch=False, anchor="center")
        tree.column("item", width=640, minwidth=240, stretch=True, anchor="w")

        y_scroll = ttk.Scrollbar(body, orient="vertical", command=self._scroll_y)
        x_scroll = ttk.Scrollbar(body, orient="horizontal", command=self._scroll_x)
        tree.configure(
            yscrollcommand=lambda first, last: self._on_scrolled(y_scroll, first, last),
            xscrollcommand=lambda first, last: self._on_scrolled(x_scroll, first, last),
        )
        tree.grid(row=0, column=0, sticky="nsew")
        y_scroll.grid(row=0, column=1, sticky="ns")
        x_scroll.grid(row=1, column=0, sticky="ew")

        tree.tag_configure("even", background=_color(("#FFFFFF", "#2D3338")))
        tree.tag_configure("odd", background=_color(("#FAFAFA", "#292F34")))
        self._insert_rows(0, self._row_count)

        tree.bind("<Button-1>", self._on_click, add="+")
        tree.bind("<Double-Button-1>", self._on_double_click, add="+")
        tree.bind("<ButtonRelease-1>", lambda _event: self._schedule_selection(), add="+")
        tree.bind("<Configure>", lambda _event: self._schedule_selection(), add="+")
        tree.bind("<MouseWheel>", lambda _event: self._schedule_selection(), add="+")
        tree.bind("<Button-3>", self._show_context_menu)
        tree.bind("<Up>", lambda _event: self._move(-1, 0))
        tree.bind("<Down>", lambda _event: self._move(1, 0))
        tree.bind("<Left>", lambda _event: self._move(0, -1))
        tree.bind("<Right>", lambda _event: self._move(0, 1))
        tree.bind("<Tab>", lambda _event: self._move_tab(False))
        tree.bind("<Shift-Tab>", lambda _event: self._move_tab(True))
        tree.bind("<Return>", lambda _event: self._begin_edit())
        tree.bind("<F2>", lambda _event: self._begin_edit())
        tree.bind("<Delete>", self._delete_selection)
        tree.bind("<Control-c>", self.copy)
        tree.bind("<Control-v>", self.paste)
        tree.bind("<Control-z>", self.undo)
        tree.bind("<Control-y>", self.redo)
        tree.bind("<KeyPress>", self._start_typing, add="+")

        footer = ctk.CTkFrame(window, fg_color="transparent")
        footer.pack(fill="x", padx=20, pady=(0, 10))
        ctk.CTkLabel(
            footer,
            text=(
                "Duplo clique edita • Ctrl+C/Ctrl+V distribuem os dados • "
                "Clique nos títulos ou números para selecionar"
            ),
            text_color=self.palette.SUBTEXT,
            font=("Segoe UI", 10),
        ).pack(side="left")
        self.selection_status = ctk.CTkLabel(
            footer,
            text="3.000 linhas disponíveis",
            text_color=self.palette.SUBTEXT,
            font=("Segoe UI", 10, "bold"),
        )
        self.selection_status.pack(side="right")

        self._create_context_menu()
        self._update_toolbar()
        window.after(80, lambda: self._select_cell(0, 0))

    def _insert_rows(self, start: int, end: int):
        assert self.tree is not None
        for row in range(start, end):
            values = self.model.row_values(row)
            self.tree.insert(
                "",
                "end",
                iid=str(row),
                text=str(row + 1),
                values=values,
                tags=("even" if row % 2 == 0 else "odd",),
            )

    def _ensure_row(self, row: int):
        if not 0 <= row < self._row_count:
            raise IndexError("A linha informada está fora do limite da planilha.")

    def _refresh_row(self, row: int):
        if row < 0 or row >= self._row_count or self.tree is None:
            return
        tag = "even" if row % 2 == 0 else "odd"
        self.tree.item(str(row), values=self.model.row_values(row), tags=(tag,))

    def _on_click(self, event):
        assert self.tree is not None
        region = self.tree.identify_region(event.x, event.y)
        column_name = self.tree.identify_column(event.x)
        row_name = self.tree.identify_row(event.y)
        if not row_name or region not in ("cell", "tree"):
            return None
        row = int(row_name)
        if column_name == "#0":
            self._select_row(row)
            return "break"
        column = int(column_name[1:]) - 1
        if 0 <= column < 3:
            self._select_cell(row, column)
            return "break"
        return None

    def _on_double_click(self, event):
        assert self.tree is not None
        column_name = self.tree.identify_column(event.x)
        row_name = self.tree.identify_row(event.y)
        if row_name and column_name != "#0":
            self._select_cell(int(row_name), int(column_name[1:]) - 1)
            self.window.after_idle(self._begin_edit)
        return "break"

    def _select_cell(self, row: int, column: int):
        if self._closing:
            return "break"
        self._commit_editor()
        row = min(max(row, 0), MAX_ROWS - 1)
        column = min(max(column, 0), 2)
        self._ensure_row(row)
        self._active_cell = (row, column)
        self._selection_mode = ("cell", column)
        assert self.tree is not None
        self.tree.focus(str(row))
        self.tree.selection_set(str(row))
        self.tree.see(str(row))
        self.address_var.set(f"{COLUMN_LETTERS[column]}{row + 1}")
        self.selection_status.configure(text="3.000 linhas disponíveis")
        self._update_heading_selection()
        self.tree.focus_set()
        self._schedule_selection()
        return "break"

    def _select_row(self, row: int):
        self._commit_editor()
        row = min(max(row, 0), MAX_ROWS - 1)
        self._active_cell = (row, self._active_cell[1])
        self._selection_mode = ("row", row)
        assert self.tree is not None
        self.tree.focus(str(row))
        self.tree.selection_set(str(row))
        self.tree.see(str(row))
        self.address_var.set(f"{COLUMN_LETTERS[self._active_cell[1]]}{row + 1}")
        self.selection_status.configure(text=f"Linha {row + 1} selecionada • 3 células")
        self._update_heading_selection()
        self.tree.focus_set()
        self._schedule_selection()
        return "break"

    def _select_column(self, column: int):
        self._commit_editor()
        column = min(max(column, 0), 2)
        self._active_cell = (0, column)
        self._selection_mode = ("column", column)
        assert self.tree is not None
        self.tree.selection_remove(self.tree.selection())
        self.address_var.set(f"{COLUMN_LETTERS[column]}1")
        self.selection_status.configure(text=f"Coluna {COLUMN_NAMES[column]} selecionada • 3.000 células")
        self._update_heading_selection()
        self.tree.focus_set()
        self._schedule_selection()

    def _update_heading_selection(self):
        if self.tree is None:
            return
        selected_column = self._selection_mode[1] if self._selection_mode[0] == "column" else None
        for column, (identifier, title) in enumerate((("qtd", "Qtd"), ("senha", "Senha"), ("item", "Item"))):
            marker = "▼  " if column == selected_column else ""
            self.tree.heading(identifier, text=marker + title)

    def _schedule_selection(self):
        if not self._closing:
            self.window.after_idle(self._draw_selection)

    def _draw_selection(self):
        if self._closing or self._editor is not None or self.tree is None:
            return
        self._clear_range_labels()
        mode, index = self._selection_mode
        if mode == "column":
            if self._selection_label is not None:
                self._selection_label.place_forget()
            self._draw_column_selection(index)
            return
        if mode == "row":
            if self._selection_label is not None:
                self._selection_label.place_forget()
            return
        row, column = self._active_cell
        bounds = self.tree.bbox(str(row), f"#{column + 1}")
        if not bounds:
            if self._selection_label is not None:
                self._selection_label.place_forget()
            return
        x, y, width, height = bounds
        background = _color(("#FFFFFF", "#2D3338") if row % 2 == 0 else ("#FAFAFA", "#292F34"))
        if self._selection_label is None:
            self._selection_label = tk.Label(
                self.tree,
                bd=0,
                relief="flat",
                highlightthickness=2,
                highlightbackground=_color(self.palette.ACCENT),
                highlightcolor=_color(self.palette.ACCENT),
                font=("Segoe UI", 10),
            )
            self._selection_label.bind("<Button-1>", lambda _event: self.tree.focus_set())
            self._selection_label.bind("<Double-Button-1>", lambda _event: self._begin_edit())
            self._selection_label.bind("<MouseWheel>", self._scroll_from_overlay)
        self._selection_label.configure(
            text=self.model.get(row, column),
            bg=background,
            fg=_color(self.palette.TEXT),
            anchor="center" if column < 2 else "w",
            padx=5,
        )
        self._selection_label.place(x=x, y=y, width=width, height=height)
        self._selection_label.lift()

    def _clear_range_labels(self):
        for label in self._range_labels:
            try:
                label.destroy()
            except tk.TclError:
                pass
        self._range_labels.clear()

    def _visible_rows(self) -> list[int]:
        assert self.tree is not None
        self.tree.update_idletasks()
        rows: set[int] = set()
        height = max(self.tree.winfo_height(), 1)
        for y in range(1, height, 10):
            row_name = self.tree.identify_row(y)
            if row_name:
                rows.add(int(row_name))
        return sorted(rows)

    def _draw_column_selection(self, column: int):
        assert self.tree is not None
        background = _color(("#D9ECFA", "#184A70"))
        for row in self._visible_rows():
            bounds = self.tree.bbox(str(row), f"#{column + 1}")
            if not bounds:
                continue
            x, y, width, height = bounds
            label = tk.Label(
                self.tree,
                text=self.model.get(row, column),
                bg=background,
                fg=_color(self.palette.TEXT),
                bd=0,
                relief="flat",
                anchor="center" if column < 2 else "w",
                padx=5,
                font=("Segoe UI", 10),
            )
            label.bind("<Button-1>", lambda _event, r=row, c=column: self._select_cell(r, c))
            label.bind(
                "<Double-Button-1>",
                lambda _event, r=row, c=column: self._edit_selected_cell(r, c),
            )
            label.bind("<MouseWheel>", self._scroll_from_overlay)
            label.place(x=x, y=y, width=width, height=height)
            label.lift()
            self._range_labels.append(label)

    def _edit_selected_cell(self, row: int, column: int):
        self._select_cell(row, column)
        self.window.after_idle(self._begin_edit)
        return "break"

    def _scroll_from_overlay(self, event):
        assert self.tree is not None
        units = -1 if event.delta > 0 else 1
        self.tree.yview_scroll(units, "units")
        self._schedule_selection()
        return "break"

    def _begin_edit(self, initial_text: str | None = None):
        if self._closing or self.tree is None:
            return "break"
        self._commit_editor()
        row, column = self._active_cell
        bounds = self.tree.bbox(str(row), f"#{column + 1}")
        if not bounds:
            self.tree.see(str(row))
            self.window.after_idle(lambda: self._begin_edit(initial_text))
            return "break"
        if self._selection_label is not None:
            self._selection_label.place_forget()
        x, y, width, height = bounds
        editor = ttk.Entry(self.tree, font=("Segoe UI", 10), justify="center" if column < 2 else "left")
        self._editor = editor
        editor.insert(0, self.model.get(row, column) if initial_text is None else initial_text)
        editor.place(x=x, y=y, width=width, height=height)
        editor.focus_set()
        if initial_text is None:
            editor.selection_range(0, "end")
        editor.bind("<Return>", lambda _event: self._finish_and_move(1, 0))
        editor.bind("<Shift-Return>", lambda _event: self._finish_and_move(-1, 0))
        editor.bind("<Down>", lambda _event: self._finish_and_move(1, 0))
        editor.bind("<Up>", lambda _event: self._finish_and_move(-1, 0))
        editor.bind("<Tab>", lambda _event: self._finish_tab(False))
        editor.bind("<Shift-Tab>", lambda _event: self._finish_tab(True))
        editor.bind("<Escape>", self._cancel_editor)
        editor.bind("<FocusOut>", lambda _event: self._commit_editor())
        return "break"

    def _commit_editor(self):
        editor = self._editor
        if editor is None:
            return
        self._editor = None
        value = editor.get()
        try:
            editor.destroy()
        except tk.TclError:
            pass
        row, column = self._active_cell
        self._record_values([(row, column, value)])
        self._schedule_selection()

    def _cancel_editor(self, _event=None):
        editor = self._editor
        self._editor = None
        if editor is not None:
            try:
                editor.destroy()
            except tk.TclError:
                pass
        assert self.tree is not None
        self.tree.focus_set()
        self._schedule_selection()
        return "break"

    def _finish_and_move(self, row_delta: int, column_delta: int):
        self._commit_editor()
        row, column = self._active_cell
        return self._select_cell(row + row_delta, column + column_delta)

    def _finish_tab(self, backwards: bool):
        self._commit_editor()
        return self._move_tab(backwards)

    def _move(self, row_delta: int, column_delta: int):
        row, column = self._active_cell
        return self._select_cell(row + row_delta, column + column_delta)

    def _move_tab(self, backwards: bool):
        row, column = self._active_cell
        position = row * 3 + column + (-1 if backwards else 1)
        position = min(max(position, 0), MAX_ROWS * 3 - 1)
        return self._select_cell(position // 3, position % 3)

    def _start_typing(self, event):
        if self._editor is not None or event.state & 0x4:
            return None
        if event.keysym in {"space", "Return", "Tab", "Up", "Down", "Left", "Right", "Delete"}:
            return None
        if event.char and event.char.isprintable():
            return self._begin_edit(event.char)
        return None

    def _record_values(self, values: list[tuple[int, int, object]]):
        changes = self.model.apply(values)
        if not changes:
            return
        self._undo_stack.append(changes)
        self._undo_stack[:] = self._undo_stack[-100:]
        self._redo_stack.clear()
        self._dirty = True
        for row in {change.row for change in changes}:
            self._refresh_row(row)
        self._update_toolbar()
        self._schedule_selection()

    def undo(self, _event=None):
        self._commit_editor()
        if not self._undo_stack:
            return "break"
        action = self._undo_stack.pop()
        for change in action:
            self.model.set(change.row, change.column, change.old_value)
            self._refresh_row(change.row)
        self._redo_stack.append(action)
        self._dirty = True
        self._update_toolbar()
        self._schedule_selection()
        return "break"

    def redo(self, _event=None):
        self._commit_editor()
        if not self._redo_stack:
            return "break"
        action = self._redo_stack.pop()
        for change in action:
            self.model.set(change.row, change.column, change.new_value)
            self._refresh_row(change.row)
        self._undo_stack.append(action)
        self._dirty = True
        self._update_toolbar()
        self._schedule_selection()
        return "break"

    def _delete_selection(self, _event=None):
        self._commit_editor()
        mode, index = self._selection_mode
        if mode == "row":
            values = [
                (index, column, "")
                for column in range(3)
                if self.model.get(index, column) != ""
            ]
        elif mode == "column":
            values = [
                (row, index, "")
                for row in self.model.filled_rows()
                if self.model.get(row, index) != ""
            ]
        else:
            row, column = self._active_cell
            values = [(row, column, "")]
        self._record_values(values)
        return "break"

    def clear(self):
        self._commit_editor()
        rows = self.model.filled_rows()
        if not rows:
            messagebox.showinfo("Planilha", "A planilha já está vazia.", parent=self.window)
            return
        if not messagebox.askyesno(
            "Limpar planilha",
            "Deseja realmente limpar toda a planilha?",
            parent=self.window,
        ):
            return
        values = [
            (row, column, "")
            for row in rows
            for column in range(3)
            if self.model.get(row, column) != ""
        ]
        self._record_values(values)

    def copy(self, _event=None):
        self._commit_editor()
        mode, index = self._selection_mode
        if mode == "row":
            text = "\t".join(self.model.row_values(index))
        elif mode == "column":
            last_row = self.model.last_used_row()
            text = "\n".join(self.model.get(row, index) for row in range(last_row + 1))
        else:
            text = self.model.get(*self._active_cell)
        self.window.clipboard_clear()
        self.window.clipboard_append(text)
        return "break"

    def paste(self, _event=None):
        self._commit_editor()
        try:
            text = self.window.clipboard_get()
        except tk.TclError:
            return "break"
        mode, index = self._selection_mode
        if mode == "column":
            start_row, start_column = 0, index
        elif mode == "row":
            start_row, start_column = index, 0
        else:
            start_row, start_column = self._active_cell
        rows = parse_clipboard(text, start_column)
        if not rows:
            return "break"
        values: list[tuple[int, int, str]] = []
        truncated = False
        for row_offset, clipboard_row in enumerate(rows):
            row = start_row + row_offset
            if row >= MAX_ROWS:
                truncated = True
                break
            for column_offset, value in enumerate(clipboard_row):
                column = start_column + column_offset
                if column >= 3:
                    break
                values.append((row, column, value))
        self._record_values(values)
        if values:
            last_row, last_column, _ = values[-1]
            self._select_cell(last_row, last_column)
        if truncated:
            messagebox.showwarning(
                "Limite da planilha",
                "Somente os dados que cabem até a linha 3.000 foram colados.",
                parent=self.window,
            )
        return "break"

    def _go_to_address(self, _event=None):
        match = re.fullmatch(r"\s*([ABCabc])\s*(\d{1,5})\s*", self.address_var.get())
        if not match:
            messagebox.showwarning("Célula inválida", "Use uma referência entre A1 e C3000.", parent=self.window)
            self.address_var.set(f"{COLUMN_LETTERS[self._active_cell[1]]}{self._active_cell[0] + 1}")
            return "break"
        row = int(match.group(2)) - 1
        column = ord(match.group(1).upper()) - ord("A")
        if not (0 <= row < MAX_ROWS):
            messagebox.showwarning("Célula inválida", "Use uma referência entre A1 e C3000.", parent=self.window)
            return "break"
        return self._select_cell(row, column)

    def _update_toolbar(self):
        self.counter_label.configure(text=f"{self.model.filled_row_count()} linhas preenchidas")
        self.undo_button.configure(state="normal" if self._undo_stack else "disabled")
        self.redo_button.configure(state="normal" if self._redo_stack else "disabled")

    def save(self, start_after_save: bool):
        self._commit_editor()
        try:
            self.model.normalized_rows()
        except SpreadsheetValidationError as exc:
            messagebox.showerror("Não foi possível salvar", str(exc), parent=self.window)
            if exc.row is not None and exc.column is not None:
                self._select_cell(exc.row, exc.column)
                self.window.after_idle(self._begin_edit)
            return
        try:
            saved = self.on_save(self.model.to_cell_dict(), start_after_save)
        except Exception as exc:
            messagebox.showerror("Erro ao salvar", f"Não foi possível salvar a planilha:\n\n{exc}", parent=self.window)
            return
        if saved:
            self._dirty = False
            self.close()

    def _request_close(self):
        self._commit_editor()
        if self._dirty:
            answer = messagebox.askyesnocancel(
                "Alterações não salvas",
                "Deseja salvar as alterações antes de sair?",
                parent=self.window,
            )
            if answer is None:
                return
            if answer:
                self.save(False)
                return
        self.close()

    def close(self):
        if self._closing:
            return
        self._closing = True
        self._editor = None
        try:
            self.window.destroy()
        finally:
            self.on_close()

    def _on_scrolled(self, scrollbar, first, last):
        scrollbar.set(first, last)
        self._schedule_selection()

    def _scroll_y(self, *args):
        assert self.tree is not None
        self.tree.yview(*args)
        self._schedule_selection()

    def _scroll_x(self, *args):
        assert self.tree is not None
        self.tree.xview(*args)
        self._schedule_selection()

    def _create_context_menu(self):
        self.context_menu = tk.Menu(self.window, tearoff=False)
        self.context_menu.add_command(label="Editar célula", command=self._begin_edit)
        self.context_menu.add_separator()
        self.context_menu.add_command(label="Copiar", command=self.copy)
        self.context_menu.add_command(label="Colar", command=self.paste)
        self.context_menu.add_command(label="Limpar célula", command=self._delete_selection)

    def _show_context_menu(self, event):
        assert self.tree is not None
        row_name = self.tree.identify_row(event.y)
        column_name = self.tree.identify_column(event.x)
        if row_name and column_name == "#0":
            self._select_row(int(row_name))
        elif row_name:
            self._select_cell(int(row_name), int(column_name[1:]) - 1)
        try:
            self.context_menu.tk_popup(event.x_root, event.y_root)
        finally:
            self.context_menu.grab_release()
