import fitz
from pathlib import Path

def create_6up_pdf():
    source_dir = Path("/home/ottobeeth/courses/karadul/prof.doktora yeterlilik gülşah")
    output_pdf_path = Path("/home/ottobeeth/courses/karadul/gulsah_6li_slaytlar.pdf")
    
    out_pdf = fitz.open()
    exclude_files = ["1-s2.0-S0378595521002252-main.pdf"]
    
    # Find all pdfs and sort them alphabetically
    pdf_files = sorted(source_dir.rglob("*.pdf"))
    
    # A4 portrait dimensions
    out_width = 595.0
    out_height = 842.0
    margin = 20.0
    
    # Cell dimensions for 2 columns, 3 rows
    cell_width = (out_width - 2 * margin) / 2
    cell_height = (out_height - 2 * margin) / 3
    
    # Add a little padding inside each cell so slides don't touch
    padding = 10.0
    
    total_processed = 0
    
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
                cell_idx = i % 6
                
                if cell_idx == 0:
                    current_out_page = out_pdf.new_page(width=out_width, height=out_height)
                
                row = cell_idx // 2
                col = cell_idx % 2
                
                x0 = margin + col * cell_width + padding
                y0 = margin + row * cell_height + padding
                x1 = margin + (col + 1) * cell_width - padding
                y1 = margin + (row + 1) * cell_height - padding
                
                rect = fitz.Rect(x0, y0, x1, y1)
                
                # Draw a very light border around the slide for aesthetics (optional)
                current_out_page.draw_rect(fitz.Rect(x0-1, y0-1, x1+1, y1+1), color=(0.8, 0.8, 0.8), width=0.5)
                
                current_out_page.show_pdf_page(rect, src, i, keep_proportion=True)
                
            src.close()
        except Exception as e:
            print(f"Error processing {pdf_file.name}: {e}")
            
    if len(out_pdf) > 0:
        out_pdf.save(output_pdf_path, garbage=3, deflate=True)
        print(f"\nSuccessfully created {output_pdf_path} with {len(out_pdf)} pages!")
        print(f"Combined {total_processed} presentations.")
    else:
        print("No valid PDFs found to process.")
        
    out_pdf.close()

if __name__ == "__main__":
    create_6up_pdf()
