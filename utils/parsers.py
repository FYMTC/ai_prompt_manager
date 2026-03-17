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
            
            # Handle "Negative prompt:" label
            if "Negative prompt:" in params:
                parts = params.split("Negative prompt:")
                pos_prompt = parts[0].strip()
                rest = parts[1]
                
                # The negative prompt usually ends before "Steps:"
                if "Steps:" in rest:
                    neg_parts = rest.split("Steps:")
                    neg_prompt = neg_parts[0].strip()
                else:
                    neg_prompt = rest.strip()
            else:
                # No negative prompt label, check for Steps to cut off
                if "Steps:" in params:
                    pos_parts = params.split("Steps:")
                    pos_prompt = pos_parts[0].strip()
                else:
                    pos_prompt = params.strip()
                    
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
                
                # Heuristic: usually positive is longer or first? 
                # Or maybe we can't distinguish easily without more context.
                # For now, join them.
                if len(texts) > 0:
                    pos_prompt = "\n".join(texts)
                    
            except Exception as e:
                print(f"ComfyUI parse error: {e}")
        
        # Post-processing for user specific format
        # User reported: 
        # Positive: ...
        # ---
        # Base:bad quality...
        
        # If pos_prompt contains "---", split it
        if "---" in pos_prompt:
            parts = pos_prompt.split("---")
            pos_prompt = parts[0].strip()
            potential_neg = parts[1].strip()
            
            # If we didn't find a negative prompt earlier, use this
            if not neg_prompt:
                neg_prompt = potential_neg
        
        # Clean up "Base:" prefix in negative prompt if present
        if neg_prompt.startswith("Base:"):
            neg_prompt = neg_prompt[5:].strip()
            
        return pos_prompt, neg_prompt
        
    except Exception as e:
        print(f"Error parsing image: {e}")
        return None, None
