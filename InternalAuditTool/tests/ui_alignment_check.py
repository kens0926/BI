"""
tests/ui_alignment_check.py — 檢查表單中「標籤」與「輸入元件」的左緣是否對齊。

執行（會短暫開啟視窗）：
    python tests/ui_alignment_check.py
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from main import AuditApp


def check(frame, name):
    print(f"\n=== {name} ===")
    for child in frame.winfo_children():
        if child.winfo_class() != "Frame":
            continue
        cells = {}
        for widget in child.winfo_children():
            info = widget.grid_info()
            col = int(info["column"])
            cells.setdefault(col, []).append((widget.winfo_class(), widget.winfo_x()))
        for col, items in sorted(cells.items()):
            xs = {x for _, x in items}
            kinds = "/".join(c for c, _ in items)
            if len(xs) == 1:
                print(f"  欄 {col}: {kinds} → ✔ 左緣對齊 (x={xs.pop()})")
            else:
                print(f"  欄 {col}: {kinds} → ⚠ 未對齊 x={sorted(xs)}")


def main():
    app = AuditApp()
    for key, frame in app.frames.items():
        app.show_frame(key)
        app.update_idletasks()
        app.update()
        check(frame, key)
    app.destroy()


if __name__ == "__main__":
    main()
