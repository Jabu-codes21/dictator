"""A plain text window for the end-to-end test. It saves its text and every key it receives to files."""
import sys
import tkinter as tk

text_out, keys_out = sys.argv[1], sys.argv[2]
root = tk.Tk()
root.title("Dictator test target")
root.geometry("700x300+200+200")
t = tk.Text(root, font=("Segoe UI", 12))
t.pack(fill="both", expand=True)
keys = open(keys_out, "w", encoding="utf-8", buffering=1)
t.bind("<KeyPress>", lambda e: keys.write(f"{e.keysym}\n"))


def save():
    with open(text_out, "w", encoding="utf-8") as f:
        f.write(t.get("1.0", "end-1c"))
    root.after(150, save)


root.after(300, lambda: (root.lift(), root.focus_force(), t.focus_set()))
save()
root.mainloop()
