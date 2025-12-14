import json
import os

DATA_FILE = 'data.json'

class DataManager:
    def __init__(self):
        self.filepath = os.path.join(os.path.dirname(__file__), DATA_FILE)
        self.data = self.load_data()
        self.migrate_data()
        self.deduplicate_prompts()

    def migrate_data(self):
        changed = False
        for p in self.data['prompts']:
            if 'type' not in p:
                p['type'] = 'positive'
                changed = True
        
        if 'groups' in self.data:
            for g in self.data['groups']:
                if 'tags' not in g:
                    g['tags'] = []
                    changed = True

        if changed:
            self.save_data()

    def deduplicate_prompts(self):
        prompts_by_en = {}
        for p in self.data['prompts']:
            en = p['en']
            if en not in prompts_by_en:
                prompts_by_en[en] = []
            prompts_by_en[en].append(p)
        
        if len(prompts_by_en) == len(self.data['prompts']):
            return

        new_prompts = []
        id_mapping = {} # old_id -> new_id

        for en, group in prompts_by_en.items():
            if len(group) == 1:
                new_prompts.append(group[0])
                continue
            
            # Find best candidate: prefer one with translation
            best_prompt = group[0]
            for p in group:
                # If current best has no translation (cn==en or empty) and p has one, swap
                best_has_trans = best_prompt['cn'] and best_prompt['cn'] != best_prompt['en']
                p_has_trans = p['cn'] and p['cn'] != p['en']
                
                if not best_has_trans and p_has_trans:
                    best_prompt = p
            
            new_prompts.append(best_prompt)
            
            for p in group:
                if p['id'] != best_prompt['id']:
                    id_mapping[p['id']] = best_prompt['id']

        self.data['prompts'] = new_prompts
        
        # Update groups
        if id_mapping:
            valid_ids = set(p['id'] for p in new_prompts)
            for group in self.data['groups']:
                new_group_ids = set()
                for pid in group['prompt_ids']:
                    if pid in id_mapping:
                        new_group_ids.add(id_mapping[pid])
                    elif pid in valid_ids:
                        new_group_ids.add(pid)
                group['prompt_ids'] = list(new_group_ids)
            
        self.save_data()

    def load_data(self):
        if not os.path.exists(self.filepath):
            return {"prompts": [], "groups": []}
        try:
            with open(self.filepath, 'r', encoding='utf-8') as f:
                return json.load(f)
        except (json.JSONDecodeError, IOError):
            return {"prompts": [], "groups": []}

    def save_data(self):
        try:
            with open(self.filepath, 'w', encoding='utf-8') as f:
                json.dump(self.data, f, ensure_ascii=False, indent=4)
        except IOError as e:
            print(f"Error saving data: {e}")

    def add_prompt(self, en_text, cn_text, prompt_type="positive"):
        en_text = en_text.strip()
        cn_text = cn_text.strip()
        
        # Check for existing
        for prompt in self.data['prompts']:
            if prompt['en'] == en_text:
                # Update if cn is provided and different, or if original cn was same as en (meaning no translation)
                updated = False
                
                # Logic to decide whether to update CN
                # We update if:
                # 1. The new CN is different from the new EN (user provided a specific translation)
                #    AND it's different from existing CN (change needed)
                # OR
                # 2. The new CN is same as EN (no specific translation provided), 
                #    BUT the existing CN is ALSO same as EN (no existing translation),
                #    (and maybe we don't even need to update if they are identical, but logic holds).
                
                is_new_cn_fallback = (cn_text == en_text)
                has_existing_translation = (prompt['cn'] != prompt['en'])
                
                if is_new_cn_fallback and has_existing_translation:
                    # Do not overwrite existing translation with fallback
                    pass
                elif cn_text and cn_text != prompt['cn']:
                     prompt['cn'] = cn_text
                     updated = True
                
                # Also update type if provided and different? 
                # Usually we might want to respect the new type if the user explicitly adds it again with a type.
                if prompt.get('type') != prompt_type:
                    prompt['type'] = prompt_type
                    updated = True
                    
                if updated:
                    self.save_data()
                return prompt, False # False means not new

        # Generate a simple ID based on max existing ID or 1
        existing_ids = [p['id'] for p in self.data['prompts']]
        new_id = max(existing_ids) + 1 if existing_ids else 1
        
        new_prompt = {
            "id": new_id,
            "en": en_text,
            "cn": cn_text,
            "type": prompt_type
        }
        self.data['prompts'].append(new_prompt)
        self.save_data()
        return new_prompt, True # True means new

    def get_prompts(self):
        return self.data['prompts']

    def add_group(self, name, prompt_ids, image_path=None, tags=None):
        if tags is None:
            tags = []
        new_group = {
            "name": name.strip(),
            "prompt_ids": prompt_ids,
            "image_path": image_path,
            "tags": tags
        }
        # Check if group name exists, overwrite or append? Let's append for now but maybe unique names are better.
        # For simplicity, we allow duplicate names but ideally shouldn't.
        self.data['groups'].append(new_group)
        self.save_data()
        return new_group

    def update_group_tags(self, group_name, tags):
        for group in self.data['groups']:
            if group['name'] == group_name:
                group['tags'] = tags
                self.save_data()
                return True
        return False

    def get_all_tags(self):
        tags = set()
        for group in self.data['groups']:
            for tag in group.get('tags', []):
                tags.add(tag)
        return sorted(list(tags))

    def update_prompt(self, prompt_id, en_text, cn_text, prompt_type="positive"):
        for prompt in self.data['prompts']:
            if prompt['id'] == prompt_id:
                prompt['en'] = en_text.strip()
                prompt['cn'] = cn_text.strip()
                prompt['type'] = prompt_type
                break
        self.save_data()

    def get_groups(self):
        return self.data['groups']

    def add_prompts_to_group(self, group_name, prompt_ids):
        for group in self.data['groups']:
            if group['name'] == group_name:
                # Avoid duplicates in group
                current_ids = set(group['prompt_ids'])
                for pid in prompt_ids:
                    if pid not in current_ids:
                        group['prompt_ids'].append(pid)
                        current_ids.add(pid)
                self.save_data()
                return True
        return False

    def save_window_geometry(self, window_name, geometry):
        if 'window_geometries' not in self.data:
            self.data['window_geometries'] = {}
        self.data['window_geometries'][window_name] = geometry
        self.save_data()

    def get_window_geometry(self, window_name):
        return self.data.get('window_geometries', {}).get(window_name)

    def delete_prompt(self, prompt_id):
        self.data['prompts'] = [p for p in self.data['prompts'] if p['id'] != prompt_id]
        # Also remove from groups
        for group in self.data['groups']:
            if prompt_id in group['prompt_ids']:
                group['prompt_ids'].remove(prompt_id)
        self.save_data()

    def delete_group(self, group_name):
        self.data['groups'] = [g for g in self.data['groups'] if g['name'] != group_name]
        self.save_data()

    def remove_prompt_from_group(self, group_name, prompt_id):
        for group in self.data['groups']:
            if group['name'] == group_name:
                if prompt_id in group['prompt_ids']:
                    group['prompt_ids'].remove(prompt_id)
                    self.save_data()
                    return True
        return False

    def update_group_name(self, old_name, new_name):
        new_name = new_name.strip()
        if not new_name:
            return False
            
        # Check if new name already exists
        for group in self.data['groups']:
            if group['name'] == new_name:
                return False

        for group in self.data['groups']:
            if group['name'] == old_name:
                group['name'] = new_name
                self.save_data()
                return True
        return False

    def update_group_image(self, group_name, image_path):
        for group in self.data['groups']:
            if group['name'] == group_name:
                group['image_path'] = image_path
                self.save_data()
                return True
        return False
