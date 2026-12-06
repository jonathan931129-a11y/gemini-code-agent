import sys
import traceback
from gemini_code.cli import main

if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SystemExit:
        raise
    except Exception:
        try:
            import tkinter as tk
            from tkinter import messagebox
            root = [invalid URL]()
            root.withdraw()
            messagebox.showerror("Error inesperado - gemini-code", traceback.format_exc())
        except Exception:
            traceback.print_exc()
        sys.exit(1)
