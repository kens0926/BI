"""ui/widgets.py — 各功能畫面共用的小工具（表格、訊息盒、欄位標籤）。"""

import tkinter as tk
from tkinter import messagebox, ttk

import customtkinter as ctk


def _attach_grid_lines(tree: ttk.Treeview, columns: list[str], grid_color: str) -> None:
    """為 Treeview 加上淺淡的垂直欄線與資料列水平格線（補償 ttk.Treeview 無原生儲存格格線）。"""
    v_lines = [tk.Frame(tree, bg=grid_color, bd=0, highlightthickness=0) for _ in columns]
    h_lines: list[tk.Frame] = []
    pending_id = [None]

    def sync_now() -> None:
        pending_id[0] = None
        if not tree.winfo_exists():
            return
        w = tree.winfo_width()
        h = tree.winfo_height()
        if w <= 2 or h <= 2:
            for line in v_lines:
                line.place_forget()
            for line in h_lines:
                line.place_forget()
            return

        last_head = None
        for y in range(2, min(h, 52)):
            if tree.identify_region(6, y) == "heading":
                last_head = y
        header_h = (last_head + 1) if last_head is not None else 28

        children = tree.get_children()
        first_vis = None
        vis_bottoms: list[int] = []
        if children:
            start_idx = max(0, int(tree.yview()[0] * len(children)) - 1)
            for iid in children[start_idx:]:
                bbox = tree.bbox(iid)
                if not bbox:
                    if vis_bottoms:
                        break
                    continue
                if first_vis is None:
                    first_vis = iid
                bottom_y = bbox[1] + bbox[3] - 1
                if header_h <= bottom_y < h - 1:
                    vis_bottoms.append(bottom_y)

        # 垂直欄線（有資料列時依 bbox 精準對齊，空表時依欄寬計算）
        if first_vis is not None and h > header_h + 1:
            for idx, col in enumerate(columns):
                cb = tree.bbox(first_vis, col)
                x = (cb[0] + cb[2] - 1) if cb else -1
                if 1 <= x < w - 1:
                    v_lines[idx].place(x=x, y=header_h, width=1, height=h - header_h - 1)
                else:
                    v_lines[idx].place_forget()
        else:
            widths = [int(tree.column(col, "width")) for col in columns]
            total_w = sum(widths)
            offset_x = (tree.xview()[0] * total_w) if total_w > 0 else 0.0
            acc_x = 1
            for idx, col_w in enumerate(widths):
                acc_x += col_w
                x = round(acc_x - offset_x)
                if 1 <= x < w - 1 and h > header_h + 1:
                    v_lines[idx].place(x=x, y=header_h, width=1, height=h - header_h - 1)
                else:
                    v_lines[idx].place_forget()

        # 資料列水平格線
        while len(h_lines) < len(vis_bottoms):
            h_lines.append(tk.Frame(tree, bg=grid_color, bd=0, highlightthickness=0))
        for idx, bottom_y in enumerate(vis_bottoms):
            h_lines[idx].place(x=1, y=bottom_y, width=max(0, w - 2), height=1)
        for idx in range(len(vis_bottoms), len(h_lines)):
            h_lines[idx].place_forget()

    def schedule_sync(_event=None) -> None:
        if pending_id[0] is None and tree.winfo_exists():
            pending_id[0] = tree.after_idle(sync_now)

    tree._schedule_grid_sync = schedule_sync
    tree.bind("<Configure>", schedule_sync, add="+")
    tree.bind("<B1-Motion>", schedule_sync, add="+")
    tree.bind("<ButtonRelease-1>", schedule_sync, add="+")


def make_tree(parent, columns: list[str], headings: list[str], widths: dict | None = None) -> ttk.Treeview:
    """建立一個可用 customtkinter 外觀的表格（ttk.Treeview）。"""
    style = ttk.Style()
    # Windows 預設的 vista/xpnative 主題會忽略 Treeview.Heading 的 background 卻套用 foreground，
    # 容易造成白底白字；切換為 clam 主題才能正確套用深／淺色底色與表頭樣式。
    if style.theme_use() != "clam":
        style.theme_use("clam")

    dark = ctk.get_appearance_mode() == "Dark"
    bg = "#2b2f36" if dark else "#f4f6fa"
    fg = "#e8e8e8" if dark else "#1c2430"
    grid_color = "#424957" if dark else "#d0d7e2"
    head_border = "#567aa6"

    style.configure(
        "Audit.Treeview",
        background=bg,
        fieldbackground=bg,
        foreground=fg,
        bordercolor=grid_color,
        lightcolor=grid_color,
        darkcolor=grid_color,
        borderwidth=1,
        relief="solid",
        font=("Segoe UI", 10),
        rowheight=26,
    )
    style.map(
        "Audit.Treeview",
        background=[("selected", "#2b5b84")],
        foreground=[("selected", "white")],
    )
    style.configure(
        "Audit.Treeview.Heading",
        background="#3a5f8a",
        foreground="white",
        bordercolor=head_border,
        lightcolor=head_border,
        darkcolor=head_border,
        relief="solid",
        borderwidth=1,
        padding=(6, 5),
        font=("Segoe UI", 10, "bold"),
    )
    style.map(
        "Audit.Treeview.Heading",
        background=[("active", "#2e4d70")],
        foreground=[("active", "white")],
    )

    tree = ttk.Treeview(parent, columns=columns, show="headings", style="Audit.Treeview")
    for col, title in zip(columns, headings):
        tree.heading(col, text=title)
        tree.column(col, width=(widths or {}).get(col, 120), anchor="w")
    _attach_grid_lines(tree, columns, grid_color)
    return tree


def make_scrollable_tree(
    parent, columns: list[str], headings: list[str], widths: dict | None = None
) -> tuple[ctk.CTkFrame, ttk.Treeview]:
    """建立含垂直與水平捲軸的表格容器，回傳 (外框容器, Treeview)。"""
    container = ctk.CTkFrame(parent, fg_color="transparent")
    container.grid_columnconfigure(0, weight=1)
    container.grid_rowconfigure(0, weight=1)

    tree = make_tree(container, columns, headings, widths)
    y_scroll = ctk.CTkScrollbar(container, orientation="vertical", command=tree.yview)
    x_scroll = ctk.CTkScrollbar(container, orientation="horizontal", command=tree.xview)

    def on_yscroll(first, last):
        y_scroll.set(first, last)
        if hasattr(tree, "_schedule_grid_sync"):
            tree._schedule_grid_sync()

    def on_xscroll(first, last):
        x_scroll.set(first, last)
        if hasattr(tree, "_schedule_grid_sync"):
            tree._schedule_grid_sync()

    tree.configure(yscrollcommand=on_yscroll, xscrollcommand=on_xscroll)

    tree.grid(row=0, column=0, sticky="nsew")
    y_scroll.grid(row=0, column=1, sticky="ns")
    x_scroll.grid(row=1, column=0, sticky="ew")
    return container, tree


def show_text_dialog(parent, title: str, content: str) -> None:
    """顯示支援捲動的多行文字視窗（避免大量紀錄使訊息盒超出螢幕）。"""
    win = ctk.CTkToplevel(parent)
    win.title(title)
    win.geometry("680x440")
    win.minsize(480, 320)
    win.transient(parent)
    win.grab_set()
    win.grid_columnconfigure(0, weight=1)
    win.grid_rowconfigure(0, weight=1)

    box = ctk.CTkTextbox(win, wrap="word", font=ctk.CTkFont(size=13))
    box.grid(row=0, column=0, padx=16, pady=(16, 10), sticky="nsew")
    box.insert("1.0", content)
    box.configure(state="disabled")

    ctk.CTkButton(win, text="關閉", width=110, height=34, command=win.destroy).grid(
        row=1, column=0, padx=16, pady=(0, 14), sticky="e"
    )


def refresh_tree(tree: ttk.Treeview, rows: list, iids: list | None = None) -> None:
    children = tree.get_children()
    if children:
        tree.delete(*children)
    if iids is not None:
        for iid, row in zip(iids, rows):
            tree.insert("", "end", iid=str(iid), values=row)
    else:
        for row in rows:
            tree.insert("", "end", values=row)
    if hasattr(tree, "_schedule_grid_sync"):
        tree._schedule_grid_sync()


def section_title(parent, text: str, size: int = 18):
    label = ctk.CTkLabel(parent, text=text, font=ctk.CTkFont(size=size, weight="bold"))
    return label


def show_info(title: str, message: str) -> None:
    messagebox.showinfo(title, message)


def show_error(title: str, message: str) -> None:
    messagebox.showerror(title, message)


def ask_yes_no(title: str, message: str) -> bool:
    return messagebox.askyesno(title, message)
