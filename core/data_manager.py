import sqlite3
import json
import os
import shutil

DB_FILE = 'data.db'
JSON_DATA_FILE = 'data.json'

class DataManager:
    def __init__(self, base_dir=None):
        if base_dir is None:
            base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        self.db_path = os.path.join(base_dir, DB_FILE)
        self.json_path = os.path.join(base_dir, JSON_DATA_FILE)
        
        self._init_db()
        self._migrate_from_json_if_needed()

    def _get_conn(self):
        conn = sqlite3.connect(self.db_path, timeout=10)
        # Ensure ON DELETE CASCADE and other FK constraints actually apply.
        conn.execute("PRAGMA foreign_keys = ON;")
        # Improve concurrency for read-heavy GUI usage.
        conn.execute("PRAGMA journal_mode = WAL;")
        return conn

    def _init_db(self):
        conn = self._get_conn()
        cursor = conn.cursor()
        
        # Prompts table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS prompts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                en TEXT NOT NULL,
                cn TEXT,
                type TEXT DEFAULT 'positive',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        
        # Groups table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS groups (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT UNIQUE NOT NULL,
                image_path TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        
        # Group-Prompt relation (Many-to-Many)
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS group_prompts (
                group_id INTEGER,
                prompt_id INTEGER,
                PRIMARY KEY (group_id, prompt_id),
                FOREIGN KEY (group_id) REFERENCES groups (id) ON DELETE CASCADE,
                FOREIGN KEY (prompt_id) REFERENCES prompts (id) ON DELETE CASCADE
            )
        ''')
        
        # Group Tags (One-to-Many)
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS group_tags (
                group_id INTEGER,
                tag TEXT,
                FOREIGN KEY (group_id) REFERENCES groups (id) ON DELETE CASCADE
            )
        ''')
        
        # Settings (Key-Value)
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT
            )
        ''')

        # Indexes for faster filtering/search.
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_prompts_type_id ON prompts(type, id)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_prompts_en ON prompts(en)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_prompts_cn ON prompts(cn)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_group_tags_tag ON group_tags(tag)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_group_prompts_group_id ON group_prompts(group_id)")
        
        conn.commit()
        conn.close()

    def _migrate_from_json_if_needed(self):
        # Check if DB is empty and JSON exists
        conn = self._get_conn()
        cursor = conn.cursor()
        cursor.execute('SELECT count(*) FROM prompts')
        count = cursor.fetchone()[0]
        
        if count == 0 and os.path.exists(self.json_path):
            print("Migrating data from JSON to SQLite...")
            try:
                with open(self.json_path, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                
                # Migrate Prompts
                # Keep original IDs if possible, but SQLite handles autoincrement.
                # To preserve relationships, we might need to map old IDs to new IDs if we don't force insert ID.
                # Since we are starting fresh, we can force insert ID.
                
                for p in data.get('prompts', []):
                    cursor.execute(
                        'INSERT OR IGNORE INTO prompts (id, en, cn, type) VALUES (?, ?, ?, ?)',
                        (p['id'], p['en'], p.get('cn', ''), p.get('type', 'positive'))
                    )
                
                # Migrate Groups
                for g in data.get('groups', []):
                    cursor.execute(
                        'INSERT OR IGNORE INTO groups (name, image_path) VALUES (?, ?)',
                        (g['name'], g.get('image_path'))
                    )
                    group_id = cursor.lastrowid
                    if not group_id:
                        # Group might already exist (though unlikely in empty DB), fetch it
                        cursor.execute('SELECT id FROM groups WHERE name = ?', (g['name'],))
                        res = cursor.fetchone()
                        if res:
                            group_id = res[0]
                    
                    if group_id:
                        # Group Prompts
                        for pid in g.get('prompt_ids', []):
                            cursor.execute(
                                'INSERT OR IGNORE INTO group_prompts (group_id, prompt_id) VALUES (?, ?)',
                                (group_id, pid)
                            )
                        
                        # Group Tags
                        for tag in g.get('tags', []):
                            cursor.execute(
                                'INSERT INTO group_tags (group_id, tag) VALUES (?, ?)',
                                (group_id, tag)
                            )
                
                # Migrate Settings
                geometries = data.get('window_geometries', {})
                for k, v in geometries.items():
                    cursor.execute(
                        'INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)',
                        (f"geo_{k}", v)
                    )
                
                conn.commit()
                
                # Rename JSON file to backup
                shutil.move(self.json_path, self.json_path + '.bak')
                print("Migration complete.")
                
            except Exception as e:
                print(f"Migration failed: {e}")
                conn.rollback()
        
        conn.close()

    # --- Prompts API ---

    def add_prompt(self, en_text, cn_text, prompt_type="positive"):
        en_text = en_text.strip()
        cn_text = cn_text.strip()
        
        conn = self._get_conn()
        cursor = conn.cursor()
        
        # Check existing
        cursor.execute('SELECT id, cn, type FROM prompts WHERE en = ?', (en_text,))
        existing = cursor.fetchone()
        
        if existing:
            pid, old_cn, old_type = existing
            updated = False
            new_cn = old_cn
            new_type = old_type
            
            if cn_text and cn_text != old_cn:
                # Only update if new cn is not just fallback
                if cn_text != en_text:
                    new_cn = cn_text
                    updated = True
            
            if prompt_type != old_type:
                new_type = prompt_type
                updated = True
            
            if updated:
                cursor.execute('UPDATE prompts SET cn = ?, type = ? WHERE id = ?', (new_cn, new_type, pid))
                conn.commit()
            
            conn.close()
            return {'id': pid, 'en': en_text, 'cn': new_cn, 'type': new_type}, False
        else:
            cursor.execute(
                'INSERT INTO prompts (en, cn, type) VALUES (?, ?, ?)',
                (en_text, cn_text, prompt_type)
            )
            pid = cursor.lastrowid
            conn.commit()
            conn.close()
            return {'id': pid, 'en': en_text, 'cn': cn_text, 'type': prompt_type}, True

    def batch_add_prompts(self, prompts_list):
        """
        Batch add prompts.
        prompts_list: list of dicts {'en': str, 'cn': str, 'type': str}
        Returns: list of prompt_ids
        """
        conn = self._get_conn()
        cursor = conn.cursor()
        
        added_ids = []
        
        try:
            for p in prompts_list:
                en_text = p['en'].strip()
                cn_text = p['cn'].strip()
                prompt_type = p.get('type', 'positive')
                
                # Check existing
                cursor.execute('SELECT id, cn, type FROM prompts WHERE en = ?', (en_text,))
                existing = cursor.fetchone()
                
                if existing:
                    pid, old_cn, old_type = existing
                    updated = False
                    new_cn = old_cn
                    new_type = old_type
                    
                    if cn_text and cn_text != old_cn:
                        if cn_text != en_text:
                            new_cn = cn_text
                            updated = True
                    
                    if prompt_type != old_type:
                        new_type = prompt_type
                        updated = True
                    
                    if updated:
                        cursor.execute('UPDATE prompts SET cn = ?, type = ? WHERE id = ?', (new_cn, new_type, pid))
                    
                    added_ids.append(pid)
                else:
                    cursor.execute(
                        'INSERT INTO prompts (en, cn, type) VALUES (?, ?, ?)',
                        (en_text, cn_text, prompt_type)
                    )
                    added_ids.append(cursor.lastrowid)
            
            conn.commit()
        except Exception as e:
            conn.rollback()
            raise e
        finally:
            conn.close()
            
        return added_ids

    def get_prompts(self, limit=None, offset=0, search_query=None, prompt_type=None):
        conn = self._get_conn()
        cursor = conn.cursor()
        
        query = 'SELECT id, en, cn, type FROM prompts WHERE 1=1'
        params = []
        
        if search_query:
            query += ' AND (en LIKE ? OR cn LIKE ?)'
            wildcard = f'%{search_query}%'
            params.extend([wildcard, wildcard])
            
        if prompt_type:
            query += ' AND type = ?'
            params.append(prompt_type)
            
        query += ' ORDER BY id ASC'
        
        if limit is not None:
            query += ' LIMIT ? OFFSET ?'
            params.extend([limit, offset])
            
        cursor.execute(query, params)
        rows = cursor.fetchall()
        conn.close()
        
        return [{'id': r[0], 'en': r[1], 'cn': r[2], 'type': r[3]} for r in rows]

    def update_prompt(self, prompt_id, en_text, cn_text, prompt_type="positive"):
        conn = self._get_conn()
        cursor = conn.cursor()
        cursor.execute(
            'UPDATE prompts SET en = ?, cn = ?, type = ? WHERE id = ?',
            (en_text.strip(), cn_text.strip(), prompt_type, prompt_id)
        )
        conn.commit()
        conn.close()

    def delete_prompt(self, prompt_id):
        conn = self._get_conn()
        cursor = conn.cursor()
        cursor.execute('DELETE FROM prompts WHERE id = ?', (prompt_id,))
        # Cascade delete handles group_prompts
        conn.commit()
        conn.close()

    # --- Groups API ---

    def get_groups(self, tag_filter=None):
        conn = self._get_conn()
        cursor = conn.cursor()
        
        # Get groups
        query = 'SELECT id, name, image_path FROM groups'
        params = []
        
        if tag_filter and tag_filter != "全部":
            # Subquery to find group_ids with this tag
            query += ' WHERE id IN (SELECT group_id FROM group_tags WHERE tag = ?)'
            params.append(tag_filter)
            
        cursor.execute(query, params)
        group_rows = cursor.fetchall()
        
        groups = []
        for gid, name, img_path in group_rows:
            # Get prompt_ids
            cursor.execute('SELECT prompt_id FROM group_prompts WHERE group_id = ?', (gid,))
            pids = [r[0] for r in cursor.fetchall()]
            
            # Get tags
            cursor.execute('SELECT tag FROM group_tags WHERE group_id = ?', (gid,))
            tags = [r[0] for r in cursor.fetchall()]
            
            groups.append({
                'id': gid, # Added ID for internal use, but UI uses name mostly
                'name': name,
                'prompt_ids': pids,
                'image_path': img_path,
                'tags': tags
            })
            
        conn.close()
        return groups

    def add_group(self, name, prompt_ids, image_path=None, tags=None):
        if tags is None:
            tags = []
        
        conn = self._get_conn()
        cursor = conn.cursor()
        
        try:
            cursor.execute(
                'INSERT INTO groups (name, image_path) VALUES (?, ?)',
                (name.strip(), image_path)
            )
            gid = cursor.lastrowid
            
            # Use executemany for better performance
            if prompt_ids:
                # Deduplicate prompt_ids to avoid UNIQUE constraint failure
                unique_pids = list(set(prompt_ids))
                cursor.executemany(
                    'INSERT OR IGNORE INTO group_prompts (group_id, prompt_id) VALUES (?, ?)',
                    [(gid, pid) for pid in unique_pids]
                )
                
            if tags:
                unique_tags = list(set(tags))
                cursor.executemany(
                    'INSERT OR IGNORE INTO group_tags (group_id, tag) VALUES (?, ?)',
                    [(gid, tag) for tag in unique_tags]
                )
                
            conn.commit()
            return {
                'id': gid,
                'name': name,
                'prompt_ids': prompt_ids,
                'image_path': image_path,
                'tags': tags
            }
        except sqlite3.IntegrityError as e:
            print(f"Add group failed (IntegrityError): {e}")
            conn.rollback()
            return None
        except Exception as e:
            print(f"Add group failed: {e}")
            conn.rollback()
            raise e
        finally:
            conn.close()

    def update_group_name(self, old_name, new_name):
        new_name = new_name.strip()
        if not new_name: return False
        
        conn = self._get_conn()
        cursor = conn.cursor()
        try:
            cursor.execute('UPDATE groups SET name = ? WHERE name = ?', (new_name, old_name))
            if cursor.rowcount > 0:
                conn.commit()
                return True
            return False
        except sqlite3.IntegrityError:
            return False
        finally:
            conn.close()

    def update_group_image(self, group_name, image_path):
        conn = self._get_conn()
        cursor = conn.cursor()
        cursor.execute('UPDATE groups SET image_path = ? WHERE name = ?', (image_path, group_name))
        conn.commit()
        conn.close()
        return True

    def update_group_tags(self, group_name, tags):
        conn = self._get_conn()
        cursor = conn.cursor()
        
        # Get ID
        cursor.execute('SELECT id FROM groups WHERE name = ?', (group_name,))
        res = cursor.fetchone()
        if not res:
            conn.close()
            return False
        gid = res[0]
        
        # Replace tags
        cursor.execute('DELETE FROM group_tags WHERE group_id = ?', (gid,))
        for tag in tags:
            cursor.execute('INSERT INTO group_tags (group_id, tag) VALUES (?, ?)', (gid, tag))
            
        conn.commit()
        conn.close()
        return True

    def delete_group(self, group_name):
        conn = self._get_conn()
        cursor = conn.cursor()
        cursor.execute('DELETE FROM groups WHERE name = ?', (group_name,))
        conn.commit()
        conn.close()

    def add_prompts_to_group(self, group_name, prompt_ids):
        conn = self._get_conn()
        cursor = conn.cursor()
        
        cursor.execute('SELECT id FROM groups WHERE name = ?', (group_name,))
        res = cursor.fetchone()
        if not res:
            conn.close()
            return False
        gid = res[0]
        
        for pid in prompt_ids:
            cursor.execute(
                'INSERT OR IGNORE INTO group_prompts (group_id, prompt_id) VALUES (?, ?)',
                (gid, pid)
            )
            
        conn.commit()
        conn.close()
        return True

    def remove_prompt_from_group(self, group_name, prompt_id):
        conn = self._get_conn()
        cursor = conn.cursor()
        
        cursor.execute('SELECT id FROM groups WHERE name = ?', (group_name,))
        res = cursor.fetchone()
        if not res:
            conn.close()
            return False
        gid = res[0]
        
        cursor.execute('DELETE FROM group_prompts WHERE group_id = ? AND prompt_id = ?', (gid, prompt_id))
        conn.commit()
        conn.close()
        return True

    def get_all_tags(self):
        conn = self._get_conn()
        cursor = conn.cursor()
        cursor.execute('SELECT DISTINCT tag FROM group_tags ORDER BY tag')
        tags = [r[0] for r in cursor.fetchall()]
        conn.close()
        return tags

    # --- Settings API ---

    def save_window_geometry(self, window_name, geometry):
        conn = self._get_conn()
        cursor = conn.cursor()
        key = f"geo_{window_name}"
        cursor.execute('INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)', (key, geometry))
        conn.commit()
        conn.close()

    def get_window_geometry(self, window_name):
        conn = self._get_conn()
        cursor = conn.cursor()
        key = f"geo_{window_name}"
        cursor.execute('SELECT value FROM settings WHERE key = ?', (key,))
        res = cursor.fetchone()
        conn.close()
        return res[0] if res else None
