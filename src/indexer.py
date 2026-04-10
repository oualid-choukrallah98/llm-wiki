"""
indexer.py — Maintain wiki/_index.md.

Usage:
    python indexer.py              # full rebuild
    python indexer.py --add <path> # add/update a single article
"""

import re
import sys
from datetime import date
from pathlib import Path

import click
import yaml
from rich.console import Console

console = Console()

WIKI_DIR = Path(__file__).parent.parent / "wiki"
INDEX_PATH = WIKI_DIR / "_index.md"

CONCEPTS_DIR_NAME = "concepts"


def parse_article_frontmatter(path: Path) -> dict:
    """Return frontmatter dict from a wiki .md file, with fallbacks."""
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return {}

    match = re.match(r"^---\s*\n(.*?)\n---", text, re.DOTALL)
    if not match:
        # No frontmatter — derive basic info from content
        title_match = re.search(r"^#\s+(.+)$", text, re.MULTILINE)
        return {
            "title": title_match.group(1).strip() if title_match else path.stem,
            "tags": [],
            "summary": "",
            "source": "",
        }

    try:
        fm = yaml.safe_load(match.group(1))
        if not isinstance(fm, dict):
            fm = {}
    except yaml.YAMLError:
        fm = {}

    # Ensure defaults
    fm.setdefault("title", path.stem)
    fm.setdefault("tags", [])
    fm.setdefault("summary", "")
    fm.setdefault("source", "")
    return fm


def scan_wiki_articles() -> list[dict]:
    """Scan wiki/ (excluding _index.md) and return list of article metadata."""
    articles = []
    for md_file in sorted(WIKI_DIR.rglob("*.md")):
        if md_file.name == "_index.md":
            continue
        fm = parse_article_frontmatter(md_file)
        rel_path = md_file.relative_to(WIKI_DIR.parent)
        articles.append(
            {
                "title": fm.get("title", md_file.stem),
                "summary": fm.get("summary", ""),
                "tags": fm.get("tags", []),
                "date_added": fm.get("date_added", ""),
                "path": str(rel_path),
                "abs_path": md_file,
                "is_concept": CONCEPTS_DIR_NAME in md_file.parts,
            }
        )
    return articles


def format_tags(tags) -> str:
    if not tags:
        return ""
    if isinstance(tags, str):
        return tags
    return ", ".join(str(t) for t in tags)


def escape_pipe(s: str) -> str:
    return str(s).replace("|", "\\|")


def build_index_content(articles: list[dict]) -> str:
    today = date.today().isoformat()

    regular = [a for a in articles if not a.get("is_concept")]
    concepts = [a for a in articles if a.get("is_concept")]

    # Recent: sort by date_added descending, take top 10
    dated = sorted(
        [a for a in regular if a.get("date_added")],
        key=lambda a: a["date_added"],
        reverse=True,
    )
    recent = dated[:10]

    lines = [
        "---",
        "title: Knowledge Base",
        f"date_updated: {today}",
        "---",
        "",
        "# Knowledge Base",
        "",
        f"> {len(regular)} articles · {len(concepts)} concept overviews · last updated {today}",
        "",
    ]

    # Recent section
    if recent:
        lines += ["## Recent", ""]
        for a in recent:
            slug = Path(a["path"]).stem
            lines.append(f"- [[{slug}]] — {a['summary']}")
        lines.append("")

    # All articles section
    lines += ["## All Articles", ""]
    for a in sorted(regular, key=lambda x: x["title"].lower()):
        slug = Path(a["path"]).stem
        tag_str = "  `" + "` `".join(format_tags(a["tags"]).split(", ")) + "`" if a.get("tags") else ""
        lines.append(f"- [[{slug}]]{tag_str}")
    lines.append("")

    # Concepts section
    if concepts:
        lines += ["## Concepts", ""]
        for a in sorted(concepts, key=lambda x: x["title"].lower()):
            slug = Path(a["path"]).stem
            lines.append(f"- [[{slug}]] — {a['summary']}")
        lines.append("")

    lines.append(f"_Total: {len(articles)} articles ({len(regular)} notes, {len(concepts)} concepts)_")
    lines.append("")

    return "\n".join(lines)


@click.command()
@click.option("--add", "add_path", default=None, help="Ignored — kept for backwards compatibility. Always does full rebuild.")
def main(add_path: str | None):
    """Rebuild wiki/_index.md as an Obsidian home page."""
    articles = scan_wiki_articles()
    INDEX_PATH.write_text(build_index_content(articles), encoding="utf-8")
    regular = [a for a in articles if not a.get("is_concept")]
    concepts = [a for a in articles if a.get("is_concept")]
    console.print(
        f"[green]Index rebuilt:[/green] {len(regular)} articles, "
        f"{len(concepts)} concepts → {INDEX_PATH}"
    )


if __name__ == "__main__":
    main()
