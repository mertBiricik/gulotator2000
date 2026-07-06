import fitz
from pathlib import Path

def create_nup_pdf():
    source_dir = Path("/home/ottobeeth/courses/karadul/prof.doktora yeterlilik gülşah")
    output_pdf_path = Path("/home/ottobeeth/courses/karadul/gulsah_6li_slaytlar_yonetilebilir.pdf")
    
    out_pdf = fitz.open()
    exclude_files = ["1-s2.0-S0378595521002252-main.pdf"]
    
    pdf_files = sorted(source_dir.rglob("*.pdf"), key=lambda p: p.relative_to(source_dir))
    
    # A4 Portrait dimensions
    out_width = 595.0
    out_height = 842.0
    
    # Margins
    margin_top = 40.0
    margin_bottom = 30.0
    margin_sides = 20.0
    
    cols = 2
    rows = 3
    nup = cols * rows
    
    cell_width = (out_width - 2 * margin_sides) / cols
    cell_height = (out_height - margin_top - margin_bottom) / rows
    
    # Padding inside each cell
    padding = 12.0
    
    global_page_num = 1
    total_processed = 0
    
    def un_turkish(text):
        tr_map = {'ı': 'i', 'İ': 'I', 'ş': 's', 'Ş': 'S', 'ğ': 'g', 'Ğ': 'G', 'ç': 'c', 'Ç': 'C', 'ö': 'o', 'Ö': 'O', 'ü': 'u', 'Ü': 'U'}
        for s, r in tr_map.items():
            text = text.replace(s, r)
        return text
    
    for pdf_file in pdf_files:
        if pdf_file.name in exclude_files:
            continue
            
        try:
            src = fitz.open(pdf_file)
            num_pages = len(src)
            if num_pages == 0:
                continue
                
            print(f"Processing {pdf_file.name} ({num_pages} pages)")
            total_processed += 1
            
            for i in range(num_pages):
                cell_idx = i % nup
                
                # Start a new page if cell_idx is 0
                if cell_idx == 0:
                    current_out_page = out_pdf.new_page(width=out_width, height=out_height)
                    
                    # Add Header: File name with Folder
                    rel_path = pdf_file.relative_to(source_dir)
                    folder_str = str(rel_path.parent)
                    if folder_str == ".":
                        folder_str = "Ana Klasor"
                        
                    raw_header = f"[{folder_str}] {pdf_file.name.replace('.pdf', '')}"
                    header_text = un_turkish(raw_header)
                    # Make sure it doesn't overflow, simple slice if too long
                    if len(header_text) > 100:
                        header_text = header_text[:97] + "..."
                    current_out_page.insert_text((margin_sides, margin_top - 15), header_text, fontsize=12, color=(0.1, 0.2, 0.4))
                    
                    # Add line under header
                    current_out_page.draw_line((margin_sides, margin_top - 5), (out_width - margin_sides, margin_top - 5), color=(0.5, 0.5, 0.5), width=1)
                    
                    # Add Footer: Page number
                    footer_text = f"Sayfa {global_page_num}"
                    current_out_page.insert_text((out_width/2 - 20, out_height - margin_bottom + 15), footer_text, fontsize=10, color=(0.4, 0.4, 0.4))
                    global_page_num += 1
                    
                row = cell_idx // cols
                col = cell_idx % cols
                
                x0 = margin_sides + col * cell_width + padding
                y0 = margin_top + row * cell_height + padding
                x1 = margin_sides + (col + 1) * cell_width - padding
                y1 = margin_top + (row + 1) * cell_height - padding
                
                rect = fitz.Rect(x0, y0, x1, y1)
                
                # Draw a very light border around the slide
                current_out_page.draw_rect(fitz.Rect(x0-1, y0-1, x1+1, y1+1), color=(0.8, 0.8, 0.8), width=0.5)
                
                # Insert the slide
                current_out_page.show_pdf_page(rect, src, i, keep_proportion=True)
                
                # Add slide number directly under each slide
                slide_num_text = f"[{i+1}/{num_pages}]"
                cell_center_x = margin_sides + col * cell_width + cell_width / 2
                current_out_page.insert_text((cell_center_x - 12, y1 + 9), slide_num_text, fontsize=7, color=(0.5, 0.5, 0.5))
                
            src.close()
        except Exception as e:
            print(f"Error processing {pdf_file.name}: {e}")
            
    if len(out_pdf) > 0:
        out_pdf.save(output_pdf_path, garbage=3, deflate=True)
        print(f"\nSuccessfully created {output_pdf_path} with {len(out_pdf)} pages!")
    else:
        print("No valid PDFs found to process.")
        
    out_pdf.close()

if __name__ == "__main__":
    create_nup_pdf()
