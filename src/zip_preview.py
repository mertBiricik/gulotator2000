import os
import zipfile
from pathlib import Path

extract_dir = Path("cache/epub_extract")
out_epub = Path("output/book_tr_orj_preview.epub")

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
