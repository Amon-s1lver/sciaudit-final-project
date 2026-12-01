"""Build the three full paper JSON files from the proceedings PDFs."""

import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.prepare_cub import paragraphs, prepare as prepare_cub

SOURCES = ROOT / "data/submission/paper_sources.jsonl"
OUTPUT = ROOT / "data/papers"
PAPER_IDS = ("5", "8", "26")
CAPTION = re.compile(r"(Table|Figure) \d+[.:]")
BLANK_LINE = re.compile(r"\n[ \t]*\n")
HELLASWAG_TABLE_HEADER = re.compile(r"^\s*Chinese +English +AVG\s*$", re.MULTILINE)


def load_sources(revision=None):
    if revision is None:
        text = SOURCES.read_text(encoding="utf-8-sig")
    else:
        if not re.fullmatch(r"[0-9a-fA-F]{7,40}", revision):
            raise ValueError("--source-revision must be a Git commit hash (7 to 40 hex characters)")
        try:
            text = subprocess.run(
                ["git", "show", f"{revision}:data/submission/paper_sources.jsonl"],
                cwd=ROOT, check=True, capture_output=True, encoding="utf-8",
            ).stdout
        except (OSError, subprocess.CalledProcessError):
            raise ValueError(f"cannot read paper sources from commit {revision}") from None
    sources = {}
    for line in text.splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        if not isinstance(row, dict) or row.get("paper_id") not in PAPER_IDS:
            raise ValueError("paper sources must identify papers 5, 8 and 26")
        if row["paper_id"] in sources:
            raise ValueError(f"duplicate paper source: {row['paper_id']}")
        sources[row["paper_id"]] = row
    if set(sources) != set(PAPER_IDS):
        raise ValueError("paper sources must include papers 5, 8 and 26")
    return sources


def verify_pdf(data, source):
    digest = hashlib.sha256(data).hexdigest()
    if digest != source["pdf_sha256"]:
        raise ValueError(f'paper {source["paper_id"]}: unexpected PDF SHA-256 {digest}')


def write_file(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with NamedTemporaryFile(dir=path.parent, delete=False) as file:
            temporary = Path(file.name)
            file.write(data)
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def get_pdf(source, pdf_dir):
    pdf = pdf_dir / f'{source["paper_id"]}.pdf'
    if pdf.exists():
        verify_pdf(pdf.read_bytes(), source)
    else:
        with urlopen(source["pdf_url"], timeout=60) as response:
            data = response.read()
        verify_pdf(data, source)
        write_file(pdf, data)
    return pdf


def main_tables(paper_id, page, content):
    if paper_id == "8" and page in (8, 9):
        label = f"Table {page - 6}"
        start = content.find(f"{label}. Evaluation Results")
        end = BLANK_LINE.search(content, start) if start >= 0 else None
        if end is None:
            raise ValueError(f"paper {paper_id}, page {page}: could not isolate {label}")
        return [(start, end.start(), label, "4.2 Quantitative Results")]

    if paper_id == "26" and page == 6:
        headers = list(HELLASWAG_TABLE_HEADER.finditer(content))
        caption = content.find("Table 4: Results")
        end = BLANK_LINE.search(content, caption) if caption >= 0 else None
        if len(headers) != 2 or end is None or headers[1].start() > caption:
            raise ValueError(f"paper {paper_id}, page {page}: could not isolate Tables 3 and 4")
        first, second = (header.start() for header in headers)
        if "Table 3: Results" not in content[first:second]:
            raise ValueError(f"paper {paper_id}, page {page}: missing Table 3 caption")
        section = "4.2 LLM Performance (RQ1)"
        return [(first, second, "Table 3", section), (second, end.start(), "Table 4", section)]

    return []


def page_fragments(paper_id, page, content):
    previous_end = 0
    for start, end, label, section in main_tables(paper_id, page, content):
        for paragraph in paragraphs(content[previous_end:start]):
            yield paragraph, {}
        yield content[start:end].strip("\n"), {"kind": "table", "label": label, "section": section}
        previous_end = end
    for paragraph in paragraphs(content[previous_end:]):
        yield paragraph, {}


def prepare_layout(pdf, source):
    text = subprocess.run(
        ["pdftotext", "-layout", "-enc", "UTF-8", str(pdf), "-"],
        check=True, capture_output=True, encoding="utf-8",
    ).stdout
    pages = text.rstrip("\f").split("\f")
    paper_id = source["paper_id"]
    if len(pages) != source["pdf_pages"]:
        raise ValueError(f'paper {paper_id}: expected {source["pdf_pages"]} pages, got {len(pages)}')

    blocks = []
    for page, content in enumerate(pages, 1):
        fragments = list(page_fragments(paper_id, page, content))
        if not fragments:
            raise ValueError(f"paper {paper_id}, page {page}: empty text layer")
        for number, (text, metadata) in enumerate(fragments, 1):
            block = {"bid": f"b{page:02d}{number:02d}", "kind": "text", "page": page, "text": text}
            match = CAPTION.match(text.lstrip())
            if match:
                block.update(kind="caption", label=match.group(0)[:-1])
            block.update(metadata)
            blocks.append(block)
    return {
        "paper_id": paper_id, "title": source["title"],
        "source": {"url": source["source"], "authors": source["authors"], "year": source["year"]},
        "blocks": blocks,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--paper", choices=PAPER_IDS, help="prepare just this paper (default: all)")
    parser.add_argument("--pdf-dir", type=Path, default=OUTPUT, help="directory for the source PDFs")
    parser.add_argument("--source-revision", help="read paper source settings from this Git commit")
    args = parser.parse_args()

    try:
        version = subprocess.run(
            ["pdftotext", "-v"], check=True, capture_output=True, encoding="utf-8",
        )
        match = re.search(r"pdftotext version (\S+)", version.stdout + version.stderr)
        if match is None:
            raise ValueError("could not identify pdftotext version")
        extractor = f"pdftotext {match.group(1)}"
        print(extractor)
        sources = load_sources(args.source_revision)
        if args.source_revision:
            print(f"Paper source revision: {args.source_revision}")
        for paper_id in (args.paper,) if args.paper else PAPER_IDS:
            source = sources[paper_id]
            if extractor != source["extractor"]:
                raise ValueError(f'paper {paper_id}: expected {source["extractor"]}, got {extractor}')
            pdf = get_pdf(source, args.pdf_dir)
            paper = prepare_cub(pdf) if paper_id == "5" else prepare_layout(pdf, source)
            destination = OUTPUT / f"{paper_id}.json"
            data = (json.dumps(paper, ensure_ascii=True, indent=2) + "\n").encode("ascii")
            write_file(destination, data)
            print(f'{destination.relative_to(ROOT)}: {source["pdf_pages"]} pages, {len(paper["blocks"])} blocks')
    except FileNotFoundError as error:
        print(f"Paper preparation failed: {error}. Check that pdftotext is on PATH.", file=sys.stderr)
        return 1
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        print(f"Paper preparation failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
