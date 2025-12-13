import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import tkinter.scrolledtext as scrolledtext
from data_manager import DataManager
from PIL import Image, ImageTk
import os
import shutil

class ScrollableFrame(ttk.Frame):
    def __init__(self, container, *args, **kwargs):
        super().__init__(container, *args, **kwargs)
        self.canvas = tk.Canvas(self)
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
        
        # Bind mouse wheel
        self.canvas.bind_all("<MouseWheel>", self._on_mousewheel)
        self.canvas.bind_all("<Button-4>", self._on_mousewheel)
        self.canvas.bind_all("<Button-5>", self._on_mousewheel)

    def _on_mousewheel(self, event):
        # Only scroll if the mouse is over the canvas? 
        # For simplicity, let's just scroll. 
        # But bind_all affects everything. We should check if mouse is over this widget.
        # However, standard Tkinter scrolling is a bit tricky.
        # Let's try a simpler approach: bind to the canvas only when entered.
        pass

    def bind_mouse_scroll(self):
        self.canvas.bind("<Enter>", self._bind_to_mousewheel)
        self.canvas.bind("<Leave>", self._unbind_from_mousewheel)

    def _bind_to_mousewheel(self, event):
        self.canvas.bind_all("<MouseWheel>", self._on_mousewheel_action)
        self.canvas.bind_all("<Button-4>", self._on_mousewheel_action)
        self.canvas.bind_all("<Button-5>", self._on_mousewheel_action)

    def _unbind_from_mousewheel(self, event):
        self.canvas.unbind_all("<MouseWheel>")
        self.canvas.unbind_all("<Button-4>")
        self.canvas.unbind_all("<Button-5>")

    def _on_mousewheel_action(self, event):
        if event.num == 5 or event.delta < 0:
            self.canvas.yview_scroll(1, "units")
        elif event.num == 4 or event.delta > 0:
            self.canvas.yview_scroll(-1, "units")

class PromptApp:
    def __init__(self, root):
        self.root = root
        self.root.title("AI 提示词管理器")
        
        self.data_manager = DataManager()
        
        # Load geometry
        geo = self.data_manager.get_window_geometry("main")
        if geo:
            self.root.geometry(geo)
        else:
            self.root.geometry("900x700")
            
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        
        self.prompt_vars = {} # map prompt_id to IntVar
        self.group_vars = {} # map group_name to IntVar (if we use checkboxes for groups)
        self.image_popup = None # For storing the popup window reference
        
        self._setup_ui()
        self._load_data()

    def on_close(self):
        self.data_manager.save_window_geometry("main", self.root.geometry())
        self.root.destroy()

    def _setup_ui(self):
        # --- Top Section: Add Prompt ---
        top_frame = ttk.LabelFrame(self.root, text="添加新提示词", padding=10)
        top_frame.pack(fill="x", padx=10, pady=5)

        ttk.Label(top_frame, text="英文提示词:").grid(row=0, column=0, padx=5, sticky="w")
        self.entry_en = ttk.Entry(top_frame, width=30)
        self.entry_en.grid(row=0, column=1, padx=5, sticky="w")

        ttk.Label(top_frame, text="中文翻译:").grid(row=0, column=2, padx=5, sticky="w")
        self.entry_cn = ttk.Entry(top_frame, width=20)
        self.entry_cn.grid(row=0, column=3, padx=5, sticky="w")

        # Prompt Type Radiobuttons
        self.add_type_var = tk.StringVar(value="positive")
        ttk.Radiobutton(top_frame, text="正面", variable=self.add_type_var, value="positive").grid(row=0, column=4, padx=5)
        ttk.Radiobutton(top_frame, text="负面", variable=self.add_type_var, value="negative").grid(row=0, column=5, padx=5)

        add_btn = ttk.Button(top_frame, text="添加", command=self.add_prompt)
        add_btn.grid(row=0, column=6, padx=5)

        batch_btn = ttk.Button(top_frame, text="批量添加", command=self.open_batch_add_window)
        batch_btn.grid(row=0, column=7, padx=5)

        # --- Middle Section: Prompts and Groups ---
        middle_frame = ttk.Frame(self.root)
        middle_frame.pack(fill="both", expand=True, padx=10, pady=5)

        # Left: Prompts List (Notebook)
        left_frame = ttk.LabelFrame(middle_frame, text="提示词列表 (勾选以使用)", padding=5)
        left_frame.pack(side="left", fill="both", expand=True, padx=(0, 5))
        
        self.notebook = ttk.Notebook(left_frame)
        self.notebook.pack(fill="both", expand=True)
        
        self.pos_tab = ScrollableFrame(self.notebook)
        self.pos_tab.bind_mouse_scroll()
        self.neg_tab = ScrollableFrame(self.notebook)
        self.neg_tab.bind_mouse_scroll()
        
        self.notebook.add(self.pos_tab, text="正面提示词")
        self.notebook.add(self.neg_tab, text="负面提示词")

        # Right: Groups Management
        right_frame = ttk.LabelFrame(middle_frame, text="分组管理", padding=5, width=250)
        right_frame.pack(side="right", fill="both", expand=False, padx=(5, 0))
        right_frame.pack_propagate(False) # Fix width
        
        # Group Actions
        group_actions_frame = ttk.Frame(right_frame)
        group_actions_frame.pack(fill="x", pady=5)
        
        ttk.Button(group_actions_frame, text="将当前勾选保存为新分组", command=self.create_group).pack(fill="x")
        
        ttk.Label(right_frame, text="点击分组以选中对应提示词:").pack(anchor="w", pady=(10, 5))
        
        self.groups_container = ScrollableFrame(right_frame)
        self.groups_container.bind_mouse_scroll()
        self.groups_container.pack(fill="both", expand=True)

        # --- Bottom Section: Result ---
        bottom_frame = ttk.Frame(self.root)
        bottom_frame.pack(fill="x", padx=10, pady=10)
        
        # Positive Result
        pos_res_frame = ttk.LabelFrame(bottom_frame, text="正面提示词 (英文)", padding=5)
        pos_res_frame.pack(fill="x", pady=5)
        self.result_text_pos = scrolledtext.ScrolledText(pos_res_frame, height=3, font=("Arial", 10))
        self.result_text_pos.pack(fill="x", padx=5, pady=5)
        
        pos_btn_frame = ttk.Frame(pos_res_frame)
        pos_btn_frame.pack(fill="x")
        ttk.Button(pos_btn_frame, text="复制正面", command=lambda: self.copy_to_clipboard(self.result_text_pos)).pack(side="right", padx=5)

        # Negative Result
        neg_res_frame = ttk.LabelFrame(bottom_frame, text="负面提示词 (英文)", padding=5)
        neg_res_frame.pack(fill="x", pady=5)
        self.result_text_neg = scrolledtext.ScrolledText(neg_res_frame, height=3, font=("Arial", 10))
        self.result_text_neg.pack(fill="x", padx=5, pady=5)
        
        neg_btn_frame = ttk.Frame(neg_res_frame)
        neg_btn_frame.pack(fill="x")
        ttk.Button(neg_btn_frame, text="复制负面", command=lambda: self.copy_to_clipboard(self.result_text_neg)).pack(side="right", padx=5)
        
        # Global Actions
        global_btn_frame = ttk.Frame(bottom_frame)
        global_btn_frame.pack(fill="x", pady=5)
        ttk.Button(global_btn_frame, text="清空所有选择", command=self.clear_selection).pack(side="right", padx=5)

    def _load_data(self):
        # Clear existing widgets in scrollable frames
        for widget in self.pos_tab.scrollable_frame.winfo_children():
            widget.destroy()
        for widget in self.neg_tab.scrollable_frame.winfo_children():
            widget.destroy()
        for widget in self.groups_container.scrollable_frame.winfo_children():
            widget.destroy()
            
        self.prompt_vars = {}
        
        # Load Prompts
        prompts = self.data_manager.get_prompts()
        for prompt in prompts:
            self._create_prompt_widget(prompt)
            
        # Load Groups
        groups = self.data_manager.get_groups()
        for group in groups:
            self._create_group_widget(group)
            
        self.update_result_text()

    def _create_prompt_widget(self, prompt):
        var = tk.IntVar()
        self.prompt_vars[prompt['id']] = var
        
        # Callback to update text when checked
        var.trace_add('write', lambda *args: self.update_result_text())
        
        parent = self.pos_tab.scrollable_frame if prompt.get('type', 'positive') == 'positive' else self.neg_tab.scrollable_frame
        
        cb = ttk.Checkbutton(
            parent, 
            text=f"{prompt['cn']} ({prompt['en']})", 
            variable=var
        )
        cb.pack(anchor="w", padx=5, pady=2)
        
        # Context menu for deletion and editing
        menu = tk.Menu(self.root, tearoff=0)
        menu.add_command(label="编辑", command=lambda p=prompt: self.edit_prompt(p))
        menu.add_command(label="删除", command=lambda p=prompt: self.delete_prompt(p))
        
        cb.bind("<Button-3>", lambda event: menu.post(event.x_root, event.y_root))

    def _create_group_widget(self, group):
        frame = ttk.Frame(self.groups_container.scrollable_frame)
        frame.pack(fill="x", pady=2)
        
        # Layout: [Name] [Pos] [Neg] [Add] [X]
        
        # Name Button (Select All)
        btn = ttk.Button(
            frame, 
            text=group['name'], 
            command=lambda g=group: self.apply_group(g)
        )
        btn.pack(side="left", fill="x", expand=True)
        
        if group.get('image_path') and os.path.exists(group['image_path']):
            btn.bind("<Enter>", lambda e, path=group['image_path']: self.show_image_preview(e, path))
            btn.bind("<Leave>", self.hide_image_preview)
            
        # Pos Button
        pos_btn = ttk.Button(frame, text="正", width=3, command=lambda g=group: self.apply_group(g, "positive"))
        pos_btn.pack(side="left", padx=1)
        
        # Neg Button
        neg_btn = ttk.Button(frame, text="负", width=3, command=lambda g=group: self.apply_group(g, "negative"))
        neg_btn.pack(side="left", padx=1)
        
        # Add Button
        add_btn = ttk.Button(frame, text="+", width=3)
        add_btn.pack(side="left", padx=1)
        
        # Add Menu
        add_menu = tk.Menu(self.root, tearoff=0)
        add_menu.add_command(label="添加单个提示词", command=lambda g=group: self.open_add_to_group_window(g))
        add_menu.add_command(label="批量添加提示词", command=lambda g=group: self.open_batch_add_window(target_group=g))
        
        add_btn.bind("<Button-1>", lambda event: add_menu.post(event.x_root, event.y_root))

        # Delete Button
        del_btn = ttk.Button(
            frame,
            text="X",
            width=3,
            command=lambda g=group: self.delete_group(g)
        )
        del_btn.pack(side="right", padx=(2,0))

    def open_add_to_group_window(self, group):
        window = tk.Toplevel(self.root)
        window.title(f"添加提示词到分组: {group['name']}")
        window.geometry("400x200")
        
        ttk.Label(window, text="英文提示词:").pack(pady=5)
        en_entry = ttk.Entry(window, width=40)
        en_entry.pack(pady=5)
        en_entry.focus()
        
        ttk.Label(window, text="中文翻译:").pack(pady=5)
        cn_entry = ttk.Entry(window, width=40)
        cn_entry.pack(pady=5)
        
        type_var = tk.StringVar(value="positive")
        type_frame = ttk.Frame(window)
        type_frame.pack(pady=5)
        ttk.Radiobutton(type_frame, text="正面", variable=type_var, value="positive").pack(side="left", padx=5)
        ttk.Radiobutton(type_frame, text="负面", variable=type_var, value="negative").pack(side="left", padx=5)
        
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
            
        ttk.Button(window, text="添加", command=confirm).pack(pady=10)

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
        edit_window = tk.Toplevel(self.root)
        edit_window.title("编辑提示词")
        edit_window.geometry("400x200")
        
        ttk.Label(edit_window, text="英文提示词:").grid(row=0, column=0, padx=5, pady=5, sticky="w")
        en_entry = ttk.Entry(edit_window, width=40)
        en_entry.insert(0, prompt['en'])
        en_entry.grid(row=0, column=1, padx=5, pady=5)
        
        ttk.Label(edit_window, text="中文翻译:").grid(row=1, column=0, padx=5, pady=5, sticky="w")
        cn_entry = ttk.Entry(edit_window, width=40)
        cn_entry.insert(0, prompt['cn'])
        cn_entry.grid(row=1, column=1, padx=5, pady=5)
        
        type_var = tk.StringVar(value=prompt.get('type', 'positive'))
        ttk.Label(edit_window, text="类型:").grid(row=2, column=0, padx=5, pady=5, sticky="w")
        type_frame = ttk.Frame(edit_window)
        type_frame.grid(row=2, column=1, padx=5, pady=5, sticky="w")
        ttk.Radiobutton(type_frame, text="正面", variable=type_var, value="positive").pack(side="left", padx=5)
        ttk.Radiobutton(type_frame, text="负面", variable=type_var, value="negative").pack(side="left", padx=5)
        
        def save():
            new_en = en_entry.get().strip()
            new_cn = cn_entry.get().strip()
            new_type = type_var.get()
            if new_en:
                self.data_manager.update_prompt(prompt['id'], new_en, new_cn, new_type)
                self._load_data()
                edit_window.destroy()
            else:
                messagebox.showwarning("错误", "英文提示词不能为空")
                
        ttk.Button(edit_window, text="保存", command=save).grid(row=3, column=0, columnspan=2, pady=10)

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
        
        if is_new:
            self._create_prompt_widget(prompt)
        else:
            self._load_data()
        
        self.entry_en.delete(0, tk.END)
        self.entry_cn.delete(0, tk.END)

    def delete_prompt(self, prompt):
        if messagebox.askyesno("确认删除", f"确定要删除提示词 '{prompt['cn']}' 吗?"):
            self.data_manager.delete_prompt(prompt['id'])
            # Reload UI is simplest way to refresh everything including groups that might have had this prompt
            self._load_data()

    def create_group(self):
        # Get currently selected prompt IDs
        selected_ids = [pid for pid, var in self.prompt_vars.items() if var.get() == 1]
        
        if not selected_ids:
            messagebox.showinfo("提示", "请先勾选一些提示词来创建分组")
            return
            
        # Ask for group name
        name_window = tk.Toplevel(self.root)
        name_window.title("创建分组")
        name_window.geometry("400x200")
        
        ttk.Label(name_window, text="分组名称:").pack(pady=5)
        name_entry = ttk.Entry(name_window, width=30)
        name_entry.pack(pady=5)
        name_entry.focus()
        
        image_path_var = tk.StringVar()
        
        def select_image():
            path = filedialog.askopenfilename(filetypes=[("Images", "*.png;*.jpg;*.jpeg;*.gif;*.bmp")])
            if path:
                image_path_var.set(path)
                
        ttk.Button(name_window, text="选择封面图片 (可选)", command=select_image).pack(pady=5)
        ttk.Label(name_window, textvariable=image_path_var, wraplength=350).pack(pady=2)
        
        def confirm():
            name = name_entry.get().strip()
            if name:
                final_image_path = None
                if image_path_var.get():
                    # Copy image to local folder
                    try:
                        src = image_path_var.get()
                        ext = os.path.splitext(src)[1]
                        filename = f"group_{name}_{len(self.data_manager.get_groups())}{ext}"
                        # Sanitize filename a bit
                        filename = "".join([c for c in filename if c.isalnum() or c in (' ', '.', '_')]).strip()
                        dest = os.path.join(os.path.dirname(__file__), 'images', filename)
                        shutil.copy2(src, dest)
                        final_image_path = dest
                    except Exception as e:
                        print(f"Error copying image: {e}")
                
                new_group = self.data_manager.add_group(name, selected_ids, final_image_path)
                self._create_group_widget(new_group)
                name_window.destroy()
            else:
                messagebox.showwarning("错误", "分组名称不能为空")
                
        ttk.Button(name_window, text="确定", command=confirm).pack(pady=10)

    def open_batch_add_window(self, target_group=None):
        window = tk.Toplevel(self.root)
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
        
        main_frame = ttk.Frame(window, padding=10)
        main_frame.pack(fill="both", expand=True)
        
        # Text areas
        text_frame = ttk.Frame(main_frame)
        text_frame.pack(fill="both", expand=True)
        
        # English
        en_frame = ttk.LabelFrame(text_frame, text="英文提示词 (逗号分隔)")
        en_frame.pack(side="left", fill="both", expand=True, padx=(0, 5))
        en_text = scrolledtext.ScrolledText(en_frame, width=30, height=10)
        en_text.pack(fill="both", expand=True, padx=5, pady=5)
        
        # Chinese
        cn_frame = ttk.LabelFrame(text_frame, text="中文翻译 (逗号分隔)")
        cn_frame.pack(side="right", fill="both", expand=True, padx=(5, 0))
        cn_text = scrolledtext.ScrolledText(cn_frame, width=30, height=10)
        cn_text.pack(fill="both", expand=True, padx=5, pady=5)
        
        # Preview Section
        preview_frame = ttk.LabelFrame(main_frame, text="预览 (解析结果)", padding=5)
        preview_frame.pack(fill="both", expand=True, pady=5)
        
        columns = ("en", "cn")
        preview_tree = ttk.Treeview(preview_frame, columns=columns, show="headings")
        preview_tree.heading("en", text="英文")
        preview_tree.heading("cn", text="中文")
        preview_tree.column("en", width=300)
        preview_tree.column("cn", width=300)
        
        vsb = ttk.Scrollbar(preview_frame, orient="vertical", command=preview_tree.yview)
        preview_tree.configure(yscrollcommand=vsb.set)
        
        preview_tree.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")

        def parse_input():
            en_raw = en_text.get("1.0", tk.END).strip()
            cn_raw = cn_text.get("1.0", tk.END).strip()
            
            def split_text(text):
                # Replace Chinese comma and dunhao with English comma
                text = text.replace('，', ',').replace('、', ',')
                return [x.strip() for x in text.split(',') if x.strip()]

            en_list = split_text(en_raw)
            cn_list = split_text(cn_raw)
            
            return en_list, cn_list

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
        
        # Options
        options_frame = ttk.LabelFrame(main_frame, text="选项", padding=5)
        options_frame.pack(fill="x", pady=10)
        
        # Type selection for batch
        type_var = tk.StringVar(value="positive")
        ttk.Label(options_frame, text="提示词类型:").pack(side="left", padx=5)
        ttk.Radiobutton(options_frame, text="正面", variable=type_var, value="positive").pack(side="left", padx=5)
        ttk.Radiobutton(options_frame, text="负面", variable=type_var, value="negative").pack(side="left", padx=5)
        
        ttk.Separator(options_frame, orient="vertical").pack(side="left", fill="y", padx=10)
        
        save_group_var = tk.BooleanVar()
        group_name_entry = ttk.Entry(options_frame)
        image_path_var = tk.StringVar()
        
        if not target_group:
            ttk.Checkbutton(options_frame, text="保存为分组", variable=save_group_var).pack(side="left", padx=5)
            
            ttk.Label(options_frame, text="分组名称:").pack(side="left", padx=5)
            group_name_entry.pack(side="left", padx=5)
            
            def select_image():
                path = filedialog.askopenfilename(filetypes=[("Images", "*.png;*.jpg;*.jpeg;*.gif;*.bmp")])
                if path:
                    image_path_var.set(path)
            
            ttk.Button(options_frame, text="选择分组图片", command=select_image).pack(side="left", padx=5)
            ttk.Label(options_frame, textvariable=image_path_var).pack(side="left", padx=5)
        else:
            ttk.Label(options_frame, text=f"将直接添加到分组: {target_group['name']}").pack(side="left", padx=5)

        def process_batch():
            en_list, cn_list = parse_input()
            ptype = type_var.get()
            
            if not en_list:
                messagebox.showwarning("提示", "请输入英文提示词")
                return
            
            if len(en_list) != len(cn_list):
                if not messagebox.askyesno("数量不匹配", f"英文有 {len(en_list)} 个，中文有 {len(cn_list)} 个。\n是否继续？(缺失的翻译将使用英文代替)"):
                    return
            
            added_ids = []
            for i, en in enumerate(en_list):
                cn = cn_list[i] if i < len(cn_list) else en
                prompt, _ = self.data_manager.add_prompt(en, cn, ptype)
                added_ids.append(prompt['id'])
                
            # Add to target group if specified
            if target_group:
                self.data_manager.add_prompts_to_group(target_group['name'], added_ids)
                
            # Reload UI
            self._load_data()
            
            # Create group if requested (only if not adding to existing)
            if not target_group and save_group_var.get():
                group_name = group_name_entry.get().strip()
                if group_name:
                    final_image_path = None
                    if image_path_var.get():
                        try:
                            src = image_path_var.get()
                            ext = os.path.splitext(src)[1]
                            filename = f"group_{group_name}_{len(self.data_manager.get_groups())}{ext}"
                            filename = "".join([c for c in filename if c.isalnum() or c in (' ', '.', '_')]).strip()
                            dest = os.path.join(os.path.dirname(__file__), 'images', filename)
                            shutil.copy2(src, dest)
                            final_image_path = dest
                        except Exception as e:
                            print(f"Error copying image: {e}")
                            
                    self.data_manager.add_group(group_name, added_ids, final_image_path)
                    self._load_data() # Reload again to show group
                else:
                    messagebox.showwarning("提示", "提示词已添加，但分组名称为空，未创建分组。")
            
            messagebox.showinfo("成功", f"成功添加 {len(added_ids)} 个提示词")
            on_batch_close()

        ttk.Button(main_frame, text="确认添加", command=process_batch).pack(pady=5)

    def delete_group(self, group):
        if messagebox.askyesno("确认删除", f"确定要删除分组 '{group['name']}' 吗?"):
            self.data_manager.delete_group(group['name'])
            self._load_data()

    def apply_group(self, group, filter_type=None):
        # Check all prompts that are in the group
        ids_to_check = group['prompt_ids']
        
        all_prompts = {p['id']: p for p in self.data_manager.get_prompts()}
        
        target_pids = []
        for pid in ids_to_check:
            if pid in self.prompt_vars:
                prompt = all_prompts.get(pid)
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
        
        all_prompts = self.data_manager.get_prompts()
        for prompt in all_prompts:
            pid = prompt['id']
            if pid in self.prompt_vars and self.prompt_vars[pid].get() == 1:
                ptype = prompt.get('type', 'positive')
                if ptype == 'positive':
                    pos_prompts.append(prompt['en'])
                else:
                    neg_prompts.append(prompt['en'])
        
        self.result_text_pos.delete(1.0, tk.END)
        self.result_text_pos.insert(tk.END, ", ".join(pos_prompts))
        
        self.result_text_neg.delete(1.0, tk.END)
        self.result_text_neg.insert(tk.END, ", ".join(neg_prompts))

    def copy_to_clipboard(self, text_widget=None):
        if text_widget is None:
            # Fallback or default behavior? Maybe copy positive?
            text = self.result_text_pos.get(1.0, tk.END).strip()
        else:
            text = text_widget.get(1.0, tk.END).strip()
            
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        messagebox.showinfo("成功", "已复制到剪贴板")

if __name__ == "__main__":
    root = tk.Tk()
    # Optional: Try to make it look a bit better on Windows
    try:
        from ctypes import windll
        windll.shcore.SetProcessDpiAwareness(1)
    except:
        pass
        
    app = PromptApp(root)
    root.mainloop()
