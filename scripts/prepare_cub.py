"""Build the full local paper JSON for CUB from its ACL proceedings PDF."""

import argparse
import hashlib
import json
import re
import subprocess
from pathlib import Path

PDF_SHA256 = "29d83c59a1fa6d2ca9ceb9068f6dc282207d768f649f64b827b2f589c4c20c1f"
SOURCE = "https://aclanthology.org/2026.acl-long.1151/"
TITLE = "CUB: Benchmarking Context Utilisation Techniques for Language Models"
AUTHORS = [
    "Lovisa Hagstr\u00f6m", "Youna Kim", "Haeun Yu", "Sang-goo Lee",
    "Richard Johansson", "Hyunsoo Cho", "Isabelle Augenstein",
]
HEADING = re.compile(r"^(?:[1-7](?:\.\d+)? +\S|[A-I](?:\.\d+)? {2,}\S)")
CAPTION = re.compile(r"^(?:Table|Figure) \d+:")
KEY_TABLE_PAGES = {
    (8, "left"): ("Table 3", "6.3 Trade-off Analysis via Pareto Frontiers"),
    (8, "right"): ("Table 4", "6.4 Impact of Model and Input Features"),
    (9, "left"): ("Table 5", "6.4 Impact of Model and Input Features"),
}


def extract(pdf, *options):
    return subprocess.run(
        ["pdftotext", "-layout", *options, str(pdf), "-"],
        check=True, capture_output=True, encoding="utf-8",
    ).stdout


def page_parts(pdf, pages):
    for number, content in enumerate(pages, 1):
        if number in (7, 8, 9):
            for column, x, width in (("left", 0, 298), ("right", 298, 298)):
                text = extract(pdf, "-f", str(number), "-l", str(number),
                               "-x", str(x), "-y", "0", "-W", str(width), "-H", "780")
                yield number, column, text
        else:
            footer = str(25100 + number)
            lines = [line for line in content.splitlines() if line.strip() != footer]
            yield number, "full", "\n".join(lines)


def paragraphs(content):
    for text in re.split(r"\n[ \t]*\n+", content.strip("\n\f")):
        if text.strip():
            yield text.rstrip()


def prepare(pdf):
    if hashlib.sha256(pdf.read_bytes()).hexdigest() != PDF_SHA256:
        raise ValueError("use the ACL 2026 proceedings PDF linked in the paper instructions")

    pages = extract(pdf).rstrip("\f").split("\f")
    if len(pages) != 33:
        raise ValueError(f"expected 33 PDF pages, got {len(pages)}")

    blocks = []
    section = "Front matter"

    def add(number, kind, text, label=None, section_override=None):
        suffix = 1 + sum(block["page"] == number for block in blocks)
        block = {
            "bid": f"b{number:02d}{suffix:02d}",
            "kind": kind, "section": section_override or section,
            "page": number, "text": text,
        }
        if label:
            block["label"] = label
        blocks.append(block)

    for number, column, content in page_parts(pdf, pages):
        if (number, column) in KEY_TABLE_PAGES:
            label, table_section = KEY_TABLE_PAGES[number, column]
            rows, separator, after = content.partition(label + ":")
            if not separator:
                raise ValueError(f"missing caption {label} on PDF page {number}")
            caption, _, content = after.lstrip().partition("\n\n")
            table = f"{label}: {caption.rstrip()}\n\n{rows.strip(chr(10))}"
            add(number, "table", table, label, table_section)

        for text in paragraphs(content):
            first = text.splitlines()[0].strip()
            if first == "Abstract" or HEADING.match(first):
                section = first
            match = CAPTION.match(first)
            kind = "caption" if match else "text"
            label = match.group(0)[:-1] if match else None
            add(number, kind, text, label)

    if {block["page"] for block in blocks} != set(range(1, 34)):
        raise ValueError("document conversion omitted a page")
    return {
        "paper_id": "5", "title": TITLE,
        "source": {"url": SOURCE, "doi": "10.18653/v1/2026.acl-long.1151",
                   "authors": AUTHORS, "year": 2026},
        "blocks": blocks,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", type=Path)
    parser.add_argument("--output", type=Path, default=Path("data/papers/5.json"))
    args = parser.parse_args()
    paper = prepare(args.pdf)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(paper, ensure_ascii=True, indent=2) + "\n", encoding="utf-8")
    print(f"{len(paper['blocks'])} blocks, 33 PDF pages -> {args.output}")


if __name__ == "__main__":
    main()
