#!/usr/bin/env python3
"""
NotebookLM için PDF Hazırlayıcı
================================
Bu script:
1. PDF'lerdeki DRM/kopya korumasını temizler (pikepdf ile yeniden kaydederek)
2. Büyük kitapları NotebookLM'in 500.000 kelime sınırına uygun parçalara böler
3. Her parçayı optimize ederek dosya boyutunu düşürür

Çıktı: notebooklm_ready/ klasörüne kaydedilir
"""

import os
import math
import pikepdf

# ─── Ayarlar ───────────────────────────────────────────────
INPUT_DIR = "/home/ottobeeth/courses/karadul/gulotator2000/input"
OUTPUT_DIR = "/home/ottobeeth/courses/karadul/gulotator2000/notebooklm_ready"

# Kitaplar ve kaç parçaya bölünecekleri
# Kural: Her parça ~400-500 sayfa olmalı (500.000 kelime sınırına güvenli mesafe)
BOOKS = {
    "kandel.pdf": {
        "parts": 4,  # 1694 sayfa → ~424 sayfa/parça
        "label": "Kandel"
    },
    "purves.pdf": {
        "parts": 3,  # 958 sayfa → ~320 sayfa/parça
        "label": "Purves"
    },
    "gazzaniga.pdf": {
        "parts": 2,  # 771 sayfa → ~386 sayfa/parça
        "label": "Gazzaniga"
    }
}


def clean_and_split_pdf(input_path: str, label: str, num_parts: int, output_dir: str):
    """
    PDF'i DRM'den temizleyip belirtilen sayıda parçaya böler.
    pikepdf ile açıp yeniden kaydetmek tüm kısıtlamaları (restrictions) temizler.
    """
    print(f"\n{'='*60}")
    print(f"📖 {label} işleniyor: {os.path.basename(input_path)}")
    print(f"{'='*60}")

    # PDF'i aç (pikepdf şifreli/kilitli dosyaları da açabilir)
    try:
        pdf = pikepdf.open(input_path)
    except Exception as e:
        print(f"  ❌ HATA: Dosya açılamadı - {e}")
        return

    total_pages = len(pdf.pages)
    pages_per_part = math.ceil(total_pages / num_parts)

    print(f"  📄 Toplam sayfa: {total_pages}")
    print(f"  ✂️  {num_parts} parçaya bölünecek (~{pages_per_part} sayfa/parça)")

    for part_num in range(1, num_parts + 1):
        start_page = (part_num - 1) * pages_per_part
        end_page = min(part_num * pages_per_part, total_pages)

        if start_page >= total_pages:
            break

        # Yeni temiz PDF oluştur
        new_pdf = pikepdf.Pdf.new()

        for page_idx in range(start_page, end_page):
            new_pdf.pages.append(pdf.pages[page_idx])

        # Dosya adı: Kandel_Part1_s1-424.pdf
        output_filename = f"{label}_Part{part_num}_s{start_page+1}-{end_page}.pdf"
        output_path = os.path.join(output_dir, output_filename)

        # Kaydet — linearize=True web için optimize eder, boyutu düşürür
        new_pdf.save(
            output_path,
            linearize=True,
            object_stream_mode=pikepdf.ObjectStreamMode.generate
        )

        file_size_mb = os.path.getsize(output_path) / (1024 * 1024)
        print(f"  ✅ Part {part_num}: sayfa {start_page+1}-{end_page} → {output_filename} ({file_size_mb:.1f} MB)")

        new_pdf.close()

    pdf.close()
    print(f"  🎉 {label} tamamlandı!")


def main():
    # Çıktı klasörünü oluştur
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    print("🚀 NotebookLM PDF Hazırlayıcı başlatılıyor...")
    print(f"📁 Çıktı klasörü: {OUTPUT_DIR}")

    for filename, config in BOOKS.items():
        input_path = os.path.join(INPUT_DIR, filename)

        if not os.path.exists(input_path):
            print(f"\n⚠️  {filename} bulunamadı, atlanıyor...")
            continue

        clean_and_split_pdf(
            input_path=input_path,
            label=config["label"],
            num_parts=config["parts"],
            output_dir=OUTPUT_DIR
        )

    # Sonuç özeti
    print(f"\n{'='*60}")
    print("📊 SONUÇ ÖZETİ")
    print(f"{'='*60}")

    if os.path.exists(OUTPUT_DIR):
        total_size = 0
        files = sorted(os.listdir(OUTPUT_DIR))
        for f in files:
            fpath = os.path.join(OUTPUT_DIR, f)
            size_mb = os.path.getsize(fpath) / (1024 * 1024)
            total_size += size_mb
            print(f"  📄 {f:45s} {size_mb:>7.1f} MB")
        print(f"  {'─'*55}")
        print(f"  {'Toplam':45s} {total_size:>7.1f} MB")
        print(f"\n✅ Tüm dosyalar NotebookLM'e yüklenmeye hazır!")
        print(f"📂 Klasör: {OUTPUT_DIR}")


if __name__ == "__main__":
    main()
