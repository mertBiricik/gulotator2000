import zipfile
import re
from pathlib import Path

extract_dir = Path("cache/epub_extract/OEBPS")
epub_path = Path("input/book.epub")
completed_file = extract_dir.parent / "completed.txt"

with open(completed_file, "r", encoding="utf-8") as f:
    completed = set(line.strip() for line in f if line.strip())

to_revert = []

for file_name in completed:
    # also revert all files if they are small and might have failed
    if file_name.startswith("index"):
        to_revert.append(file_name)
    elif file_name.startswith("part"):
        to_revert.append(file_name)
    elif file_name in ["fm01.xhtml", "notice.xhtml", "copy.xhtml", "contri.xhtml", "nav.xhtml"]:
        to_revert.append(file_name)

# deduplicate
to_revert = list(set(to_revert))

print(f"Found {len(to_revert)} additional files to revert.")

with zipfile.ZipFile(epub_path, 'r') as z:
    for file_name in to_revert:
        epub_internal_path = f"OEBPS/{file_name}"
        try:
            z.extract(epub_internal_path, "cache/epub_extract")
        except KeyError:
            print(f"Skipping {file_name}, not in EPUB.")
        if file_name in completed:
            completed.remove(file_name)

with open(completed_file, "w", encoding="utf-8") as f:
    for name in sorted(list(completed)):
        f.write(name + "\n")

print(f"Reverted additional files: {to_revert}")
