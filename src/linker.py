"""
linker.py — Add backlinks between related articles and create concept overviews.

Usage:
    python linker.py
"""

import os
import re
import sys
from collections import defaultdict
from pathlib import Path

import anthropic
import click
import yaml
from dotenv import load_dotenv
from rich.console import Console
from rich.progress import track

load_dotenv()
console = Console()

WIKI_DIR = Path(__file__).parent.parent / "wiki"
CONCEPTS_DIR = WIKI_DIR / "concepts"
INDEX_PATH = WIKI_DIR / "_index.md"


def parse_frontmatter(path: Path) -> dict:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return {}
    match = re.match(r"^---\s*\n(.*?)\n---", text, re.DOTALL)
    if not match:
        return {}
    try:
        fm = yaml.safe_load(match.group(1))
        return fm if isinstance(fm, dict) else {}
    except yaml.YAMLError:
        return {}


def scan_articles() -> list[dict]:
    """Scan wiki/ directory for all articles (source of truth)."""
    articles = []
    for md_file in sorted(WIKI_DIR.rglob("*.md")):
        if md_file.name == "_index.md":
            continue
        fm = parse_frontmatter(md_file)
        rel_path = md_file.relative_to(WIKI_DIR.parent)
        tags = fm.get("tags", [])
        if isinstance(tags, str):
            tags = [t.strip() for t in tags.split(",") if t.strip()]
        articles.append(
            {
                "title": fm.get("title", md_file.stem),
                "summary": fm.get("summary", ""),
                "tags": tags,
                "path": str(rel_path),
            }
        )
    return articles


def find_related(article: dict, all_articles: list[dict], top_n: int = 5) -> list[dict]:
    """Find related articles by shared tags, falling back to title word overlap."""
    scores: dict[str, int] = defaultdict(int)
    my_tags = set(article["tags"])
    my_words = set(re.findall(r"\w+", article["title"].lower()))

    for other in all_articles:
        if other["path"] == article["path"]:
            continue
        shared_tags = my_tags & set(other["tags"])
        scores[other["path"]] += len(shared_tags) * 3

        other_words = set(re.findall(r"\w+", other["title"].lower()))
        shared_words = my_words & other_words - {"the", "a", "an", "of", "in", "and", "or"}
        scores[other["path"]] += len(shared_words)

    ranked = sorted(
        [a for a in all_articles if scores[a["path"]] > 0 and a["path"] != article["path"]],
        key=lambda a: scores[a["path"]],
        reverse=True,
    )
    return ranked[:top_n]


RELATED_SECTION_MARKER = "## Related Articles"


def slug_from_path(path_str: str) -> str:
    """Return the Obsidian wikilink slug (filename stem) from a file path."""
    return Path(path_str).stem


def append_related_section(article_path: Path, related: list[dict]):
    """Append or replace the Related Articles section using [[wikilinks]]."""
    text = article_path.read_text(encoding="utf-8", errors="replace")

    # Remove existing related section if present
    text = re.sub(
        rf"{re.escape(RELATED_SECTION_MARKER)}.*$",
        "",
        text,
        flags=re.DOTALL,
    ).rstrip()

    lines = [f"\n\n{RELATED_SECTION_MARKER}\n"]
    for r in related:
        slug = slug_from_path(r["path"])
        lines.append(f"- [[{slug}]] — {r['summary']}")

    text += "\n".join(lines) + "\n"
    article_path.write_text(text, encoding="utf-8")


def group_by_tag(articles: list[dict]) -> dict[str, list[dict]]:
    tag_map: dict[str, list[dict]] = defaultdict(list)
    for a in articles:
        for tag in a["tags"]:
            tag_map[tag].append(a)
    return tag_map


def generate_concept_overview(tag: str, articles: list[dict]) -> str:
    """Use LLM to generate a concept overview article for a tag cluster."""
    api_key = os.getenv("ANTHROPIC_API_KEY")
    if not api_key:
        raise EnvironmentError("ANTHROPIC_API_KEY not set.")

    client = anthropic.Anthropic(api_key=api_key)

    today = __import__('datetime').date.today().isoformat()
    article_list = "\n".join(
        f"- [[{slug_from_path(a['path'])}]] — {a['summary']}" for a in articles
    )
    prompt = (
        f"You are writing a concept overview article for a personal Obsidian wiki.\n"
        f"The concept/tag is: '{tag}'\n"
        f"The following articles in the wiki are tagged with this concept:\n\n"
        f"{article_list}\n\n"
        f"Write a brief (200-400 word) concept overview article that:\n"
        f"1. Defines the concept clearly\n"
        f"2. Explains why it matters\n"
        f"3. Notes key sub-topics or related ideas\n"
        f"4. Links back to the source articles using [[wikilink]] format\n\n"
        f"IMPORTANT: Use [[wikilink]] format for ALL internal links. Never use [text](path.md).\n\n"
        f"Use this exact format:\n\n"
        f"---\n"
        f"title: \"Concept Overview: {tag.replace('-', ' ').title()}\"\n"
        f"tags: [{tag}, concept-overview]\n"
        f"source: auto-generated\n"
        f"date_added: {today}\n"
        f"summary: \"Overview of the '{tag}' concept as it appears across the knowledge base.\"\n"
        f"---\n\n"
        f"# Concept Overview: {tag.replace('-', ' ').title()}\n\n"
        f"#{tag} #concept-overview\n\n"
        f"[your content here]\n\n"
        f"## Articles in This Cluster\n\n"
        f"{article_list}"
    )

    message = client.messages.create(
        model=os.getenv("ANTHROPIC_MODEL", "claude-sonnet-4-20250514"),
        max_tokens=1024,
        messages=[{"role": "user", "content": prompt}],
    )
    return message.content[0].text


def retrofit_inline_tags(article_path: Path, tags: list[str]):
    """Add inline #tags line after the first # heading if not already present."""
    if not tags:
        return
    text = article_path.read_text(encoding="utf-8", errors="replace")
    inline_tag_line = " ".join(f"#{t}" for t in tags)

    # Already has inline tags in body (after frontmatter)
    body = re.sub(r"^---.*?---\s*", "", text, flags=re.DOTALL)
    if re.search(r"#[\w-]+", body):
        return

    # Insert inline tags after the first # heading
    def insert_after_heading(m):
        return m.group(0) + f"\n\n{inline_tag_line}"

    new_text = re.sub(r"^(#\s+.+)$", insert_after_heading, text, count=1, flags=re.MULTILINE)
    if new_text != text:
        article_path.write_text(new_text, encoding="utf-8")


@click.command()
@click.option("--skip-concepts", is_flag=True, help="Skip generating concept overview articles.")
@click.option("--min-cluster", default=3, help="Min articles in a tag cluster to generate an overview.")
@click.option("--retrofit", is_flag=True, help="Retroactively add inline #tags to existing articles.")
def main(skip_concepts: bool, min_cluster: int, retrofit: bool):
    """Link related articles and generate concept overviews."""
    articles = scan_articles()
    if not articles:
        console.print("[yellow]No articles found in index.[/yellow]")
        return

    console.print(f"[dim]Found {len(articles)} articles. Computing links...[/dim]")

    # Step 0 (optional): Retrofit inline #tags to existing articles
    if retrofit:
        for article in track(articles, description="Retrofitting inline #tags..."):
            path = Path(article["path"])
            if not path.is_absolute():
                path = WIKI_DIR.parent / article["path"]
            if path.exists() and path.name != "_index.md":
                retrofit_inline_tags(path, article.get("tags", []))
        console.print("[green]Inline #tags retrofitted.[/green]")

    # Step 1: Add related sections to each article
    for article in track(articles, description="Linking articles..."):
        path = Path(article["path"])
        if not path.is_absolute():
            path = WIKI_DIR.parent / article["path"]
        if not path.exists():
            continue

        related = find_related(article, articles)
        if related:
            append_related_section(path, related)

    console.print("[green]Backlinks added.[/green]")

    # Step 2: Generate concept overview articles for large tag clusters
    if not skip_concepts:
        CONCEPTS_DIR.mkdir(exist_ok=True)
        tag_map = group_by_tag(articles)
        clusters = {tag: arts for tag, arts in tag_map.items() if len(arts) >= min_cluster}
        console.print(f"[dim]Generating concept overviews for {len(clusters)} tag clusters...[/dim]")

        for tag, cluster_articles in track(clusters.items(), description="Generating concepts..."):
            slug = tag.replace(" ", "-")
            out_path = CONCEPTS_DIR / f"{slug}.md"

            # Only regenerate if it doesn't exist or is older than articles
            if out_path.exists():
                continue

            try:
                content = generate_concept_overview(tag, cluster_articles)
                out_path.write_text(content, encoding="utf-8")
                console.print(f"  [green]Created concept:[/green] {out_path.name}")
            except Exception as e:
                console.print(f"  [yellow]Skipped concept '{tag}':[/yellow] {e}")

    console.print("[green]Done.[/green]")


if __name__ == "__main__":
    main()
