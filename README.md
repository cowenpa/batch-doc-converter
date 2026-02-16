# Batch Document Converter

Batch convert documents (DOCX, DOC, PDF, XLSX, XLS, PPTX, EPUB) to clean Markdown, preserving directory structure.

Built to handle **Google Drive File Stream** paths with emoji characters and cloud-streamed placeholders that break most Python document libraries.

## How It Works

- **DOCX/DOC/EPUB/PPTX** - Uses [pandoc](https://pandoc.org/) which handles cloud-streamed files properly
- **PDF** - Uses [PyMuPDF](https://pymupdf.readthedocs.io/) for text extraction with page markers
- **XLSX/XLS** - Uses pandoc to convert spreadsheets to markdown tables
- **Skip-if-done** - Won't re-convert files that already have output

## Requirements

- Python 3.8+
- [pandoc](https://pandoc.org/installing.html) (for DOCX/DOC/EPUB/PPTX/XLSX)
- [PyMuPDF](https://pypi.org/project/PyMuPDF/) (for PDF)

```bash
# macOS
brew install pandoc
pip install pymupdf

# Ubuntu/Debian
sudo apt install pandoc
pip install pymupdf
```

## Usage

```bash
# Dry run - see what would be converted
python3 batch_doc_convert.py INPUT_DIR OUTPUT_DIR --dry-run

# Convert all documents
python3 batch_doc_convert.py INPUT_DIR OUTPUT_DIR
```

### Example

```bash
# Convert a Google Drive folder
python3 batch_doc_convert.py \
  "/Users/me/Library/CloudStorage/GoogleDrive/My Drive/Documents" \
  "./output_markdown"
```

## Features

- Sanitizes filenames (removes emoji, special characters)
- Preserves directory hierarchy in output
- Cleans up pandoc output (excess blank lines, trailing whitespace)
- Extracts embedded media from DOCX files
- Page markers in PDF output (`<!-- Page N -->`)
- Progress reporting with pass/fail summary

## License

MIT
