"""
search.py — Keyword + tag search over the wiki.

Usage:
    python search.py "my query"
    python search.py "python" --tag machine-learning
    python search.py "query" --json
"""

import json
import re
import sys
from pathlib import Path

import click
from rich.console import Console
from rich.table import Table

console = Console()

WIKI_DIR = Path(__file__).parent.parent / "wiki"
INDEX_PATH = WIKI_DIR / "_index.md"


def _parse_fm(text: str) -> dict:
    import yaml
    match = re.match(r"^---\s*\n(.*?)\n---", text, re.DOTALL)
    if not match:
        return {}
    try:
        fm = yaml.safe_load(match.group(1))
        return fm if isinstance(fm, dict) else {}
    except Exception:
        return {}


def parse_index() -> list[dict]:
    if not WIKI_DIR.exists():
        return []
    articles = []
    for md_file in sorted(WIKI_DIR.rglob("*.md")):
        if md_file.name == "_index.md":
            continue
        try:
            text = md_file.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        fm = _parse_fm(text)
        tags = fm.get("tags", [])
        if isinstance(tags, str):
            tags = [t.strip() for t in tags.split(",") if t.strip()]
        rel_path = md_file.relative_to(WIKI_DIR.parent)
        articles.append(
            {
                "title": fm.get("title", md_file.stem),
                "summary": fm.get("summary", ""),
                "tags": tags,
                "path": str(rel_path),
            }
        )
    return articles


def score_article(article: dict, query_terms: list[str], tag_filter: str | None) -> float:
    score = 0.0
    title_lower = article["title"].lower()
    summary_lower = article["summary"].lower()
    tags_lower = [t.lower() for t in article["tags"]]

    # Tag filter (hard requirement)
    if tag_filter and tag_filter.lower() not in tags_lower:
        return 0.0

    for term in query_terms:
        t = term.lower()
        # Title match: high weight
        if t in title_lower:
            score += 10.0
            if title_lower.startswith(t):
                score += 5.0
        # Summary match: medium weight
        if t in summary_lower:
            score += 5.0
        # Tag match: medium weight
        if any(t in tag for tag in tags_lower):
            score += 4.0

    # Full content search for non-zero candidates
    if score > 0:
        path = Path(article["path"])
        if not path.is_absolute():
            path = WIKI_DIR.parent / article["path"]
        if path.exists():
            try:
                content = path.read_text(encoding="utf-8", errors="replace").lower()
                for term in query_terms:
                    count = content.count(term.lower())
                    score += min(count * 0.5, 5.0)  # cap content boost
            except OSError:
                pass

    return score


@click.command()
@click.argument("query")
@click.option("--tag", default=None, help="Filter results by tag.")
@click.option("--top", default=10, help="Number of results to return.")
@click.option("--json", "as_json", is_flag=True, help="Output results as JSON (for agent use).")
def main(query: str, tag: str | None, top: int, as_json: bool):
    """Search the wiki for QUERY."""
    articles = parse_index()
    if not articles:
        if as_json:
            print(json.dumps({"results": [], "error": "No index found."}))
        else:
            console.print("[yellow]No index found. Run indexer.py first.[/yellow]")
        sys.exit(0)

    query_terms = re.findall(r"\w+", query)
    if not query_terms:
        console.print("[red]Empty query.[/red]")
        sys.exit(1)

    scored = []
    for article in articles:
        score = score_article(article, query_terms, tag)
        if score > 0:
            scored.append({**article, "score": round(score, 2)})

    scored.sort(key=lambda a: a["score"], reverse=True)
    results = scored[:top]

    if as_json:
        print(json.dumps({"results": results, "total": len(scored)}))
        return

    if not results:
        console.print(f"[yellow]No results for:[/yellow] {query}")
        return

    table = Table(title=f'Search: "{query}"', show_lines=True)
    table.add_column("Score", style="dim", width=6)
    table.add_column("Title", style="bold")
    table.add_column("Summary")
    table.add_column("Tags", style="cyan")
    table.add_column("File", style="dim")

    for r in results:
        table.add_row(
            str(r["score"]),
            r["title"],
            r["summary"][:80] + ("…" if len(r["summary"]) > 80 else ""),
            ", ".join(r["tags"][:4]),
            r["path"],
        )

    console.print(table)
    console.print(f"[dim]{len(scored)} total matches, showing top {len(results)}.[/dim]")


if __name__ == "__main__":
    main()
