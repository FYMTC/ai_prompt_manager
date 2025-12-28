import ttkbootstrap as ttk
from ttkbootstrap.constants import *
import tkinter as tk

class ScrollableFrame(ttk.Frame):
    def __init__(self, container, *args, **kwargs):
        super().__init__(container, *args, **kwargs)
        self.canvas = tk.Canvas(self, highlightthickness=0)
        scrollbar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.scrollable_frame = ttk.Frame(self.canvas)

        self.scrollable_frame.bind(
            "<Configure>",
            lambda e: self.canvas.configure(
                scrollregion=self.canvas.bbox("all")
            )
        )

        self.canvas.create_window((0, 0), window=self.scrollable_frame, anchor="nw")

        self.canvas.configure(yscrollcommand=scrollbar.set)

        self.canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        
        # Inertia scrolling variables
        self.velocity = 0.0
        self.friction = 0.9
        self.accumulator = 0.0
        self.after_id = None
        
        # Bind mouse wheel - REMOVED local binding to use global handler
        # self.bind_mouse_scroll()

    def on_mousewheel(self, event):
        delta = 0
        if event.num == 5:
            delta = 1
        elif event.num == 4:
            delta = -1
        elif event.delta:
            delta = -event.delta / 120
            
        self.velocity += delta * 2.0
        
        if self.after_id is None:
            self._inertia_loop()

    def _inertia_loop(self):
        if not self.winfo_exists():
            return

        self.accumulator += self.velocity
        scroll_amount = int(self.accumulator)
        
        if scroll_amount != 0:
            self.canvas.yview_scroll(scroll_amount, "units")
            self.accumulator -= scroll_amount
            
        self.velocity *= self.friction
        
        if abs(self.velocity) < 0.1:
            self.velocity = 0
            self.accumulator = 0
            self.after_id = None
        else:
            self.after_id = self.after(10, self._inertia_loop)

class FlowFrame(ttk.Frame):
    def __init__(self, container, *args, **kwargs):
        super().__init__(container, *args, **kwargs)
        self.canvas = tk.Canvas(self, highlightthickness=0)
        self.scrollbar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.scrollable_frame = ttk.Frame(self.canvas)
        
        self.canvas_window = self.canvas.create_window((0, 0), window=self.scrollable_frame, anchor="nw")
        
        # Enable pixel scrolling for smoothness
        self.canvas.configure(yscrollcommand=self.scrollbar.set, yscrollincrement=1)
        
        self.canvas.pack(side="left", fill="both", expand=True)
        self.scrollbar.pack(side="right", fill="y")
        
        self.widgets = []
        
        self.canvas.bind("<Configure>", self._on_canvas_configure)
        
        # Inertia scrolling variables
        self.velocity = 0.0
        self.friction = 0.9
        self.accumulator = 0.0
        self.after_id = None

    def _on_canvas_configure(self, event):
        # Resize the inner frame to match canvas width
        self.canvas.itemconfig(self.canvas_window, width=event.width)
        self.reflow()

    def add(self, widget, padx=5, pady=5):
        self.widgets.append((widget, padx, pady))
        self.reflow()

    def clear(self):
        for w, _, _ in self.widgets:
            w.destroy()
        self.widgets = []
        self.reflow()

    def reflow(self):
        width = self.canvas.winfo_width()
        if width < 10: return
        
        cur_x = 5
        cur_y = 5
        max_h = 0
        
        for widget, padx, pady in self.widgets:
            w = widget.winfo_reqwidth()
            h = widget.winfo_reqheight()
            
            if cur_x + w + padx > width and cur_x > 5:
                cur_x = 5
                cur_y += max_h + pady
                max_h = 0
            
            widget.place(x=cur_x, y=cur_y, width=w, height=h)
            cur_x += w + padx
            max_h = max(max_h, h)
            
        total_height = cur_y + max_h + 10
        self.scrollable_frame.configure(height=total_height)
        self.canvas.configure(scrollregion=(0, 0, width, total_height))

    def on_mousewheel(self, event):
        delta = 0
        if event.num == 5:
            delta = 1
        elif event.num == 4:
            delta = -1
        elif event.delta:
            delta = -event.delta / 120
            
        self.velocity += delta * 50.0 # Higher velocity for pixel scrolling
        
        if self.after_id is None:
            self._inertia_loop()

    def _inertia_loop(self):
        if not self.winfo_exists():
            return

        self.accumulator += self.velocity
        scroll_amount = int(self.accumulator)
        
        if scroll_amount != 0:
            self.canvas.yview_scroll(scroll_amount, "units")
            self.accumulator -= scroll_amount
            
        self.velocity *= self.friction
        
        if abs(self.velocity) < 1:
            self.velocity = 0
            self.accumulator = 0
            self.after_id = None
        else:
            self.after_id = self.after(10, self._inertia_loop)
