import json
import re
import zipfile
from pathlib import Path
from bs4 import BeautifulSoup

def normalize(text):
    if not text: return ""
    return re.sub(r'\s+', '', text).lower()

def load_translations():
    cache_dir = Path("cache/book/json")
    trans_map = {}
    files_read = 0
    total_blocks = 0
    for p in cache_dir.glob("*.json"):
        try:
            with open(p, "r", encoding="utf-8") as f:
                data = json.load(f)
                files_read += 1
                for block in data.get("blocks", []):
                    en = block.get("english", "")
                    tr = block.get("turkish", "")
                    if en and tr:
                        total_blocks += 1
                        trans_map[normalize(en)] = tr
        except Exception as e:
            pass
    print(f"Read {files_read} files, found {total_blocks} total valid blocks.")
    return trans_map

def main():
    trans_map = load_translations()
    print(f"Loaded {len(trans_map)} translation blocks.")
    
    epub_path = Path("input/book.epub")
    if not epub_path.exists():
        print("EPUB not found.")
        return
        
    total_tags = 0
    matched_tags = 0
    
    with zipfile.ZipFile(epub_path, 'r') as z:
        for name in z.namelist():
            if name.endswith('.html') or name.endswith('.xhtml'):
                html = z.read(name).decode('utf-8')
                soup = BeautifulSoup(html, 'html.parser')
                
                # Check paragraphs and headings
                for tag in soup.find_all(['p', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'li', 'figcaption']):
                    text = tag.get_text()
                    if len(text.strip()) > 10:
                        total_tags += 1
                        norm_text = normalize(text)
                        if norm_text in trans_map:
                            matched_tags += 1
                        else:
                            # Try matching chunks or partials?
                            pass
                            
    print(f"Total EPUB text tags: {total_tags}")
    print(f"Matched directly: {matched_tags}")
    if total_tags > 0:
        print(f"Match rate: {matched_tags / total_tags * 100:.2f}%")

if __name__ == '__main__':
    main()
