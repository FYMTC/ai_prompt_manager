import ttkbootstrap as ttk
from ui.main_window import MainWindow

if __name__ == "__main__":
    # Use ttkbootstrap Window
    app_window = ttk.Window(themename="cosmo")
    
    # Optional: Try to make it look a bit better on Windows
    try:
        from ctypes import windll
        windll.shcore.SetProcessDpiAwareness(1)
    except:
        pass
        
    app = MainWindow(app_window)
    app_window.mainloop()

