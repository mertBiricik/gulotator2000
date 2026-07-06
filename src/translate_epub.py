import asyncio
import json
import logging
import os
import re
import shutil
import time
import zipfile
from pathlib import Path
from typing import List

from google import genai
from google.genai import types
from bs4 import BeautifulSoup, NavigableString, Tag
from pydantic import BaseModel, Field

import yaml

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

class Config(BaseModel):
    gemini_api_keys: List[str] = []
    max_concurrent: int = 1

def load_config() -> Config:
    with open("config.yaml", "r") as f:
        data = yaml.safe_load(f)
    
    keys_env = os.environ.get("GEMINI_API_KEYS", "")
    keys = [k.strip() for k in keys_env.split(",") if k.strip()]
    
    # Fallback to single key if available
    if not keys:
        single = os.environ.get("GEMINI_API_KEY", "")
        if single:
            keys = [single]
            
    return Config(
        gemini_api_keys=keys,
        max_concurrent=data.get("max_concurrent", 1)
    )

class KeyManager:
    def __init__(self, keys: List[str]):
        if not keys:
            raise ValueError("No API keys provided!")
        self.keys = keys
        self.current_index = 0
        self.lock = asyncio.Lock()
        self.client = genai.Client(api_key=self.keys[self.current_index])
        
    async def rotate_key(self):
        async with self.lock:
            self.current_index = (self.current_index + 1) % len(self.keys)
            logging.warning(f"*** ROTATING API KEY *** Now using key index {self.current_index + 1}/{len(self.keys)}")
            self.client = genai.Client(api_key=self.keys[self.current_index])
            
    def get_client(self):
        return self.client

class TranslatedBatch(BaseModel):
    translations: List[str] = Field(description="Array of translated HTML snippets, EXACTLY matching the length of the input array.")

SYSTEM_PROMPT = """You are a professional medical translator.
You will be provided with a JSON array of HTML snippets from an academic textbook (Principles of Neural Science).
Your task is to translate the text content of each HTML snippet into Turkish.

CRITICAL INSTRUCTIONS:
1. PRESERVE ALL HTML TAGS: Do NOT remove, add, or change any HTML tags (e.g., <span>, <i>, <b>, <a>, <sup>).
2. PRESERVE ATTRIBUTES: Keep all class names, ids, and hrefs exactly as they are.
3. ARRAY LENGTH: You MUST return a JSON array of the exact same length as the input array. Element i in your output must be the translation of element i in the input.
4. MEDICAL ACCURACY: Use proper Turkish medical terminology.
5. If a snippet is just numbers, punctuation, or empty, return it exactly as is.

Example Input:
["<p class='title'>Brain <i>anatomy</i></p>", "<span>Fig 1.2</span>"]
Example Output:
{"translations": ["<p class='title'>Beyin <i>anatomisi</i></p>", "<span>Şekil 1.2</span>"]}
"""

async def translate_batch(key_manager: KeyManager, snippets: List[str], retries=10) -> List[str]:
    if not snippets:
        return []
        
    prompt = json.dumps(snippets, ensure_ascii=False)
    
    for attempt in range(retries):
        try:
            client = key_manager.get_client()
            resp = await asyncio.wait_for(
                client.aio.models.generate_content(
                    model='gemini-2.5-flash',
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        system_instruction=SYSTEM_PROMPT,
                        response_mime_type="application/json",
                        response_schema=TranslatedBatch,
                        temperature=0.1,
                    )
                ),
                timeout=60.0
            )
            data = json.loads(resp.text)
            translations = data.get("translations", [])
            
            if len(translations) == len(snippets):
                return translations
            else:
                logging.warning(f"Length mismatch: got {len(translations)}, expected {len(snippets)}. Retrying...")
                await asyncio.sleep(2)
                
        except Exception as e:
            err_str = str(e).lower()
            if "recitation" in err_str:
                logging.warning("RECITATION error, skipping this batch.")
                return snippets
            
            logging.error(f"API Error (attempt {attempt+1}): {e}")
            if "429" in err_str or "quota" in err_str or "exhausted" in err_str:
                await key_manager.rotate_key()
                await asyncio.sleep(5)
            else:
                await asyncio.sleep(2 ** min(attempt, 5))
            
    logging.error("Failed to translate batch after retries. Quota exhausted on all keys!")
    raise Exception("Global quota exhausted or fatal API error.")

async def process_html_file(key_manager: KeyManager, file_path: Path, semaphore: asyncio.Semaphore, completed_set: set):
    if file_path.name in completed_set:
        return
        
    async with semaphore:
        with open(file_path, "r", encoding="utf-8") as f:
            html = f.read()
            
        soup = BeautifulSoup(html, "html.parser")
        tags_to_translate = soup.find_all(['p', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'li', 'figcaption', 'td', 'th', 'div'])
        
        valid_tags = []
        for tag in tags_to_translate:
            if tag.name == 'div':
                if tag.find(['p', 'div', 'ul', 'ol', 'table']):
                    continue
            text_content = tag.get_text(strip=True)
            if len(text_content) > 1 and re.search(r'[a-zA-Z]', text_content):
                valid_tags.append(tag)
                
        if not valid_tags:
            completed_set.add(file_path.name)
            return
            
        logging.info(f"Processing {file_path.name} ({len(valid_tags)} tags)")
        
        BATCH_SIZE = 20
        for i in range(0, len(valid_tags), BATCH_SIZE):
            batch_tags = valid_tags[i:i+BATCH_SIZE]
            snippets = [tag.decode_contents() for tag in batch_tags]
            
            translations = await translate_batch(key_manager, snippets)
            
            for tag, translated_html in zip(batch_tags, translations):
                try:
                    new_soup = BeautifulSoup(translated_html, "html.parser")
                    tag.clear()
                    for child in new_soup.children:
                        tag.append(child)
                except Exception as e:
                    logging.error(f"Error parsing translated HTML: {e}")
                    
            await asyncio.sleep(0.5) 
            
        # Write atomically
        tmp_path = file_path.with_suffix('.tmp')
        with open(tmp_path, "w", encoding="utf-8") as f:
            f.write(str(soup))
        tmp_path.replace(file_path)
        
        # Mark as done
        completed_set.add(file_path.name)
        with open(file_path.parent.parent / "completed.txt", "a") as f:
            f.write(file_path.name + "\n")
            
        logging.info(f"Finished {file_path.name}")

async def main():
    cfg = load_config()
    key_manager = KeyManager(cfg.gemini_api_keys)
    
    epub_path = Path("input/book.epub")
    extract_dir = Path("cache/epub_extract")
    out_epub = Path("output/book_tr_orj.epub")
    
    if not epub_path.exists():
        logging.error(f"EPUB not found at {epub_path}")
        return
        
    # Only extract if it doesn't exist, to resume
    if not extract_dir.exists():
        logging.info("Extracting EPUB for the first time...")
        with zipfile.ZipFile(epub_path, 'r') as z:
            z.extractall(extract_dir)
            
    completed_file = extract_dir / "completed.txt"
    completed_set = set()
    if completed_file.exists():
        with open(completed_file, "r") as f:
            completed_set = set([line.strip() for line in f if line.strip()])
            
    logging.info(f"Resuming with {len(completed_set)} already completed files.")
        
    html_files = []
    for root, _, files in os.walk(extract_dir):
        for f in files:
            if f.endswith(('.html', '.xhtml', '.htm')):
                html_files.append(Path(root) / f)
                
    logging.info(f"Found {len(html_files)} HTML files to process.")
    
    semaphore = asyncio.Semaphore(cfg.max_concurrent)
    tasks = [process_html_file(key_manager, p, semaphore, completed_set) for p in html_files]
    
    await asyncio.gather(*tasks)
    
    logging.info("Zipping translated EPUB...")
    with zipfile.ZipFile(out_epub, 'w', zipfile.ZIP_DEFLATED) as z:
        mimetype_path = extract_dir / "mimetype"
        if mimetype_path.exists():
            z.write(mimetype_path, "mimetype", compress_type=zipfile.ZIP_STORED)
            
        for root, _, files in os.walk(extract_dir):
            for f in files:
                file_path = Path(root) / f
                if file_path.name in ("mimetype", "completed.txt"):
                    continue
                arcname = file_path.relative_to(extract_dir)
                z.write(file_path, arcname)
                
    logging.info(f"Done! Saved to {out_epub}")

if __name__ == "__main__":
    asyncio.run(main())
