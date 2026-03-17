# AI 提示词管理器（Prompt Manager）

基于 Python + Tkinter(`ttkbootstrap`) 的桌面提示词管理工具，支持中英对照、正负面提示词、分组/标签筛选、图片元数据导入等。

## 运行

1. 创建并激活虚拟环境（可选但推荐）
2. 安装依赖

```bash
pip install -r prompt_manager/requirements.txt
```

3. 启动

```bash
python prompt_manager/main.py
```

## 数据文件

- **SQLite 数据库**: `prompt_manager/data.db`
- **历史 JSON（如存在）**: `prompt_manager/data.json` 会在首次迁移后重命名为 `data.json.bak`
- **分组封面图片**: `prompt_manager/images/`

## 开发（可选）

### 运行测试

```bash
pytest
```

### 代码检查（需要先安装 ruff/pytest）

```bash
pip install ruff pytest
ruff check .
```

## 打包（建议）

可使用 `pyinstaller` 打包为单目录应用（示例）：

```bash
pip install pyinstaller
pyinstaller -D -n "PromptManager" prompt_manager/main.py
```

如需把 `images/` 作为资源目录一起分发，建议打包后将 `prompt_manager/images/` 复制到发布目录旁，并保持相对路径不变。

