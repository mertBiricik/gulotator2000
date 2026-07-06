import re
from pathlib import Path

extract_dir = Path("cache/epub_extract/OEBPS")
files = list(extract_dir.glob("*.xhtml"))
regex = re.compile(r'\bthe\b', re.IGNORECASE)

results = []
for f in files:
    with open(f, 'r', encoding='utf-8') as file:
        content = file.read()
    matches = regex.findall(content)
    if len(matches) > 10:
        results.append((f.name, len(matches)))

results.sort(key=lambda x: x[1], reverse=True)
for name, count in results:
    print(f"{name}: {count}")
