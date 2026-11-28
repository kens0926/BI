"""
tests/ui_layout_audit.py — 畫面几何檢查：確認各画面的元件不会被父框架裁切。

執行（會短暫開啟視窗）：
    python tests/ui_layout_audit.py
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from main import AuditApp


def walk(widget):
    yield widget
    for child in widget.winfo_children():
        yield from walk(child)


def describe(widget):
    text = getattr(widget, "text", "") or ""
    return f"{widget.winfo_class()}「{str(text)[:26]}」"


def main():
    app = AuditApp()

    for key, frame in app.frames.items():
        app.show_frame(key)
        app.update_idletasks()
        app.update()

        available = app.main_frame.winfo_width() - 48      # 減掉左右 padx=24
        print(f"\n=== {key} (可用寬度 {available} px) ===")

        flagged = []
        for widget in walk(frame):
            if widget.winfo_class() not in ("Frame", "Treeview"):
                continue
            parent = widget.master
            if parent is None:
                continue
            limit = parent.winfo_width() - 24
            req = widget.winfo_reqwidth()
            if req > limit and req > 300:
                flagged.append((describe(widget), req, limit))

        if not flagged:
            print("  ✔ 宽度皆在可用範圍內")
        for label, req, limit in flagged:
            print(f"  ⚠ {label}: 需要 {req} px，可用僅 {limit} px")

    app.destroy()


if __name__ == "__main__":
    main()
