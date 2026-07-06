import zipfile
import re
from pathlib import Path

extract_dir = Path("cache/epub_extract/OEBPS")
epub_path = Path("input/book.epub")
completed_file = extract_dir.parent / "completed.txt"

with open(completed_file, "r", encoding="utf-8") as f:
    completed = set(line.strip() for line in f if line.strip())

to_revert = []
regex = re.compile(r'\bthe\b', re.IGNORECASE)

for file_name in completed:
    file_path = extract_dir / file_name
    if not file_path.exists(): continue
    
    with open(file_path, "r", encoding="utf-8") as f:
        lines = f.readlines()
        
    non_ref_the_count = 0
    for line in lines:
        if 'class="ref"' not in line and 'class="biblio"' not in line:
            non_ref_the_count += len(regex.findall(line))
            
    if non_ref_the_count > 50:
        to_revert.append(file_name)

print(f"Found {len(to_revert)} corrupted files to revert.")

with zipfile.ZipFile(epub_path, 'r') as z:
    for file_name in to_revert:
        epub_internal_path = f"OEBPS/{file_name}"
        z.extract(epub_internal_path, "cache/epub_extract")
        completed.remove(file_name)

with open(completed_file, "w", encoding="utf-8") as f:
    for name in sorted(list(completed)):
        f.write(name + "\n")

print(f"Reverted files: {to_revert}")
