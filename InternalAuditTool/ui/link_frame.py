"""NAS／URL 常用連結看板。"""

import os

import customtkinter as ctk

from services.errors import ValidationError
from ui.widgets import make_scrollable_tree, refresh_tree, section_title, show_error, show_info, ask_yes_no


class LinkFrame(ctk.CTkFrame):
    def __init__(self, app):
        super().__init__(app.main_frame, fg_color="transparent")
        self.app = app
        self.selected_id = None
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        section_title(self, "NAS／URL 連結看板").grid(
            row=0, column=0, padx=24, pady=(20, 8), sticky="w"
        )

        top = ctk.CTkFrame(self, fg_color="transparent")
        top.grid(row=1, column=0, padx=24, pady=6, sticky="ew")
        top.grid_columnconfigure(1, weight=1)
        ctk.CTkEntry(top, placeholder_text="搜尋名稱、說明或路徑").grid(
            row=0, column=0, padx=(0, 8), pady=8, sticky="ew"
        )
        self.search_entry = top.grid_slaves(row=0, column=0)[0]
        self.category_var = ctk.StringVar(value="全部")
        self.category_combo = ctk.CTkComboBox(top, variable=self.category_var, width=160)
        self.category_combo.grid(row=0, column=1, padx=6, pady=8, sticky="w")
        ctk.CTkButton(top, text="重新整理", width=110, command=self.reload).grid(
            row=0, column=2, padx=6, pady=8
        )
        ctk.CTkButton(top, text="新增分類", width=110, command=self.add_category).grid(
            row=0, column=3, padx=6, pady=8
        )
        ctk.CTkButton(top, text="刪除分類", width=110, fg_color="#64748B", command=self.delete_category).grid(
            row=0, column=4, padx=6, pady=8
        )

        self.tree_box, self.tree = make_scrollable_tree(
            self,
            ["id", "name", "type", "address", "category", "note"],
            ["ID", "名稱", "類型", "連結／路徑", "分類", "備註"],
            {"id": 50, "name": 180, "type": 70, "address": 300, "category": 100, "note": 220},
        )
        self.tree_box.grid(row=2, column=0, padx=24, pady=8, sticky="nsew")

        editor = ctk.CTkFrame(self)
        editor.grid(row=3, column=0, padx=24, pady=(6, 16), sticky="ew")
        editor.grid_columnconfigure(0, weight=1)
        editor.grid_columnconfigure(1, weight=2)
        editor.grid_columnconfigure(2, weight=1)
        self.name_var, self.address_var, self.note_var = ctk.StringVar(), ctk.StringVar(), ctk.StringVar()
        self.type_var = ctk.StringVar(value="nas")
        self.edit_category_var = ctk.StringVar()
        fields = (
            ("名稱", self.name_var, 130),
            ("連結／路徑", self.address_var, 220),
            ("備註", self.note_var, 130),
        )
        for col, (label, var, width) in enumerate(fields):
            ctk.CTkLabel(editor, text=label).grid(row=0, column=col, padx=6, pady=(8, 2), sticky="w")
            ctk.CTkEntry(editor, textvariable=var, width=width).grid(
                row=1, column=col, padx=6, pady=(0, 8), sticky="ew"
            )
        ctk.CTkLabel(editor, text="類型").grid(row=0, column=3, padx=6, pady=(8, 2), sticky="w")
        ctk.CTkComboBox(editor, variable=self.type_var, values=["nas", "url"], width=80).grid(
            row=1, column=3, padx=6, pady=(0, 8)
        )
        ctk.CTkLabel(editor, text="分類").grid(row=0, column=4, padx=6, pady=(8, 2), sticky="w")
        self.edit_category_combo = ctk.CTkComboBox(editor, variable=self.edit_category_var, width=100)
        self.edit_category_combo.grid(row=1, column=4, padx=6, pady=(0, 8))
        actions = ctk.CTkFrame(editor, fg_color="transparent")
        actions.grid(row=2, column=0, columnspan=5, padx=6, pady=(0, 8), sticky="e")
        ctk.CTkButton(actions, text="儲存", width=100, command=self.save).grid(
            row=0, column=0, padx=(0, 8)
        )
        ctk.CTkButton(actions, text="開啟", width=100, command=self.open_selected).grid(
            row=0, column=1, padx=8
        )
        ctk.CTkButton(actions, text="刪除", width=100, fg_color="#E04F5F", command=self.delete).grid(
            row=0, column=2, padx=8
        )
        ctk.CTkButton(actions, text="清除", width=100, fg_color="#64748B", command=self.clear).grid(
            row=0, column=3, padx=(8, 0)
        )

        self.category_combo.configure(command=lambda _value: self.reload())
        self.search_entry.bind("<KeyRelease>", lambda _event: self.reload())
        self.tree.bind("<<TreeviewSelect>>", self._select)
        self.reload()

    def reload(self):
        categories = self.app.links.list_categories()
        self.category_combo.configure(values=["全部"] + categories)
        self.edit_category_combo.configure(values=categories)
        if categories and (not self.edit_category_var.get() or self.edit_category_var.get() not in categories):
            self.edit_category_var.set(categories[0])
        keyword = self.search_entry.get().strip()
        category = None if self.category_var.get() == "全部" else self.category_var.get()
        rows = self.app.links.list_links(category or "", keyword)
        refresh_tree(
            self.tree,
            [(r["id"], r["name"], "NAS" if r["link_type"] == "nas" else "URL",
              r["address"], r["category"], r["note"] or "-") for r in rows],
            iids=[r["id"] for r in rows],
        )
        self.rows = rows

    def _select(self, _event):
        if not self.tree.selection():
            return
        link_id = int(self.tree.selection()[0])
        row = next((r for r in self.rows if r["id"] == link_id), None)
        if row:
            self.selected_id = link_id
            self.name_var.set(row["name"])
            self.address_var.set(row["address"])
            self.note_var.set(row["note"] or "")
            self.type_var.set(row["link_type"])
            self.edit_category_var.set(row["category"])

    def clear(self):
        self.selected_id = None
        self.name_var.set("")
        self.address_var.set("")
        self.note_var.set("")
        self.type_var.set("nas")
        if self.app.links.list_categories():
            self.edit_category_var.set(self.app.links.list_categories()[0])

    def save(self):
        try:
            self.app.links.save_link(
                self.selected_id, self.name_var.get(), self.type_var.get(),
                self.address_var.get(), self.edit_category_var.get(), self.note_var.get(),
                self.app.current_operator())
            self.clear()
            self.reload()
        except Exception as exc:
            show_error("儲存失敗", str(exc))

    def delete(self):
        if not self.selected_id:
            show_error("未選取連結", "請先選取一筆連結。")
            return
        if ask_yes_no("確認刪除", "確定刪除這筆連結？"):
            self.app.links.delete_link(self.selected_id)
            self.clear()
            self.reload()

    def open_selected(self):
        if not self.selected_id:
            show_error("未選取連結", "請先選取一筆連結。")
            return
        row = next((r for r in self.rows if r["id"] == self.selected_id), None)
        if not row:
            return
        address = row["address"].strip()
        if row["link_type"] == "nas":
            address = address if address.startswith("\\\\") or address.lower().startswith("file://") else address
        elif not address.lower().startswith(("http://", "https://")):
            address = "https://" + address
        try:
            os.startfile(address)
        except Exception as exc:
            show_error("無法開啟", str(exc))

    def add_category(self):
        dialog = ctk.CTkInputDialog(text="輸入分類名稱", title="新增分類")
        name = dialog.get_input()
        if name:
            try:
                self.app.links.add_category(name)
                self.reload()
            except Exception as exc:
                show_error("新增失敗", str(exc))

    def delete_category(self):
        name = self.category_var.get()
        if name == "全部":
            show_error("無法刪除", "請先選擇一個分類。")
            return
        if ask_yes_no("確認刪除分類", f"確定刪除「{name}」分類？"):
            try:
                self.app.links.delete_category(name)
                self.category_var.set("全部")
                self.reload()
            except Exception as exc:
                show_error("刪除失敗", str(exc))

    def on_show(self):
        self.reload()
