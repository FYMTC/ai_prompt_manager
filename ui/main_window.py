import ttkbootstrap as ttk
from ttkbootstrap.constants import *
from ttkbootstrap.toast import ToastNotification
import tkinter as tk
from tkinter import messagebox, filedialog, simpledialog
import tkinter.scrolledtext as scrolledtext
from PIL import Image, ImageTk
import os
import shutil
import datetime
import json
import time
import threading

from core.data_manager import DataManager
from ui.widgets import ScrollableFrame, FlowFrame
from utils.parsers import parse_mixed_input, parse_separate_input, parse_image_prompts

class MainWindow:
    def __init__(self, root):
        self.root = root
        self.root.title("AI 提示词管理器")
        
        self.data_manager = DataManager()
        
        # Load geometry
        geo = self.data_manager.get_window_geometry("main")
        if geo:
            self.root.geometry(geo)
        else:
            self.root.geometry("1000x800")
            
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        
        self.prompt_vars = {} # map prompt_id to IntVar
        self.loaded_prompts_cache = {} # map prompt_id to prompt dict
        self.group_vars = {} # map group_name to IntVar (if we use checkboxes for groups)
        self.group_buttons = {} # map group_name to Button widget
        self.image_popup = None # For storing the popup window reference
        self.editing_group = None # Current group being edited
        self.loading_group_state = False
        
        # Pagination state
        self.pos_offset = 0
        self.neg_offset = 0
        self.limit = 20
        self.pos_loaded_all = False
        self.neg_loaded_all = False
        
        self._setup_ui()
        
        # Force UI update to ensure geometry is calculated before loading data
        # This fixes the issue where FlowFrame doesn't layout items initially because width is 1
        self.root.update_idletasks()
        
        self._load_data()
        self._setup_global_scroll()

    def get_images_dir(self):
        # Go up one level from ui/ to prompt_manager/ then into images/
        base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        images_dir = os.path.join(base_dir, 'images')
        if not os.path.exists(images_dir):
            os.makedirs(images_dir)
        return images_dir

    def on_close(self):
        self.data_manager.save_window_geometry("main", self.root.geometry())
        self.root.destroy()

    def _setup_ui(self):
        # Main container with padding
        main_container = ttk.Frame(self.root, padding=10)
        main_container.pack(fill=BOTH, expand=YES)

        # --- Top Section: Add Prompt ---
        top_frame = ttk.Labelframe(main_container, text="添加新提示词", padding=15, bootstyle="primary")
        top_frame.pack(fill=X, pady=(0, 10))

        input_grid = ttk.Frame(top_frame)
        input_grid.pack(fill=X)

        ttk.Label(input_grid, text="英文提示词:").pack(side=LEFT, padx=(0, 5))
        self.entry_en = ttk.Entry(input_grid, width=30)
        self.entry_en.pack(side=LEFT, padx=(0, 15), fill=X, expand=YES)

        ttk.Label(input_grid, text="中文翻译:").pack(side=LEFT, padx=(0, 5))
        self.entry_cn = ttk.Entry(input_grid, width=20)
        self.entry_cn.pack(side=LEFT, padx=(0, 15), fill=X, expand=YES)

        # Prompt Type Radiobuttons
        self.add_type_var = tk.StringVar(value="positive")
        ttk.Label(input_grid, text="类型:").pack(side=LEFT, padx=(0, 5))
        ttk.Radiobutton(input_grid, text="正面", variable=self.add_type_var, value="positive", bootstyle="success-toolbutton").pack(side=LEFT, padx=2)
        ttk.Radiobutton(input_grid, text="负面", variable=self.add_type_var, value="negative", bootstyle="danger-toolbutton").pack(side=LEFT, padx=(2, 15))

        add_btn = ttk.Button(input_grid, text="添加", command=self.add_prompt, bootstyle="success")
        add_btn.pack(side=LEFT, padx=5)

        batch_btn = ttk.Button(input_grid, text="批量添加", command=self.open_batch_add_window, bootstyle="info-outline")
        batch_btn.pack(side=LEFT, padx=5)

        # --- Middle Section: Prompts and Groups ---
        middle_paned = ttk.Panedwindow(main_container, orient=HORIZONTAL)
        middle_paned.pack(fill=BOTH, expand=YES, pady=10)

        # Left: Prompts List (Notebook)
        self.left_frame = ttk.Labelframe(middle_paned, text="提示词列表", padding=10, bootstyle="info")
        middle_paned.add(self.left_frame, weight=3)
        
        # Search Bar
        search_frame = ttk.Frame(self.left_frame)
        search_frame.pack(fill=X, pady=(0, 5))
        self.search_var = tk.StringVar()
        self.search_var.trace_add("write", self._on_search_changed)
        
        ttk.Label(search_frame, text="🔍", bootstyle="secondary").pack(side=LEFT, padx=(0, 5))
        search_entry = ttk.Entry(search_frame, textvariable=self.search_var, bootstyle="secondary")
        search_entry.pack(side=LEFT, fill=X, expand=YES)
        
        ttk.Button(search_frame, text="×", command=lambda: self.search_var.set(""), bootstyle="secondary-outline", width=2).pack(side=LEFT, padx=(5, 0))
        
        self.notebook = ttk.Notebook(self.left_frame, bootstyle="info")
        self.notebook.pack(fill=BOTH, expand=YES)
        
        # --- Positive Tab Structure ---
        self.pos_container = ttk.Frame(self.notebook)
        self.notebook.add(self.pos_container, text="正面提示词")
        
        # Two FlowFrames: One for ALL, one for SEARCH
        self.pos_tab_all = FlowFrame(self.pos_container)
        self.pos_tab_search = FlowFrame(self.pos_container)
        
        # Initially show ALL
        self.pos_tab_all.pack(fill=BOTH, expand=YES)
        
        # Alias for compatibility with existing code (will point to currently active one if needed, 
        # but mostly we need to know which one to load into)
        # Actually, let's make self.pos_tab a property or just update references.
        # Updating references is safer.
        self.pos_tab = self.pos_tab_all # Default
        
        # --- Negative Tab Structure ---
        self.neg_container = ttk.Frame(self.notebook)
        self.notebook.add(self.neg_container, text="负面提示词")
        
        self.neg_tab_all = FlowFrame(self.neg_container)
        self.neg_tab_search = FlowFrame(self.neg_container)
        
        self.neg_tab_all.pack(fill=BOTH, expand=YES)
        self.neg_tab = self.neg_tab_all # Default
        
        # Bind lazy loading
        self.pos_tab_all.on_bottom_reached = lambda: self._load_more_pos(target=self.pos_tab_all)
        self.pos_tab_search.on_bottom_reached = lambda: self._load_more_pos(target=self.pos_tab_search)
        
        self.neg_tab_all.on_bottom_reached = lambda: self._load_more_neg(target=self.neg_tab_all)
        self.neg_tab_search.on_bottom_reached = lambda: self._load_more_neg(target=self.neg_tab_search)

        # Right: Groups Management
        right_frame = ttk.Labelframe(middle_paned, text="分组管理", padding=10, bootstyle="warning")
        middle_paned.add(right_frame, weight=1)
        
        # Group Actions
        self.group_actions_frame = ttk.Frame(right_frame)
        self.group_actions_frame.pack(fill=X, pady=(0, 10))
        
        self.create_group_btn = ttk.Button(self.group_actions_frame, text="将当前勾选保存为新分组", command=self.create_group, bootstyle="warning-outline")
        self.create_group_btn.pack(fill=X)
        
        self.import_group_btn = ttk.Button(self.group_actions_frame, text="导入图片创建分组", command=self.import_group_from_image, bootstyle="info-outline")
        self.import_group_btn.pack(fill=X, pady=(5, 0))
        
        self.exit_edit_btn = ttk.Button(self.group_actions_frame, text="退出编辑模式", command=self.exit_edit_mode, bootstyle="danger", state="disabled")
        
        # Filter UI
        filter_frame = ttk.Frame(right_frame)
        filter_frame.pack(fill=X, pady=(0, 5))
        
        ttk.Label(filter_frame, text="筛选:", bootstyle="secondary").pack(side=LEFT)
        
        self.group_filter_var = tk.StringVar(value="全部")
        self.group_filter_combo = ttk.Combobox(filter_frame, textvariable=self.group_filter_var, state="readonly", width=10)
        self.group_filter_combo.pack(side=LEFT, padx=5, fill=X, expand=YES)
        self.group_filter_combo.bind("<<ComboboxSelected>>", self._on_group_filter_changed)
        
        # Quick Filter Tags Frame
        self.quick_filter_frame = ttk.Frame(right_frame)
        self.quick_filter_frame.pack(fill=X, pady=(0, 5))
        
        ttk.Label(right_frame, text="点击分组以选中对应提示词:", bootstyle="secondary").pack(anchor="w", pady=(5, 5))
        
        self.groups_container = ScrollableFrame(right_frame)
        self.groups_container.pack(fill=BOTH, expand=YES)

        # --- Bottom Section: Result ---
        bottom_frame = ttk.Frame(main_container)
        bottom_frame.pack(fill=X, pady=(10, 0))
        
        # Positive Result
        pos_res_frame = ttk.Labelframe(bottom_frame, text="正面提示词 (英文)", padding=10, bootstyle="success")
        pos_res_frame.pack(fill=X, pady=(0, 10))
        
        self.result_text_pos = scrolledtext.ScrolledText(pos_res_frame, height=3, font=("Segoe UI", 10))
        self.result_text_pos.pack(fill=X, padx=5, pady=5)
        
        pos_btn_frame = ttk.Frame(pos_res_frame)
        pos_btn_frame.pack(fill=X)
        ttk.Button(pos_btn_frame, text="复制正面", command=lambda: self.copy_to_clipboard(self.result_text_pos), bootstyle="success-outline").pack(side=RIGHT)

        # Negative Result
        neg_res_frame = ttk.Labelframe(bottom_frame, text="负面提示词 (英文)", padding=10, bootstyle="danger")
        neg_res_frame.pack(fill=X)
        
        self.result_text_neg = scrolledtext.ScrolledText(neg_res_frame, height=3, font=("Segoe UI", 10))
        self.result_text_neg.pack(fill=X, padx=5, pady=5)
        
        neg_btn_frame = ttk.Frame(neg_res_frame)
        neg_btn_frame.pack(fill=X)
        ttk.Button(neg_btn_frame, text="复制负面", command=lambda: self.copy_to_clipboard(self.result_text_neg), bootstyle="danger-outline").pack(side=RIGHT)
        
        # Global Actions
        global_btn_frame = ttk.Frame(bottom_frame)
        global_btn_frame.pack(fill=X, pady=10)
        ttk.Button(global_btn_frame, text="清空所有选择", command=self.clear_selection, bootstyle="secondary").pack(side=RIGHT)

    def _load_data(self):
        # Clear existing widgets in scrollable frames
        # Only clear ALL tabs, as this is a full reload
        self.pos_tab_all.clear()
        self.neg_tab_all.clear()
        self.pos_tab_search.clear()
        self.neg_tab_search.clear()
        
        self.prompt_vars = {}
        self.prompt_widgets = {} # Cache widgets for updates
        self.loaded_prompts_cache = {}
        
        # Reset pagination
        self.pos_offset = 0
        self.neg_offset = 0
        self.pos_loaded_all = False
        self.neg_loaded_all = False
        
        # Ensure we are in ALL mode
        self.search_var.set("")
        self.pos_tab_all.pack(fill=BOTH, expand=YES)
        self.neg_tab_all.pack(fill=BOTH, expand=YES)
        self.pos_tab_search.pack_forget()
        self.neg_tab_search.pack_forget()
        self.pos_tab = self.pos_tab_all
        self.neg_tab = self.neg_tab_all

        # Initial load
        self._load_more_pos(target=self.pos_tab_all)
        self._load_more_neg(target=self.neg_tab_all)

        # Start background loading
        self.root.after(100, self._start_background_loading)

        # Load Groups
        self._update_group_filter_options()
        self._render_groups()

        self.update_result_text()

    def _start_background_loading(self):
        if self.pos_loaded_all and self.neg_loaded_all:
            return
            
        # Check if scrolling recently (last 0.5s)
        now = time.time()
        # Check active tabs
        if (hasattr(self.pos_tab, 'last_scroll_time') and now - self.pos_tab.last_scroll_time < 0.5) or \
           (hasattr(self.neg_tab, 'last_scroll_time') and now - self.neg_tab.last_scroll_time < 0.5):
             self.root.after(200, self._start_background_loading)
             return
            
        # Only background load if we are in "All" mode (empty search)
        # If searching, we load everything at once or on demand, but usually we don't want background loading interfering
        if self.search_var.get().strip():
             self.root.after(1000, self._start_background_loading)
             return

        if not self.pos_loaded_all:
            self._load_more_pos(target=self.pos_tab_all)
            
        if not self.neg_loaded_all:
            self._load_more_neg(target=self.neg_tab_all)
            
        self.root.after(200, self._start_background_loading)

    def _load_more_pos(self, target=None):
        if target is None: target = self.pos_tab
        
        # If we are loading into "All" tab but search is active, abort
        # (This prevents background loader from messing up search results)
        search = self.search_var.get().strip()
        if target == self.pos_tab_all and search:
            return

        if self.pos_loaded_all and not search: return
        
        # For search, we don't use the global offset/loaded_all flags the same way
        # Or we do?
        # Let's keep it simple: Global flags are for "All" view.
        # Search view should probably manage its own state or just load all.
        # But to reuse code, let's assume we are loading for the current view.
        
        offset = self.pos_offset
        
        prompts = self.data_manager.get_prompts(
            limit=self.limit, 
            offset=offset, 
            search_query=search, 
            prompt_type="positive"
        )
        
        if not prompts:
            if not search: self.pos_loaded_all = True
            return
            
        target.freeze()
        for p in prompts:
            self._create_prompt_widget(p, target)
        target.unfreeze()
            
        self.pos_offset += len(prompts)
        if len(prompts) < self.limit and not search:
            self.pos_loaded_all = True

    def _load_more_neg(self, target=None):
        if target is None: target = self.neg_tab
        
        search = self.search_var.get().strip()
        if target == self.neg_tab_all and search:
            return

        if self.neg_loaded_all and not search: return
        
        offset = self.neg_offset
        
        prompts = self.data_manager.get_prompts(
            limit=self.limit, 
            offset=offset, 
            search_query=search, 
            prompt_type="negative"
        )
        
        if not prompts:
            if not search: self.neg_loaded_all = True
            return
            
        target.freeze()
        for p in prompts:
            self._create_prompt_widget(p, target)
        target.unfreeze()
            
        self.neg_offset += len(prompts)
        if len(prompts) < self.limit and not search:
            self.neg_loaded_all = True

    def _update_group_filter_options(self):
        tags = self.data_manager.get_all_tags()
        values = ["全部"] + tags
        self.group_filter_combo['values'] = values
        if self.group_filter_var.get() not in values:
            self.group_filter_var.set("全部")
            
        # Update Quick Filter Buttons
        for widget in self.quick_filter_frame.winfo_children():
            widget.destroy()
            
        # Helper to set filter
        def set_filter(t):
            self.group_filter_var.set(t)
            self._on_group_filter_changed(None)

        # Use a wrapping grid
        row = 0
        col = 0
        max_cols = 5 
        
        # "All" button
        current_filter = self.group_filter_var.get()
        style_all = "secondary" if current_filter == "全部" else "secondary-outline"
        btn_all = ttk.Button(self.quick_filter_frame, text="全部", command=lambda: set_filter("全部"), bootstyle=style_all, padding=2)
        btn_all.grid(row=row, column=col, padx=2, pady=2, sticky="ew")
        col += 1
        
        for tag in tags:
            style = "info" if current_filter == tag else "info-outline"
            btn = ttk.Button(self.quick_filter_frame, text=tag, command=lambda t=tag: set_filter(t), bootstyle=style, padding=2)
            btn.grid(row=row, column=col, padx=2, pady=2, sticky="ew")
            col += 1
            if col >= max_cols:
                col = 0
                row += 1
                
        # Configure columns to expand
        for i in range(max_cols):
            self.quick_filter_frame.columnconfigure(i, weight=1)

    def _on_group_filter_changed(self, event):
        self._render_groups()
        # Refresh buttons to update active state
        self._update_group_filter_options()

    def _render_groups(self):
        self.group_buttons = {}
        for widget in self.groups_container.scrollable_frame.winfo_children():
            widget.destroy()
            
        filter_tag = self.group_filter_var.get()
        # Force refresh from DB if it's a new import
        self.groups_cache = self.data_manager.get_groups(tag_filter=filter_tag)
        
        for group in self.groups_cache:
            self._create_group_widget(group)
            
        self._update_group_styles()

    def _update_group_styles(self):
        groups = getattr(self, 'groups_cache', None)
        if groups is None:
             groups = self.data_manager.get_groups()
             
        for group in groups:
            name = group['name']
            if name not in self.group_buttons:
                continue
                
            btn = self.group_buttons[name]
            prompt_ids = group['prompt_ids']
            
            if not prompt_ids:
                btn.configure(bootstyle="link")
                continue
                
            # Check selection status
            selected_count = 0
            valid_pids = 0
            for pid in prompt_ids:
                # Only check loaded prompts
                if pid in self.prompt_vars:
                    valid_pids += 1
                    if self.prompt_vars[pid].get() == 1:
                        selected_count += 1
            
            # Note: This logic is slightly flawed with lazy loading because not all prompts are loaded.
            # But for UI feedback it's acceptable to only show status based on loaded prompts.
            # Or we could query DB for full status, but that might be slow.
            # For now, let's stick to loaded prompts.
            
            if valid_pids > 0 and selected_count == valid_pids:
                btn.configure(bootstyle="primary") # Fully selected
            elif selected_count > 0:
                btn.configure(bootstyle="info") # Partially selected
            else:
                btn.configure(bootstyle="link") # Not selected

    def _clear_prompt_widgets(self):
        # Only clear the active search tabs
        self.pos_tab_search.clear()
        self.neg_tab_search.clear()
        # Do NOT clear prompt_widgets cache completely, as it might contain widgets from the "All" tab
        # But if we are switching views, we might need to be careful.
        # Actually, prompt_widgets maps ID -> Widget.
        # If we destroy widgets in search tab, we should remove them from map.
        # But "All" tab widgets should stay.
        
        # Clean up destroyed widgets from cache
        keys_to_remove = []
        for pid, widget in self.prompt_widgets.items():
            if not widget.winfo_exists():
                keys_to_remove.append(pid)
        for k in keys_to_remove:
            del self.prompt_widgets[k]

    def _on_search_changed(self, *args):
        if hasattr(self, '_search_timer') and self._search_timer:
            self.root.after_cancel(self._search_timer)
            
        self._search_timer = self.root.after(300, self._perform_search)
        
    def _perform_search(self):
        self._search_timer = None
        
        search_query = self.search_var.get().strip()
        
        if not search_query:
            # Switch to ALL view
            self.pos_tab_search.pack_forget()
            self.neg_tab_search.pack_forget()
            
            self.pos_tab_all.pack(fill=BOTH, expand=YES)
            self.neg_tab_all.pack(fill=BOTH, expand=YES)
            
            self.pos_tab = self.pos_tab_all
            self.neg_tab = self.neg_tab_all
            
            # Ensure "All" view is populated if it was empty (e.g. first load)
            # But usually it is populated.
            # If user added prompts while in search mode, "All" view might be stale.
            # For now, let's assume "All" view is static or we append to it.
            # If we want to be perfect, we might need to refresh "All" view if data changed.
            # But the user asked for "Memory Arrangement", implying no reload.
            return

        # Switch to SEARCH view
        self.pos_tab_all.pack_forget()
        self.neg_tab_all.pack_forget()
        
        self.pos_tab_search.pack(fill=BOTH, expand=YES)
        self.neg_tab_search.pack(fill=BOTH, expand=YES)
        
        self.pos_tab = self.pos_tab_search
        self.neg_tab = self.neg_tab_search
        
        # Reset pagination for SEARCH
        self.pos_tab_search.clear()
        self.neg_tab_search.clear()
        
        self.pos_offset = 0
        self.neg_offset = 0
        self.pos_loaded_all = False
        self.neg_loaded_all = False
        
        self._load_more_pos(target=self.pos_tab_search)
        self._load_more_neg(target=self.neg_tab_search)

    def _render_prompts(self):
        # Deprecated, replaced by _load_more_*
        pass

    def _create_prompt_widget(self, prompt, target_tab):
        # Use existing var
        var = self.prompt_vars.get(prompt['id'])
        if not var:
             var = tk.IntVar()
             var.trace_add('write', lambda *args, pid=prompt['id'], v=var: self._on_prompt_toggled(pid, v))
             self.prompt_vars[prompt['id']] = var
        
        self.loaded_prompts_cache[prompt['id']] = prompt
        
        # Define custom styles for Card look
        s = ttk.Style()
        is_pos = prompt.get('type', 'positive') == 'positive'
        color_key = "success" if is_pos else "danger"
        accent_color = s.colors.get(color_key)
        
        # Custom style name
        style_name = f"Card.{color_key}.TCheckbutton"
        
        # Force layout to be like a Button (no checkmark indicator)
        try:
            s.layout(style_name, s.layout("TButton"))
        except:
            pass
            
        # Configure visual appearance
        s.configure(style_name,
            foreground="black",
            background="white",
            bordercolor="#cccccc", # Gray border
            lightcolor="#cccccc",
            darkcolor="#cccccc",
            borderwidth=1,
            relief="solid",
            padding=5,
            anchor="center"
        )
        
        # Map states
        bg_tint = "#e6fffa" if is_pos else "#ffe6e6" # Very light tint
        
        s.map(style_name,
            foreground=[('selected', 'black'), ('active', 'black')],
            background=[('selected', bg_tint), ('active', 'white')], 
            bordercolor=[('selected', accent_color), ('active', accent_color)],
            lightcolor=[('selected', accent_color), ('active', accent_color)],
            darkcolor=[('selected', accent_color), ('active', accent_color)],
            relief=[('pressed', 'solid'), ('!pressed', 'solid')] # Keep solid border
        )
        
        cb = ttk.Checkbutton(
            target_tab.scrollable_frame, 
            text=f"{prompt['cn']}\n{prompt['en']}", 
            variable=var,
            style=style_name,
            padding=5
        )
        
        # Bind right click for context menu
        cb.bind("<Button-3>", lambda e, p=prompt: self._show_context_menu(e, p))
        
        self.prompt_widgets[prompt['id']] = cb
        target_tab.add(cb)
        
        # Context menu for deletion and editing
        def show_context_menu(event):
            menu = tk.Menu(self.root, tearoff=0)
            menu.add_command(label="编辑", command=lambda p=prompt: self.edit_prompt(p))
            menu.add_command(label="删除", command=lambda p=prompt: self.delete_prompt(p))
            
            # Check for selected items
            selected_ids = [pid for pid, var in self.prompt_vars.items() if var.get() == 1]
            if selected_ids:
                menu.add_separator()
                menu.add_command(label=f"删除已选 ({len(selected_ids)})", command=self.delete_selected_prompts)
            
            menu.post(event.x_root, event.y_root)
        
        cb.bind("<Button-3>", show_context_menu)
        
    def _on_prompt_toggled(self, prompt_id, var):
        if self.loading_group_state:
            return

        if self.editing_group:
            if var.get() == 1:
                self.data_manager.add_prompts_to_group(self.editing_group['name'], [prompt_id])
                if prompt_id not in self.editing_group['prompt_ids']:
                    self.editing_group['prompt_ids'].append(prompt_id)
            else:
                self.data_manager.remove_prompt_from_group(self.editing_group['name'], prompt_id)
                if prompt_id in self.editing_group['prompt_ids']:
                    self.editing_group['prompt_ids'].remove(prompt_id)
        else:
            self.update_result_text()

    def _create_group_widget(self, group):
        frame = ttk.Frame(self.groups_container.scrollable_frame)
        frame.pack(fill=X, pady=2)
        
        # Layout: [Name] [Pos] [Neg] [Add] [X]
        
        # Name Button (Select All)
        btn = ttk.Button(
            frame, 
            text=group['name'], 
            command=lambda g=group: self.apply_group(g),
            bootstyle="link"
        )
        btn.pack(side=LEFT, fill=X, expand=YES)
        self.group_buttons[group['name']] = btn
        
        # Right click menu for group
        group_menu = tk.Menu(self.root, tearoff=0)
        group_menu.add_command(label="编辑分组 (勾选增删)", command=lambda g=group: self.enter_edit_mode(g))
        group_menu.add_separator()
        group_menu.add_command(label="重命名", command=lambda g=group: self.rename_group(g))
        group_menu.add_command(label="更改封面图片", command=lambda g=group: self.change_group_image(g))
        group_menu.add_command(label="管理标签", command=lambda g=group: self.manage_group_tags(g))
        group_menu.add_separator()
        group_menu.add_command(label="删除分组", command=lambda g=group: self.delete_group(g))
        btn.bind("<Button-3>", lambda event: group_menu.post(event.x_root, event.y_root))
        
        if group.get('image_path') and os.path.exists(group['image_path']):
            btn.bind("<Enter>", lambda e, path=group['image_path']: self.show_image_preview(e, path))
            btn.bind("<Leave>", self.hide_image_preview)
            btn.bind("<Double-Button-1>", lambda e, path=group['image_path']: os.startfile(path))
            
        # Pos Button
        pos_btn = ttk.Button(frame, text="正", width=3, command=lambda g=group: self.apply_group(g, "positive"), bootstyle="success-outline")
        pos_btn.pack(side=LEFT, padx=1)
        
        # Neg Button
        neg_btn = ttk.Button(frame, text="负", width=3, command=lambda g=group: self.apply_group(g, "negative"), bootstyle="danger-outline")
        neg_btn.pack(side=LEFT, padx=1)
        
        # Add Button
        add_btn = ttk.Button(frame, text="+", width=3, bootstyle="info-outline")
        add_btn.pack(side=LEFT, padx=1)
        
        # Add Menu
        add_menu = tk.Menu(self.root, tearoff=0)
        add_menu.add_command(label="添加单个提示词", command=lambda g=group: self.open_add_to_group_window(g))
        add_menu.add_command(label="批量添加提示词", command=lambda g=group: self.open_batch_add_window(target_group=g))
        
        add_btn.bind("<Button-1>", lambda event: add_menu.post(event.x_root, event.y_root))

        # Delete Button
        del_btn = ttk.Button(
            frame,
            text="×",
            width=3,
            command=lambda g=group: self.delete_group(g),
            bootstyle="secondary-outline"
        )
        del_btn.pack(side=RIGHT, padx=(2,0))

    def open_add_to_group_window(self, group):
        window = ttk.Toplevel(self.root)
        window.title(f"添加提示词到分组: {group['name']}")
        window.geometry("500x300")
        
        container = ttk.Frame(window, padding=20)
        container.pack(fill=BOTH, expand=YES)
        
        ttk.Label(container, text="英文提示词:").pack(anchor=W, pady=(0, 5))
        en_entry = ttk.Entry(container)
        en_entry.pack(fill=X, pady=(0, 15))
        en_entry.focus()
        
        ttk.Label(container, text="中文翻译:").pack(anchor=W, pady=(0, 5))
        cn_entry = ttk.Entry(container)
        cn_entry.pack(fill=X, pady=(0, 15))
        
        type_var = tk.StringVar(value="positive")
        type_frame = ttk.Frame(container)
        type_frame.pack(fill=X, pady=(0, 20))
        ttk.Label(type_frame, text="类型:").pack(side=LEFT, padx=(0, 10))
        ttk.Radiobutton(type_frame, text="正面", variable=type_var, value="positive", bootstyle="success-toolbutton").pack(side=LEFT, padx=5)
        ttk.Radiobutton(type_frame, text="负面", variable=type_var, value="negative", bootstyle="danger-toolbutton").pack(side=LEFT, padx=5)
        
        def confirm():
            en = en_entry.get().strip()
            cn = cn_entry.get().strip()
            ptype = type_var.get()
            
            if not en:
                messagebox.showwarning("错误", "英文提示词不能为空")
                return
                
            if not cn:
                cn = en
                
            prompt, _ = self.data_manager.add_prompt(en, cn, ptype)
            self.data_manager.add_prompts_to_group(group['name'], [prompt['id']])
            
            self._load_data()
            window.destroy()
            messagebox.showinfo("成功", "已添加到分组")
            
        ttk.Button(container, text="添加", command=confirm, bootstyle="primary").pack(fill=X)

    def show_image_preview(self, event, image_path):
        if self.image_popup:
            self.image_popup.destroy()
            
        try:
            img = Image.open(image_path)
            # Resize if too big
            img.thumbnail((300, 300))
            photo = ImageTk.PhotoImage(img)
            
            self.image_popup = tk.Toplevel(self.root)
            self.image_popup.wm_overrideredirect(True)
            self.image_popup.geometry(f"+{event.x_root + 20}+{event.y_root + 20}")
            
            label = tk.Label(self.image_popup, image=photo, bg="white", borderwidth=2, relief="solid")
            label.image = photo # Keep reference
            label.pack()
            
        except Exception as e:
            print(f"Error loading image: {e}")

    def hide_image_preview(self, event):
        if self.image_popup:
            self.image_popup.destroy()
            self.image_popup = None

    def edit_prompt(self, prompt):
        edit_window = ttk.Toplevel(self.root)
        edit_window.title("编辑提示词")
        edit_window.geometry("500x300")
        
        container = ttk.Frame(edit_window, padding=20)
        container.pack(fill=BOTH, expand=YES)
        
        ttk.Label(container, text="英文提示词:").pack(anchor=W, pady=(0, 5))
        en_entry = ttk.Entry(container)
        en_entry.insert(0, prompt['en'])
        en_entry.pack(fill=X, pady=(0, 15))
        
        ttk.Label(container, text="中文翻译:").pack(anchor=W, pady=(0, 5))
        cn_entry = ttk.Entry(container)
        cn_entry.insert(0, prompt['cn'])
        cn_entry.pack(fill=X, pady=(0, 15))
        
        type_var = tk.StringVar(value=prompt.get('type', 'positive'))
        type_frame = ttk.Frame(container)
        type_frame.pack(fill=X, pady=(0, 20))
        ttk.Label(type_frame, text="类型:").pack(side=LEFT, padx=(0, 10))
        ttk.Radiobutton(type_frame, text="正面", variable=type_var, value="positive", bootstyle="success-toolbutton").pack(side=LEFT, padx=5)
        ttk.Radiobutton(type_frame, text="负面", variable=type_var, value="negative", bootstyle="danger-toolbutton").pack(side=LEFT, padx=5)
        
        def save():
            new_en = en_entry.get().strip()
            new_cn = cn_entry.get().strip()
            new_type = type_var.get()
            if new_en:
                self.data_manager.update_prompt(prompt['id'], new_en, new_cn, new_type)
                
                # Update cache
                if prompt['id'] in self.loaded_prompts_cache:
                    self.loaded_prompts_cache[prompt['id']].update({
                        'en': new_en, 'cn': new_cn, 'type': new_type
                    })
                
                # Update widget if visible
                if prompt['id'] in self.prompt_widgets:
                    widget = self.prompt_widgets[prompt['id']]
                    widget.configure(text=f"{new_cn}\n{new_en}")
                    
                    # If type changed, we might need to move it to another tab...
                    # That's complicated. For now, if type changed, we reload.
                    if new_type != prompt.get('type', 'positive'):
                        self._load_data()
                    else:
                        # Just reflow the current tab
                        if new_type == 'positive':
                            self.pos_tab.reflow()
                        else:
                            self.neg_tab.reflow()
                else:
                    # Not visible, maybe just reload or do nothing
                    self._load_data()

                edit_window.destroy()
            else:
                messagebox.showwarning("错误", "英文提示词不能为空")
                
        ttk.Button(container, text="保存", command=save, bootstyle="primary").pack(fill=X)

    def add_prompt(self):
        en = self.entry_en.get().strip()
        cn = self.entry_cn.get().strip()
        ptype = self.add_type_var.get()
        
        if not en:
            messagebox.showwarning("输入错误", "英文提示词不能为空")
            return
            
        if not cn:
            cn = en # Fallback if no CN provided
            
        prompt, is_new = self.data_manager.add_prompt(en, cn, ptype)

        self._load_data()

        self.entry_en.delete(0, tk.END)
        self.entry_cn.delete(0, tk.END)

    def delete_prompt(self, prompt):
        if messagebox.askyesno("确认删除", f"确定要删除提示词 '{prompt['cn']}' 吗?"):
            self.data_manager.delete_prompt(prompt['id'])
            
            # Optimized removal without full reload
            pid = prompt['id']
            
            # Remove from cache
            if pid in self.loaded_prompts_cache:
                del self.loaded_prompts_cache[pid]
                
            if pid in self.prompt_vars:
                del self.prompt_vars[pid]
                
            # Remove widget
            if pid in self.prompt_widgets:
                widget = self.prompt_widgets[pid]
                
                # Find which tab it belongs to
                target_tab = self.pos_tab if prompt.get('type', 'positive') == 'positive' else self.neg_tab
                
                # Remove from FlowFrame widgets list
                # FlowFrame.widgets is list of (widget, padx, pady)
                for i, (w, _, _) in enumerate(target_tab.widgets):
                    if w == widget:
                        # Destroy widget
                        w.destroy()
                        # Remove from list
                        target_tab.widgets.pop(i)
                        
                        # Reflow from this index
                        # We need to reset placed_index to i so it starts placing from there
                        target_tab.placed_index = i
                        # We need to find the cursor position of the previous item
                        # This is hard because FlowFrame doesn't store per-item positions easily accessible for "previous"
                        # But we can just reflow everything. It's still faster than reloading from DB.
                        # Or better: FlowFrame.reflow() does exactly this (resets cursor and iterates all)
                        target_tab.reflow()
                        break
                
                del self.prompt_widgets[pid]
            else:
                # Fallback if widget not found (shouldn't happen if visible)
                self._load_data()

    def delete_selected_prompts(self):
        selected_ids = [pid for pid, var in self.prompt_vars.items() if var.get() == 1]
        if not selected_ids:
            return
            
        if messagebox.askyesno("确认删除", f"确定要删除选中的 {len(selected_ids)} 个提示词吗?"):
            # Save scroll positions
            pos_scroll = self.pos_tab.canvas.yview()[0]
            neg_scroll = self.neg_tab.canvas.yview()[0]
            
            for pid in selected_ids:
                self.data_manager.delete_prompt(pid)
            
            self._load_data()
            
            # Restore scroll positions
            self.root.update_idletasks()
            self.pos_tab.canvas.yview_moveto(pos_scroll)
            self.neg_tab.canvas.yview_moveto(neg_scroll)

    def create_group(self):
        # Get currently selected prompt IDs
        selected_ids = [pid for pid, var in self.prompt_vars.items() if var.get() == 1]
        
        if not selected_ids:
            messagebox.showinfo("提示", "请先勾选一些提示词来创建分组")
            return
            
        # Ask for group name
        name_window = ttk.Toplevel(self.root)
        name_window.title("创建分组")
        
        # Window geometry management
        w, h = 500, 400
        saved_geo = self.data_manager.get_window_geometry("create_group")
        if saved_geo:
            name_window.geometry(saved_geo)
        else:
            # Center relative to parent
            self.root.update_idletasks()
            x = self.root.winfo_x() + (self.root.winfo_width() // 2) - (w // 2)
            y = self.root.winfo_y() + (self.root.winfo_height() // 2) - (h // 2)
            name_window.geometry(f"{w}x{h}+{x}+{y}")
            
        def on_window_close():
            self.data_manager.save_window_geometry("create_group", name_window.geometry())
            name_window.destroy()
            
        name_window.protocol("WM_DELETE_WINDOW", on_window_close)
        
        container = ttk.Frame(name_window, padding=20)
        container.pack(fill=BOTH, expand=YES)
        
        ttk.Label(container, text="分组名称:").pack(anchor=W, pady=(0, 5))
        name_entry = ttk.Entry(container)
        name_entry.pack(fill=X, pady=(0, 15))
        name_entry.focus()
        
        ttk.Label(container, text="标签 (可选，逗号分隔):").pack(anchor=W, pady=(0, 5))
        tags_entry = ttk.Entry(container)
        tags_entry.pack(fill=X, pady=(0, 15))

        image_path_var = tk.StringVar()

        def select_image():
            path = filedialog.askopenfilename(filetypes=[("Images", "*.png;*.jpg;*.jpeg;*.gif;*.bmp")])
            if path:
                image_path_var.set(path)
                name_window.lift()
                name_window.focus_force()
                
        ttk.Button(container, text="选择封面图片 (可选)", command=select_image, bootstyle="secondary-outline").pack(fill=X, pady=(0, 5))
        ttk.Label(container, textvariable=image_path_var, wraplength=350, bootstyle="secondary").pack(pady=(0, 15))
        
        def confirm():
            name = name_entry.get().strip()
            if name:
                # Parse tags
                tags_text = tags_entry.get().strip()
                tags = [t.strip() for t in tags_text.split(',') if t.strip()] if tags_text else []
                
                final_image_path = None
                if image_path_var.get():
                    # Copy image to local folder
                    try:
                        src = image_path_var.get()
                        ext = os.path.splitext(src)[1]
                        filename = f"group_{name}_{len(self.data_manager.get_groups())}{ext}"
                        # Sanitize filename a bit
                        filename = "".join([c for c in filename if c.isalnum() or c in (' ', '.', '_')]).strip()
                        dest = os.path.join(self.get_images_dir(), filename)
                        shutil.copy2(src, dest)
                        final_image_path = dest
                    except Exception as e:
                        print(f"Error copying image: {e}")
                
                new_group = self.data_manager.add_group(name, selected_ids, final_image_path, tags)
                self._update_group_filter_options()
                self._render_groups()
                self.data_manager.save_window_geometry("create_group", name_window.geometry())
                name_window.destroy()
            else:
                messagebox.showwarning("错误", "分组名称不能为空")
                
        ttk.Button(container, text="确定", command=confirm, bootstyle="primary").pack(fill=X)

    def open_batch_add_window(self, target_group=None):
        window = ttk.Toplevel(self.root)
        title = "批量添加提示词"
        if target_group:
            title += f" (添加到分组: {target_group['name']})"
        window.title(title)
        
        # Load geometry
        geo = self.data_manager.get_window_geometry("batch_add")
        if geo:
            window.geometry(geo)
        else:
            window.geometry("900x700")
            
        def on_batch_close():
            self.data_manager.save_window_geometry("batch_add", window.geometry())
            window.destroy()
            
        window.protocol("WM_DELETE_WINDOW", on_batch_close)
        
        main_frame = ttk.Frame(window, padding=20)
        main_frame.pack(fill=BOTH, expand=YES)
        
        main_frame = ttk.Frame(window, padding=20)
        main_frame.pack(fill=BOTH, expand=YES)
        
        # Input Notebook
        input_notebook = ttk.Notebook(main_frame)
        input_notebook.pack(fill=BOTH, expand=YES, pady=(0, 10))
        
        # Tab 1: Separate Input
        tab_separate = ttk.Frame(input_notebook, padding=10)
        input_notebook.add(tab_separate, text="分开输入 (逗号分隔)")
        
        # English
        en_frame = ttk.Labelframe(tab_separate, text="英文提示词", padding=10, bootstyle="primary")
        en_frame.pack(side=LEFT, fill=BOTH, expand=YES, padx=(0, 10))
        en_text = scrolledtext.ScrolledText(en_frame, width=30, height=10, font=("Segoe UI", 10))
        en_text.pack(fill=BOTH, expand=YES)
        
        # Chinese
        cn_frame = ttk.Labelframe(tab_separate, text="中文翻译", padding=10, bootstyle="info")
        cn_frame.pack(side=RIGHT, fill=BOTH, expand=YES, padx=(10, 0))
        cn_text = scrolledtext.ScrolledText(cn_frame, width=30, height=10, font=("Segoe UI", 10))
        cn_text.pack(fill=BOTH, expand=YES)
        
        # Tab 2: Mixed Input
        tab_mixed = ttk.Frame(input_notebook, padding=10)
        input_notebook.add(tab_mixed, text="混合输入 (智能识别)")
        
        ttk.Label(tab_mixed, text="每行一个，格式如：artbook原画 (自动识别中英文边界)", bootstyle="secondary").pack(anchor=W, pady=(0, 5))
        mixed_text = scrolledtext.ScrolledText(tab_mixed, width=60, height=10, font=("Segoe UI", 10))
        mixed_text.pack(fill=BOTH, expand=YES)
        
        # Preview Section
        preview_frame = ttk.Labelframe(main_frame, text="预览 (解析结果)", padding=10, bootstyle="secondary")
        preview_frame.pack(fill=BOTH, expand=YES, pady=20)
        
        columns = ("en", "cn")
        preview_tree = ttk.Treeview(preview_frame, columns=columns, show="headings", bootstyle="info")
        preview_tree.heading("en", text="英文")
        preview_tree.heading("cn", text="中文")
        preview_tree.column("en", width=300)
        preview_tree.column("cn", width=300)
        
        vsb = ttk.Scrollbar(preview_frame, orient="vertical", command=preview_tree.yview)
        preview_tree.configure(yscrollcommand=vsb.set)
        
        preview_tree.pack(side=LEFT, fill=BOTH, expand=YES)
        vsb.pack(side=RIGHT, fill=Y)

        def parse_input():
            current_tab_index = input_notebook.index(input_notebook.select())
            
            if current_tab_index == 0: # Separate
                en_raw = en_text.get("1.0", tk.END).strip()
                cn_raw = cn_text.get("1.0", tk.END).strip()
                en_list = parse_separate_input(en_raw)
                cn_list = parse_separate_input(cn_raw)
                return en_list, cn_list
            else: # Mixed
                mixed_raw = mixed_text.get("1.0", tk.END).strip()
                return parse_mixed_input(mixed_raw)

        def update_preview(event=None):
            # Clear tree
            for item in preview_tree.get_children():
                preview_tree.delete(item)
                
            en_list, cn_list = parse_input()
            
            max_len = max(len(en_list), len(cn_list))
            for i in range(max_len):
                en = en_list[i] if i < len(en_list) else ""
                cn = cn_list[i] if i < len(cn_list) else ""
                preview_tree.insert("", "end", values=(en, cn))

        # Bind events to update preview
        en_text.bind("<KeyRelease>", update_preview)
        cn_text.bind("<KeyRelease>", update_preview)
        mixed_text.bind("<KeyRelease>", update_preview)
        input_notebook.bind("<<NotebookTabChanged>>", update_preview)
        
        # Options
        options_frame = ttk.Labelframe(main_frame, text="选项", padding=10)
        options_frame.pack(fill=X, pady=(0, 20))
        
        # Type selection for batch
        type_var = tk.StringVar(value="positive")
        ttk.Label(options_frame, text="提示词类型:").pack(side=LEFT, padx=(0, 10))
        ttk.Radiobutton(options_frame, text="正面", variable=type_var, value="positive", bootstyle="success-toolbutton").pack(side=LEFT, padx=5)
        ttk.Radiobutton(options_frame, text="负面", variable=type_var, value="negative", bootstyle="danger-toolbutton").pack(side=LEFT, padx=5)
        
        ttk.Separator(options_frame, orient="vertical").pack(side=LEFT, fill=Y, padx=20)
        
        save_group_var = tk.BooleanVar()
        group_name_entry = ttk.Entry(options_frame)
        image_path_var = tk.StringVar()
        
        if not target_group:
            ttk.Checkbutton(options_frame, text="保存为分组", variable=save_group_var, bootstyle="round-toggle").pack(side=LEFT, padx=(0, 10))
            
            ttk.Label(options_frame, text="分组名称:").pack(side=LEFT, padx=(0, 5))
            group_name_entry.pack(side=LEFT, padx=(0, 15))
            
            def select_image():
                path = filedialog.askopenfilename(filetypes=[("Images", "*.png;*.jpg;*.jpeg;*.gif;*.bmp")])
                if path:
                    image_path_var.set(path)
                window.lift()
                window.focus_force()
            
            ttk.Button(options_frame, text="选择分组图片", command=select_image, bootstyle="secondary-outline").pack(side=LEFT, padx=5)
            ttk.Label(options_frame, textvariable=image_path_var, bootstyle="secondary").pack(side=LEFT, padx=5)
        else:
            ttk.Label(options_frame, text=f"将直接添加到分组: {target_group['name']}", bootstyle="info").pack(side=LEFT, padx=5)

        def process_batch():
            en_list, cn_list = parse_input()
            ptype = type_var.get()
            
            if not en_list:
                messagebox.showwarning("提示", "请输入英文提示词")
                return
            
            if len(en_list) != len(cn_list):
                if not messagebox.askyesno("数量不匹配", f"英文有 {len(en_list)} 个，中文有 {len(cn_list)} 个。\n是否继续？(缺失的翻译将使用英文代替)"):
                    return
            
            # Disable button
            confirm_btn.configure(state="disabled", text="正在处理...")
            
            # Prepare data
            prompts_data = []
            for i, en in enumerate(en_list):
                cn = cn_list[i] if i < len(cn_list) else en
                prompts_data.append({'en': en, 'cn': cn, 'type': ptype})
            
            group_info = None
            if not target_group and save_group_var.get():
                group_name = group_name_entry.get().strip()
                if not group_name:
                    group_name = f"新建分组_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}"
                
                img_src = image_path_var.get()
                group_info = {'name': group_name, 'image_src': img_src}

            def run_batch():
                try:
                    # Batch add prompts
                    added_ids = self.data_manager.batch_add_prompts(prompts_data)
                    
                    # Add to target group if specified
                    if target_group:
                        self.data_manager.add_prompts_to_group(target_group['name'], added_ids)
                        
                    # Create new group if requested
                    if group_info:
                        final_image_path = None
                        if group_info['image_src']:
                            try:
                                src = group_info['image_src']
                                ext = os.path.splitext(src)[1]
                                filename = f"group_{group_info['name']}_{int(time.time())}{ext}"
                                filename = "".join([c for c in filename if c.isalnum() or c in (' ', '.', '_')]).strip()
                                dest = os.path.join(self.get_images_dir(), filename)
                                shutil.copy2(src, dest)
                                final_image_path = dest
                            except Exception as e:
                                print(f"Error copying image: {e}")
                                
                        self.data_manager.add_group(group_info['name'], added_ids, final_image_path)
                        
                        # Handle potential duplicate name by checking result (if wrapper modifies to return status)
                        # Or better: We should check existing names first. 
                        # But since we are in a thread, let's just use a unique name generator in wrapper
                        # or catch it here.
                        # Wait, data_manager.add_group returns dict on success, None on failure.
                        # We should check that.
                        
                        # Actually, let's implement the auto-rename login in UI thread or before call?
                        # No, we can do it here. 
                        # But checking DB for existing name requires DB access, which we have.
                        
                        # Let's try to add, if None, append suffix loop.
                        # But self.data_manager.add_group catches the exception and returns None.
                        # So we can just loop.
                        
                        current_name = group_info['name']
                        res = self.data_manager.add_group(current_name, added_ids, final_image_path)
                        attempt = 1
                        while res is None and attempt < 20: # Limit attempts
                             new_name = f"{current_name}_{attempt}"
                             res = self.data_manager.add_group(new_name, added_ids, final_image_path)
                             attempt += 1
                        
                        if res:
                             group_info['name'] = res['name'] # Update with final name used
                    
                    self.root.after(0, lambda: on_batch_complete(len(added_ids)))
                    
                except Exception as e:
                    self.root.after(0, lambda: messagebox.showerror("错误", f"批量添加失败: {str(e)}"))
                    self.root.after(0, lambda: confirm_btn.configure(state="normal", text="确认添加"))

            def on_batch_complete(count):
                on_batch_close()
                messagebox.showinfo("成功", f"成功添加 {count} 个提示词")
                
                if group_info:
                    self.group_filter_var.set("全部")
                    self._render_groups()
                    
                # Reload UI in background/after dialog
                self.root.after(100, self._load_data)

            threading.Thread(target=run_batch, daemon=True).start()

        confirm_btn = ttk.Button(main_frame, text="确认添加", command=process_batch, bootstyle="primary")
        confirm_btn.pack(fill=X, pady=10)

    def import_group_from_image(self):
        path = filedialog.askopenfilename(filetypes=[("Images", "*.png;*.jpg;*.jpeg;*.webp")])
        if not path:
            return
            
        pos_prompt, neg_prompt = parse_image_prompts(path)
        
        if not pos_prompt and not neg_prompt:
            messagebox.showinfo("提示", "未在图片中找到提示词信息")
            return
            
        self._show_import_dialog(path, pos_prompt, neg_prompt)

    def _show_import_dialog(self, image_path, pos_text, neg_text):
        window = ttk.Toplevel(self.root)
        window.title("导入图片创建分组")
        window.geometry("600x700")
        
        container = ttk.Frame(window, padding=20)
        container.pack(fill=BOTH, expand=YES)
        
        # Image Preview
        try:
            img = Image.open(image_path)
            img.thumbnail((150, 150))
            photo = ImageTk.PhotoImage(img)
            lbl = ttk.Label(container, image=photo)
            lbl.image = photo
            lbl.pack(pady=(0, 10))
        except:
            pass
            
        ttk.Label(container, text="分组名称:").pack(anchor=W)
        name_entry = ttk.Entry(container)
        # Default name from filename
        default_name = os.path.splitext(os.path.basename(image_path))[0]
        name_entry.insert(0, default_name)
        name_entry.pack(fill=X, pady=(0, 10))
        
        ttk.Label(container, text="检测到的正面提示词:").pack(anchor=W)
        pos_entry = scrolledtext.ScrolledText(container, height=6)
        pos_entry.insert("1.0", pos_text)
        pos_entry.pack(fill=X, pady=(0, 10))
        
        ttk.Label(container, text="检测到的负面提示词:").pack(anchor=W)
        neg_entry = scrolledtext.ScrolledText(container, height=4)
        neg_entry.insert("1.0", neg_text)
        neg_entry.pack(fill=X, pady=(0, 10))
        
        def confirm():
            group_name = name_entry.get().strip()
            if not group_name:
                messagebox.showwarning("错误", "分组名称不能为空")
                return
                
            final_pos = pos_entry.get("1.0", tk.END).strip()
            final_neg = neg_entry.get("1.0", tk.END).strip()
            
            # Disable button
            confirm_btn.configure(state="disabled", text="正在处理...")
            
            def run_import():
                try:
                    # Process prompts
                    def process_text(text, ptype):
                        # Split by comma or newline
                        # Clean up
                        text = text.replace('\n', ',').replace('，', ',') # Handle Chinese comma
                        tags = [t.strip() for t in text.split(',') if t.strip()]
                        
                        # Prepare batch data
                        batch_data = []
                        for tag in tags:
                            batch_data.append({'en': tag, 'cn': tag, 'type': ptype})
                            
                        return self.data_manager.batch_add_prompts(batch_data)

                    pos_ids = process_text(final_pos, "positive")
                    neg_ids = process_text(final_neg, "negative")
                    all_ids = pos_ids + neg_ids
                    
                    if not all_ids:
                        self.root.after(0, lambda: messagebox.showwarning("提示", "未找到有效提示词"))
                        self.root.after(0, lambda: confirm_btn.configure(state="normal", text="确认创建"))
                        return
                        
                    # Copy image
                    final_image_path = None
                    try:
                        ext = os.path.splitext(image_path)[1]
                        filename = f"group_{group_name}_{int(time.time())}{ext}"
                        filename = "".join([c for c in filename if c.isalnum() or c in (' ', '.', '_')]).strip()
                        dest = os.path.join(self.get_images_dir(), filename)
                        shutil.copy2(image_path, dest)
                        final_image_path = dest
                    except Exception as e:
                        print(f"Error copying image: {e}")
                        
                    self.data_manager.add_group(group_name, all_ids, final_image_path)
                    
                    self.root.after(0, on_import_complete)
                    
                except Exception as e:
                    self.root.after(0, lambda: messagebox.showerror("错误", f"导入失败: {str(e)}"))
                    self.root.after(0, lambda: confirm_btn.configure(state="normal", text="确认创建"))

            def on_import_complete():
                window.destroy()
                messagebox.showinfo("成功", "分组创建成功")
                
                # Reset filter to ensure new group is visible
                self.group_filter_var.set("全部")
                
                # Force reload groups specifically
                self._render_groups()
                # Then load data (prompts) in background
                self.root.after(100, self._load_data)

            threading.Thread(target=run_import, daemon=True).start()

        confirm_btn = ttk.Button(container, text="确认创建", command=confirm, bootstyle="primary")
        confirm_btn.pack(fill=X, pady=20)

    def delete_group(self, group):
        if messagebox.askyesno("确认删除", f"确定要删除分组 '{group['name']}' 吗?"):
            self.data_manager.delete_group(group['name'])
            self._load_data()

    def apply_group(self, group, filter_type=None):
        # Check all prompts that are in the group
        ids_to_check = group['prompt_ids']
        
        target_pids = []
        for pid in ids_to_check:
            # Only operate on loaded prompts
            if pid in self.prompt_vars:
                prompt = self.loaded_prompts_cache.get(pid)
                if prompt:
                    ptype = prompt.get('type', 'positive')
                    if filter_type is None or ptype == filter_type:
                        target_pids.append(pid)
        
        if not target_pids:
            return

        # Check if all are currently selected
        all_selected = all(self.prompt_vars[pid].get() == 1 for pid in target_pids)
        
        new_state = 0 if all_selected else 1
        
        for pid in target_pids:
            self.prompt_vars[pid].set(new_state)
        
        self.update_result_text()

    def clear_selection(self):
        for var in self.prompt_vars.values():
            var.set(0)
        self.update_result_text()

    def update_result_text(self):
        pos_prompts = []
        neg_prompts = []
        
        for pid, var in self.prompt_vars.items():
            if var.get() == 1:
                prompt = self.loaded_prompts_cache.get(pid)
                if prompt:
                    if prompt['type'] == 'positive':
                        pos_prompts.append(prompt['en'])
                    else:
                        neg_prompts.append(prompt['en'])
        
        self.result_text_pos.delete(1.0, tk.END)
        self.result_text_pos.insert(tk.END, ", ".join(pos_prompts))
        
        self.result_text_neg.delete(1.0, tk.END)
        self.result_text_neg.insert(tk.END, ", ".join(neg_prompts))
        
        self._update_group_styles()

    def copy_to_clipboard(self, text_widget=None):
        if text_widget is None:
            # Fallback or default behavior? Maybe copy positive?
            text = self.result_text_pos.get(1.0, tk.END).strip()
        else:
            text = text_widget.get(1.0, tk.END).strip()
            
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        
        toast = ToastNotification(
            title="复制成功",
            message="提示词已复制到剪贴板",
            duration=1500,
            bootstyle="success"
        )
        toast.show_toast()

    def enter_edit_mode(self, group):
        self.loading_group_state = True
        self.editing_group = group

        # Update UI to show edit mode
        self.left_frame.configure(text=f"正在编辑分组: {group['name']} (勾选以添加/移除)", bootstyle="danger")
        self.create_group_btn.pack_forget()
        self.exit_edit_btn.pack(fill=X)
        self.exit_edit_btn.configure(state="normal")

        # Clear current selection
        for var in self.prompt_vars.values():
            var.set(0)

        # Check prompts that are in the group
        for pid in group['prompt_ids']:
            if pid in self.prompt_vars:
                self.prompt_vars[pid].set(1)
        
        self.loading_group_state = False

    def exit_edit_mode(self):
        self.editing_group = None
        
        # Reset UI
        self.left_frame.configure(text="提示词列表", bootstyle="info")
        self.exit_edit_btn.pack_forget()
        self.create_group_btn.pack(fill=X)
        
        # Clear selection
        self.clear_selection()

    def rename_group(self, group):
        new_name = simpledialog.askstring("重命名分组", f"请输入新的分组名称 (原名称: {group['name']}):", parent=self.root)
        if new_name:
            new_name = new_name.strip()
            if new_name == group['name']:
                return
            
            if self.data_manager.update_group_name(group['name'], new_name):
                # Only refresh groups list, no need to reload all prompts
                self._render_groups()
                # Update editing group ref if needed
                if self.editing_group and self.editing_group['name'] == group['name']:
                    self.editing_group['name'] = new_name
            else:
                messagebox.showerror("错误", "重命名失败，可能是名称已存在或为空。")

    def change_group_image(self, group):
        path = filedialog.askopenfilename(filetypes=[("Images", "*.png;*.jpg;*.jpeg;*.gif;*.bmp")])
        if path:
            try:
                ext = os.path.splitext(path)[1]
                # Use new timestamp to avoid cache issues or overwriting if name is same
                filename = f"group_{group['name']}_{datetime.datetime.now().strftime('%Y%m%d%H%M%S')}{ext}"
                filename = "".join([c for c in filename if c.isalnum() or c in (' ', '.', '_')]).strip()
                dest = os.path.join(self.get_images_dir(), filename)
                shutil.copy2(path, dest)
                
                self.data_manager.update_group_image(group['name'], dest)
                self._load_data()
            except Exception as e:
                messagebox.showerror("错误", f"更改图片失败: {e}")

    def manage_group_tags(self, group):
        tag_window = ttk.Toplevel(self.root)
        tag_window.title(f"管理分组标签: {group['name']}")
        
        # Window geometry management
        w, h = 500, 400
        saved_geo = self.data_manager.get_window_geometry("tag_window")
        if saved_geo:
            tag_window.geometry(saved_geo)
        else:
            # Center relative to parent
            self.root.update_idletasks()
            x = self.root.winfo_x() + (self.root.winfo_width() // 2) - (w // 2)
            y = self.root.winfo_y() + (self.root.winfo_height() // 2) - (h // 2)
            tag_window.geometry(f"{w}x{h}+{x}+{y}")
            
        def on_window_close():
            self.data_manager.save_window_geometry("tag_window", tag_window.geometry())
            tag_window.destroy()
            
        tag_window.protocol("WM_DELETE_WINDOW", on_window_close)
        
        container = ttk.Frame(tag_window, padding=20)
        container.pack(fill=BOTH, expand=YES)
        
        # Top area for input
        top_frame = ttk.Frame(container)
        top_frame.pack(side=TOP, fill=X)

        ttk.Label(top_frame, text="标签 (逗号分隔):").pack(anchor=W, pady=(0, 5))
        tags_entry = ttk.Entry(top_frame)
        current_tags = group.get('tags', [])
        tags_entry.insert(0, ', '.join(current_tags))
        tags_entry.pack(fill=X, pady=(0, 15))
        tags_entry.focus()
        
        ttk.Label(top_frame, text="点击已有标签添加:", bootstyle="secondary").pack(anchor=W, pady=(0, 5))
        
        # Define save function
        def save():
            tags_text = tags_entry.get().strip()
            tags = [t.strip() for t in tags_text.split(',') if t.strip()] if tags_text else []
            
            if self.data_manager.update_group_tags(group['name'], tags):
                self._update_group_filter_options()
                self._render_groups()
                self.data_manager.save_window_geometry("tag_window", tag_window.geometry())
                tag_window.destroy()
            else:
                messagebox.showerror("错误", "更新标签失败")

        # Bottom area for button (Packed BEFORE scroll frame to ensure visibility)
        ttk.Button(container, text="保存", command=save, bootstyle="primary").pack(side=BOTTOM, fill=X, pady=(10, 0))

        # Scrollable area for tags (Takes remaining space)
        tags_scroll = ScrollableFrame(container)
        tags_scroll.pack(side=TOP, fill=BOTH, expand=YES)
        
        all_tags = self.data_manager.get_all_tags()
        inner_frame = tags_scroll.scrollable_frame
        
        if all_tags:
            row = 0
            col = 0
            max_cols = 4
            for tag in all_tags:
                def add_tag(t=tag):
                    current_text = tags_entry.get().strip()
                    current_list = [x.strip() for x in current_text.split(',') if x.strip()]
                    if t not in current_list:
                        current_list.append(t)
                        tags_entry.delete(0, tk.END)
                        tags_entry.insert(0, ', '.join(current_list))
                
                # Highlight tags already in the group
                style = "success" if tag in current_tags else "secondary-outline"
                
                btn = ttk.Button(inner_frame, text=tag, command=add_tag, bootstyle=style)
                btn.grid(row=row, column=col, padx=2, pady=2, sticky="ew")
                
                col += 1
                if col >= max_cols:
                    col = 0
                    row += 1
        else:
            ttk.Label(inner_frame, text="暂无已有标签", bootstyle="secondary").pack(anchor=W)

    def _setup_global_scroll(self):
        self.root.bind_all("<MouseWheel>", self._on_global_mousewheel)
        self.root.bind_all("<Button-4>", self._on_global_mousewheel)
        self.root.bind_all("<Button-5>", self._on_global_mousewheel)

    def _on_global_mousewheel(self, event):
        # Find widget under mouse
        x, y = self.root.winfo_pointerxy()
        try:
            widget = self.root.winfo_containing(x, y)
        except KeyError:
            widget = None
        
        if widget:
            # Check if widget is part of a ScrollableFrame or FlowFrame
            current = widget
            while current:
                if isinstance(current, (ScrollableFrame, FlowFrame)):
                    current.on_mousewheel(event)
                    return
                
                # If we hit a ScrolledText or Text, let it handle its own scrolling
                # But we need to be careful not to block ScrollableFrame if the Text is just a label inside it.
                # In this app, ScrolledText is only used for results and batch input, which are NOT inside ScrollableFrame.
                # So if we are in a ScrollableFrame, we should scroll it.
                
                # However, winfo_parent returns a string name, not the object.
                parent_name = current.winfo_parent()
                if not parent_name:
                    break
                try:
                    current = self.root.nametowidget(parent_name)
                except KeyError:
                    break
