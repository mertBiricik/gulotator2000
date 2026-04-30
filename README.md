# gulotator2000

PDF kitap çevirici. Bir İngilizce PDF kitabı alır; iki çıktı üretir:

- İngilizce EPUB (orijinal yapıyla)
- Türkçe PDF (aynı yapıyla, çevrilmiş)

Çeviri motoru: Gemini 2.5 Flash. Her sayfa görüntüsü modele tek istekle gönderilir; yapısal JSON yanıt alınır; iki çıktı bu JSON'lardan derlenir.

## Pipeline

1. PDF -> sayfa görüntüleri (PyMuPDF)
2. Sayfa görüntüsü -> Gemini 2.5 Flash -> yapısal JSON (PageOutput)
3. Yanıtlar `cache/json/page_NNNN.json` olarak diske önbelleklenir
4. JSON'lar -> İngilizce EPUB (ebooklib)
5. JSON'lar -> Türkçe PDF (WeasyPrint)

Önbellek sayesinde işlem yarıda kalırsa kaldığı yerden devam eder. Sözlük (`glossary.yaml`) çeviri tutarlılığı için sayfa boyunca biriktirilir.

## Kurulum

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

WeasyPrint için sistem bağımlılıkları (Fedora):

```bash
sudo dnf install -y pango cairo gdk-pixbuf2 libffi-devel
```

API anahtarı:

```bash
cp .env.example .env
echo "GEMINI_API_KEY=..." > .env
```

## Kullanım

### Yeni bir kitap için config'i otomatik üret

PDF'i `input/` dizinine yerleştir (dosya adı serbest), sonra:

```bash
python -m src.pipeline init
```

`init` komutu şunları yapar:

- `input/` içindeki PDF'i otomatik bulur (veya `--pdf` ile belirt)
- PDF metadata'sından (`/Info` sözlüğü) başlık ve yazarı okur
- Başlıktan slug üretir (örn. `mit-introduction-to-algorithms`)
- Slug'a göre `cache/{slug}/...` ve `output/{slug}_*.epub|pdf` yollarını ayarlar
- Yeni bir UUID identifier üretir
- Eski `config.yaml`'ı `config.yaml.bak`'a alır
- Yeni `config.yaml`'ı yazar

PDF metadata'sı zayıf veya eksikse Gemini'ye ilk sayfaları sorarak başlık/yazar/Türkçe başlık tespit ettirebilirsin:

```bash
python -m src.pipeline init --detect-with-gemini
```

Önceki kitabın cache + output dosyalarını tamamen temizlemek için:

```bash
python -m src.pipeline init --detect-with-gemini --clean
```

Diğer faydalı bayraklar:

- `--pdf path/to/book.pdf` belirli bir PDF zorla
- `--slug benim-slugum` slug'ı el ile belirle
- `--no-backup` eski config'i yedeklemeden üzerine yaz
- `--print-config` üretilen config'i stdout'a yaz

### Pipeline çalıştırma

`init` sonrası tek komutla tüm pipeline:

```bash
python -m src.pipeline all
```

Aşamalı:

```bash
python -m src.pipeline render
python -m src.pipeline translate
python -m src.pipeline build-epub
python -m src.pipeline build-pdf
```

Belirli sayfa aralığı (test için):

```bash
python -m src.pipeline render --page-start 1 --page-end 5
python -m src.pipeline translate
python -m src.pipeline build-epub
python -m src.pipeline build-pdf
```

### Birden fazla kitap

Her kitap için sırayla:

1. Önceki kitabın PDF'ini `input/` dizininden çıkar.
2. Yeni PDF'i `input/` içine koy.
3. `python -m src.pipeline init --detect-with-gemini` (yeni config + yeni slug + yeni cache dizini).
4. `python -m src.pipeline all`.

Slug'a göre cache ayrıldığı için kitaplar birbirinin önbelleğini bozmaz; istersen eski bir kitaba geri dönüp `init --slug eski-slug` ile config'i geri yazabilirsin.

## Yapı

`init` komutu çalıştırıldıktan sonra slug'a göre dizinler oluşur:

```
gulotator2000/
├── input/some-book.pdf
├── cache/
│   └── {slug}/
│       ├── pages/page_0001.png
│       ├── json/page_0001.json
│       ├── images/...
│       └── glossary.yaml
├── output/
│   ├── {slug}_en.epub
│   └── {slug}_tr.pdf
├── src/
│   ├── schema.py        # Pydantic modelleri (Gemini response_schema)
│   ├── prompts.py       # sistem promptu + sayfa promptu
│   ├── render.py        # PyMuPDF: sayfa render + image extract
│   ├── translate.py     # async Gemini istemci, retry, cache
│   ├── glossary.py      # birikimli sözlük
│   ├── setup.py         # init: PDF + Gemini ile metadata tespit, config üret
│   ├── build_epub.py
│   ├── build_pdf.py
│   └── pipeline.py      # CLI: init | render | translate | build-epub | build-pdf | all
├── assets/css/pdf.css   # WeasyPrint paged-media stilleri
├── config.yaml          # init tarafından üretilir; eski sürüm config.yaml.bak
└── requirements.txt
```

## Önemli Notlar

- Modelin sayfa görüntüsünü gördüğü için tablo, formül ve şekil yapısı korunur. Sadece metin gönderme yaklaşımına göre belirgin avantaj.
- Formüller `latex_source` alanında LaTeX olarak tutulur. EPUB'ta `$$...$$` olarak yazılır (okuyucunun MathJax desteğine bağlı). PDF'te şu an düz LaTeX kaynağı render edilir; KaTeX ön-rendering eklenmesi açık bir geliştirme noktası.
- Kod blokları çevrilmez (kural ile zorlanır).
- Her sayfanın yanıtı diske yazıldığı için yarıda kesintide aynı komut yeniden çalıştırıldığında yalnızca eksik sayfalar API'ya gider.
- `glossary.yaml` boş başlar; her sayfanın yeni terimleri otomatik olarak eklenir. İsterseniz baştan zorunlu terim çevirileri ekleyebilirsiniz.
- Eşzamanlı istek sayısı `config.yaml` içindeki `gemini.max_concurrent` ile ayarlanır. Rate limit hatalarında değeri düşür.
