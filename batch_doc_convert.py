#!/usr/bin/env python3
"""Batch document converter for Google Drive File Stream paths.

Uses pandoc for DOCX/DOC/EPUB (handles cloud-streamed files properly)
and pymupdf for PDFs. Converts to clean markdown preserving directory structure.

Usage:
    python3 /tmp/batch_doc_convert_clean.py INPUT_DIR OUTPUT_DIR [--dry-run]
"""

import os
import sys
import subprocess
import re
import time
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed

SUPPORTED_EXTENSIONS = {'.docx', '.doc', '.pdf', '.xlsx', '.xls', '.pptx', '.epub'}
PANDOC_EXTENSIONS = {'.docx', '.doc', '.epub', '.pptx'}
PDF_EXTENSIONS = {'.pdf'}
SPREADSHEET_EXTENSIONS = {'.xlsx', '.xls'}


def sanitize_filename(name):
    """Remove emoji and special chars from filename for output path."""
    # Keep alphanumeric, spaces, hyphens, underscores, dots
    clean = re.sub(r'[^\w\s\-.]', '', name)
    clean = re.sub(r'\s+', ' ', clean).strip()
    return clean if clean else 'unnamed'


def clean_markdown(text):
    """Clean up pandoc markdown output."""
    # Remove excessive blank lines
    text = re.sub(r'\n{4,}', '\n\n\n', text)
    # Remove trailing whitespace per line
    text = '\n'.join(line.rstrip() for line in text.split('\n'))
    return text.strip() + '\n'


def convert_with_pandoc(input_path, output_path):
    """Convert using pandoc (handles Google Drive streaming)."""
    try:
        result = subprocess.run(
            ['pandoc', str(input_path), '-t', 'markdown', '--wrap=none',
             '--extract-media=' + str(output_path.parent / 'media')],
            capture_output=True, text=True, timeout=120
        )
        if result.returncode != 0:
            return False, f"pandoc error: {result.stderr[:200]}"
        
        md_content = clean_markdown(result.stdout)
        if len(md_content.strip()) < 10:
            return False, "empty output"
        
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(md_content, encoding='utf-8')
        return True, f"{len(md_content)} chars"
    except subprocess.TimeoutExpired:
        return False, "timeout (120s)"
    except Exception as e:
        return False, str(e)[:200]


def _is_footer(text, footer_patterns=None):
    """Check if text is a common footer/watermark."""
    lower = text.lower().strip()
    defaults = ['educational presentation', 'all rights reserved', 'confidential']
    patterns = defaults + (footer_patterns or [])
    return any(p in lower for p in patterns)


def _is_stat_value(text):
    """Detect standalone stat values like '94%', '$23.9B', '30-200%'."""
    return bool(re.match(r'^[\$€£]?\d[\d,.\-]+[%BMKx]?$', text.strip()))


def convert_pdf(input_path, output_path):
    """Convert PDF using pymupdf with smart markdown inference.

    Detects headings by font size/weight, joins continuation lines,
    formats stats as bold, and strips footer watermarks.
    """
    try:
        import fitz  # pymupdf
        doc = fitz.open(str(input_path))
        pages_md = []

        for page_num, page in enumerate(doc, 1):
            blocks = page.get_text('dict', flags=fitz.TEXT_PRESERVE_WHITESPACE)['blocks']
            page_parts = []
            current_paragraph = []
            last_size = 0
            last_bold = False

            for block in blocks:
                if block['type'] != 0:  # skip images
                    continue
                for line in block['lines']:
                    spans = line['spans']
                    if not spans:
                        continue

                    text = ''.join(s['text'] for s in spans).strip()
                    if not text or _is_footer(text):
                        continue

                    avg_size = sum(s['size'] for s in spans) / len(spans)
                    is_bold = any(
                        'bold' in s['font'].lower() or 'black' in s['font'].lower()
                        for s in spans
                    )

                    if _is_stat_value(text):
                        if current_paragraph:
                            page_parts.append(' '.join(current_paragraph))
                            current_paragraph = []
                        page_parts.append(f'**{text}**')
                    elif avg_size >= 22:
                        if current_paragraph:
                            page_parts.append(' '.join(current_paragraph))
                            current_paragraph = []
                        page_parts.append(f'# {text}')
                    elif avg_size >= 16 and is_bold:
                        if current_paragraph:
                            page_parts.append(' '.join(current_paragraph))
                            current_paragraph = []
                        page_parts.append(f'## {text}')
                    elif avg_size >= 12 and is_bold and len(text) < 60:
                        if current_paragraph:
                            page_parts.append(' '.join(current_paragraph))
                            current_paragraph = []
                        page_parts.append(f'### {text}')
                    else:
                        # Join continuation lines (same font size, not after bold)
                        if current_paragraph and abs(avg_size - last_size) < 1 and not last_bold:
                            current_paragraph.append(text)
                        else:
                            if current_paragraph:
                                page_parts.append(' '.join(current_paragraph))
                            current_paragraph = [text]

                    last_size = avg_size
                    last_bold = is_bold

            if current_paragraph:
                page_parts.append(' '.join(current_paragraph))

            if page_parts:
                content = '\n\n'.join(page_parts)
                pages_md.append(f'<!-- Page {page_num} -->\n\n{content}')

        doc.close()

        if not pages_md:
            return False, "no text extracted"

        md_content = '\n\n---\n\n'.join(pages_md) + '\n'
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(md_content, encoding='utf-8')
        return True, f"{len(md_content)} chars, {len(pages_md)} pages"
    except Exception as e:
        return False, str(e)[:200]


def convert_spreadsheet(input_path, output_path):
    """Convert spreadsheet to markdown table using pandoc."""
    try:
        result = subprocess.run(
            ['pandoc', str(input_path), '-t', 'markdown', '--wrap=none'],
            capture_output=True, text=True, timeout=120
        )
        if result.returncode != 0:
            return False, f"pandoc error: {result.stderr[:200]}"
        
        md_content = clean_markdown(result.stdout)
        if len(md_content.strip()) < 5:
            return False, "empty output"
        
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(md_content, encoding='utf-8')
        return True, f"{len(md_content)} chars"
    except Exception as e:
        return False, str(e)[:200]


def discover_files(input_dir):
    """Walk directory tree and find convertible files."""
    files = []
    for root, dirs, filenames in os.walk(input_dir):
        # Skip hidden dirs and __pycache__
        dirs[:] = [d for d in dirs if not d.startswith('.') and d != '__pycache__']
        for fname in filenames:
            ext = os.path.splitext(fname)[1].lower()
            if ext in SUPPORTED_EXTENSIONS:
                files.append(os.path.join(root, fname))
    return sorted(files)


def compute_output_path(input_file, input_dir, output_dir):
    """Compute output .md path preserving directory structure."""
    rel = os.path.relpath(input_file, input_dir)
    # Sanitize each path component
    parts = Path(rel).parts
    clean_parts = [sanitize_filename(p) for p in parts]
    # Change extension to .md
    clean_parts[-1] = os.path.splitext(clean_parts[-1])[0] + '.md'
    return Path(output_dir) / os.path.join(*clean_parts)


def convert_file(input_file, output_path, force=False):
    """Route to appropriate converter."""
    ext = os.path.splitext(input_file)[1].lower()

    if not force and output_path.exists() and output_path.stat().st_size > 50:
        return 'skip', 'already exists'
    
    if ext in PANDOC_EXTENSIONS:
        return convert_with_pandoc(input_file, output_path)
    elif ext in PDF_EXTENSIONS:
        return convert_pdf(input_file, output_path)
    elif ext in SPREADSHEET_EXTENSIONS:
        return convert_spreadsheet(input_file, output_path)
    else:
        return False, f"unsupported: {ext}"


def main():
    if len(sys.argv) < 3:
        print("Usage: python3 /tmp/batch_doc_convert_clean.py INPUT_DIR OUTPUT_DIR [--dry-run]")
        sys.exit(1)
    
    input_dir = sys.argv[1]
    output_dir = sys.argv[2]
    dry_run = '--dry-run' in sys.argv
    force = '--force' in sys.argv
    only_pdf = '--only-pdf' in sys.argv

    print(f"Input:  {input_dir}")
    print(f"Output: {output_dir}")
    flags = []
    if dry_run: flags.append('DRY RUN')
    if force: flags.append('FORCE')
    if only_pdf: flags.append('PDF ONLY')
    print(f"Mode:   {', '.join(flags) if flags else 'CONVERT'}")
    print()
    
    print("Discovering files...")
    files = discover_files(input_dir)
    if only_pdf:
        files = [f for f in files if os.path.splitext(f)[1].lower() in PDF_EXTENSIONS]
    print(f"Found {len(files)} convertible files")
    
    # Count by type
    by_ext = {}
    for f in files:
        ext = os.path.splitext(f)[1].lower()
        by_ext[ext] = by_ext.get(ext, 0) + 1
    for ext, count in sorted(by_ext.items()):
        print(f"  {ext}: {count}")
    print()
    
    if dry_run:
        for f in files:
            out = compute_output_path(f, input_dir, output_dir)
            print(f"  {os.path.basename(f)} -> {out}")
        return
    
    os.makedirs(output_dir, exist_ok=True)
    
    ok = 0
    fail = 0
    skip = 0
    errors = []
    
    for i, input_file in enumerate(files, 1):
        output_path = compute_output_path(input_file, input_dir, output_dir)
        basename = os.path.basename(input_file)
        
        print(f"[{i}/{len(files)}] {basename[:60]}...", end=' ', flush=True)
        
        status, detail = convert_file(input_file, output_path, force=force)
        
        if status == 'skip':
            print(f"SKIP ({detail})")
            skip += 1
        elif status:
            print(f"OK ({detail})")
            ok += 1
        else:
            print(f"FAIL ({detail})")
            fail += 1
            errors.append((basename, detail))
    
    print()
    print(f"Results: {ok} converted, {skip} skipped, {fail} failed out of {len(files)} total")
    
    if errors:
        print("\nFailed files:")
        for name, err in errors:
            print(f"  {name}: {err}")


if __name__ == '__main__':
    main()
