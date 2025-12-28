import re
import json
from PIL import Image

def parse_mixed_input(text):
    """
    Parses mixed input where each line might contain English and Chinese.
    Returns (en_list, cn_list)
    """
    lines = [l.strip() for l in text.split('\n') if l.strip()]
    en_list = []
    cn_list = []
    
    for line in lines:
        # Find first Chinese character
        match = re.search(r'[\u4e00-\u9fa5]', line)
        if match:
            idx = match.start()
            en = line[:idx].strip()
            cn = line[idx:].strip()
        else:
            en = line.strip()
            cn = "" 
        
        if en:
            en_list.append(en)
            cn_list.append(cn)
            
    return en_list, cn_list

def parse_separate_input(text):
    """
    Parses comma-separated input.
    Returns list of strings.
    """
    # Replace Chinese comma and dunhao with English comma
    text = text.replace('，', ',').replace('、', ',')
    return [x.strip() for x in text.split(',') if x.strip()]

def parse_image_prompts(image_path):
    """
    Extracts prompts from image metadata (A1111 or ComfyUI).
    Returns (pos_prompt, neg_prompt) or (None, None) if failed.
    """
    try:
        img = Image.open(image_path)
        img.load()
        
        info = img.info
        pos_prompt = ""
        neg_prompt = ""
        
        # Strategy 1: A1111 'parameters'
        if 'parameters' in info:
            params = info['parameters']
            parts = params.split("Negative prompt:")
            if len(parts) > 1:
                pos_prompt = parts[0].strip()
                rest = parts[1]
                neg_parts = rest.split("Steps:")
                neg_prompt = neg_parts[0].strip()
            else:
                pos_parts = params.split("Steps:")
                pos_prompt = pos_parts[0].strip()
        
        # Strategy 2: ComfyUI 'prompt'
        elif 'prompt' in info:
            try:
                prompt_json = info.get('prompt', '{}')
                if isinstance(prompt_json, str):
                    data = json.loads(prompt_json)
                else:
                    data = prompt_json
                    
                texts = []
                for key, node in data.items():
                    if node.get('class_type') == 'CLIPTextEncode':
                        text = node.get('inputs', {}).get('text', '').strip()
                        if text:
                            texts.append(text)
                
                if len(texts) == 2:
                    pos_prompt = "\n---\n".join(texts)
                else:
                    pos_prompt = "\n".join(texts)
                    
            except Exception as e:
                print(f"ComfyUI parse error: {e}")
        
        return pos_prompt, neg_prompt
        
    except Exception as e:
        print(f"Error parsing image: {e}")
        return None, None
