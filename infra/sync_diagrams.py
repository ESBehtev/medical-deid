"""Synchronize Mermaid sources with the documentation. No network required."""

import argparse
import re
from pathlib import Path

DOCS = Path(__file__).resolve().parents[1] / "docs"


def pages():
    design = DOCS / "ML_Design_Doc.md"
    content = design.read_text(encoding="utf-8")
    for path in sorted((DOCS / "diagrams").glob("*.mmd")):
        source = path.read_text(encoding="utf-8")
        diagram = "\n".join(
            line for line in source.splitlines() if not line.startswith("%%")
        ).strip()
        block = f"```mermaid\n{diagram}\n```"
        page = path.with_suffix(".md")
        updated, count = re.subn(
            r"```mermaid\n.*?\n```",
            lambda _: block,
            page.read_text(encoding="utf-8"),
            flags=re.DOTALL,
        )
        if count != 1:
            raise ValueError(f"Expected one Mermaid block in {page}")
        yield page, updated
        number = path.stem.split("-")[0]
        if number in {"01", "02", "03", "06"}:
            start, end = f"<!-- diagram:{number} -->", "<!-- /diagram -->"
            content, count = re.subn(
                re.escape(start) + r".*?" + re.escape(end),
                lambda _: f"{start}\n\n{block}\n\n{end}",
                content,
                flags=re.DOTALL,
            )
            if count != 1:
                raise ValueError(f"Missing or duplicate section {start}")
    yield design, content


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    for path, expected in pages():
        if expected != path.read_text(encoding="utf-8"):
            if args.check:
                raise SystemExit(f"Run make diagrams to update {path.name}")
            path.write_text(expected, encoding="utf-8")
            print(path.name)


if __name__ == "__main__":
    main()
