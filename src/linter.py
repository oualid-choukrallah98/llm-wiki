"""
linter.py — Wiki health checks and consistency reports.

Usage:
    python linter.py
    python linter.py --verbose
"""

import re
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path

import click
import yaml
from rich.console import Console
from rich.table import Table

console = Console()

WIKI_DIR = Path(__file__).parent.parent / "wiki"
OUTPUTS_DIR = Path(__file__).parent.parent / "outputs"
INDEX_PATH = WIKI_DIR / "_index.md"

MIN_WORD_COUNT = 100


def _parse_frontmatter(text: str) -> dict:
    match = re.match(r"^---\s*\n(.*?)\n---", text, re.DOTALL)
    if not match:
        return {}
    try:
        fm = yaml.safe_load(match.group(1))
        return fm if isinstance(fm, dict) else {}
    except yaml.YAMLError:
        return {}


def parse_index() -> list[dict]:
    """Scan wiki/ directory for all articles."""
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
        fm = _parse_frontmatter(text)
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


def parse_frontmatter(text: str) -> dict:
    return _parse_frontmatter(text)


def extract_links(text: str) -> list[str]:
    """Extract markdown link targets from article text."""
    return re.findall(r"\[.*?\]\(([^)]+)\)", text)


def extract_wikilinks(text: str) -> list[str]:
    """Extract [[wikilink]] slugs from article text."""
    return re.findall(r"\[\[([^\]|]+)(?:\|[^\]]*)?\]\]", text)


def body_text(text: str) -> str:
    """Return article body with frontmatter stripped."""
    return re.sub(r"^---.*?---\s*", "", text, flags=re.DOTALL)


def word_count(text: str) -> int:
    # Strip frontmatter first
    text = re.sub(r"^---.*?---\s*", "", text, flags=re.DOTALL)
    return len(re.findall(r"\w+", text))


def collect_article_data(articles: list[dict]) -> list[dict]:
    """Load full data for each article."""
    enriched = []
    for a in articles:
        path = Path(a["path"])
        if not path.is_absolute():
            path = WIKI_DIR.parent / a["path"]

        record = {**a, "abs_path": path, "exists": path.exists()}
        if path.exists():
            text = path.read_text(encoding="utf-8", errors="replace")
            record["text"] = text
            record["fm"] = parse_frontmatter(text)
            record["word_count"] = word_count(text)
            record["links"] = extract_links(text)
            record["wikilinks"] = extract_wikilinks(text)
            record["body"] = body_text(text)
        else:
            record["text"] = ""
            record["fm"] = {}
            record["word_count"] = 0
            record["links"] = []
            record["wikilinks"] = []
            record["body"] = ""
        enriched.append(record)
    return enriched


def find_broken_links(articles: list[dict]) -> list[dict]:
    known_files = {a["abs_path"].name for a in articles if a["exists"]}
    issues = []
    for a in articles:
        for link in a["links"]:
            # Only check relative .md links
            if link.startswith("http") or not link.endswith(".md"):
                continue
            target = Path(link).name
            if target not in known_files:
                issues.append(
                    {"article": a["title"], "path": a["path"], "broken_link": link}
                )
    return issues


def find_no_tags(articles: list[dict]) -> list[dict]:
    return [a for a in articles if not a.get("tags") and not a["fm"].get("tags")]


def find_thin_articles(articles: list[dict]) -> list[dict]:
    return [a for a in articles if a["word_count"] < MIN_WORD_COUNT and a["exists"]]


def find_orphans(articles: list[dict]) -> list[dict]:
    """Articles that no other article links to (checks both markdown links and [[wikilinks]])."""
    linked_to: set[str] = set()
    for a in articles:
        for link in a["links"]:
            linked_to.add(Path(link).name)
        for wl in a.get("wikilinks", []):
            linked_to.add(wl.strip())           # slug form
            linked_to.add(wl.strip() + ".md")   # filename form

    orphans = []
    for a in articles:
        if not a.get("abs_path"):
            continue
        fname = a["abs_path"].name
        stem = a["abs_path"].stem
        if "_index" in fname:
            continue
        if fname not in linked_to and stem not in linked_to:
            orphans.append(a)
    return orphans


# ── Obsidian-specific checks ──────────────────────────────────────────────────

def find_no_wikilinks(articles: list[dict]) -> list[dict]:
    """Articles with zero [[wikilinks]] — isolated in graph view."""
    return [a for a in articles if a["exists"] and len(a.get("wikilinks", [])) == 0]


def find_no_inline_tags(articles: list[dict]) -> list[dict]:
    """Articles with no #tags in body (Obsidian reads these for tag pane)."""
    issues = []
    for a in articles:
        if not a["exists"]:
            continue
        if not re.search(r"#[\w-]+", a.get("body", "")):
            issues.append(a)
    return issues


def find_broken_wikilinks(articles: list[dict]) -> list[dict]:
    """[[wikilinks]] that point to articles that don't exist."""
    known_slugs = {a["abs_path"].stem for a in articles if a["exists"]}
    issues = []
    for a in articles:
        for wl in a.get("wikilinks", []):
            slug = wl.strip()
            if slug not in known_slugs:
                issues.append({"article": a["title"], "path": a["path"], "broken_wikilink": slug})
    return issues


def find_not_in_index(articles: list[dict]) -> list[dict]:
    """Wiki articles that exist on disk but are missing from _index.md."""
    indexed_paths = {a["path"] for a in articles}
    missing = []
    for md_file in WIKI_DIR.rglob("*.md"):
        if md_file.name == "_index.md":
            continue
        rel = str(md_file.relative_to(WIKI_DIR.parent))
        if rel not in indexed_paths:
            missing.append({"title": md_file.stem, "path": rel})
    return missing


def find_missing_frontmatter(articles: list[dict]) -> list[dict]:
    required = {"title", "tags", "source", "date_added", "summary"}
    issues = []
    for a in articles:
        missing = required - set(a["fm"].keys())
        if missing:
            issues.append({**a, "missing_fields": missing})
    return issues


def find_duplicate_candidates(articles: list[dict]) -> list[tuple]:
    """Find pairs of articles with highly similar titles."""
    from difflib import SequenceMatcher

    pairs = []
    for i, a in enumerate(articles):
        for b in articles[i + 1 :]:
            ratio = SequenceMatcher(
                None, a["title"].lower(), b["title"].lower()
            ).ratio()
            if ratio > 0.75:
                pairs.append((a, b, ratio))
    return pairs


def find_concept_gaps(articles: list[dict]) -> list[str]:
    """Concepts mentioned frequently but with no dedicated article."""
    tag_counts: dict[str, int] = defaultdict(int)
    for a in articles:
        for tag in a.get("tags", []):
            tag_counts[tag] += 1

    existing_concept_names = {
        re.sub(r"concept-?overview-?", "", a["title"].lower().replace(" ", "-"))
        for a in articles
        if "concept" in a.get("path", "")
    }

    gaps = []
    for tag, count in sorted(tag_counts.items(), key=lambda x: -x[1]):
        if count >= 3 and tag not in existing_concept_names and tag != "concept-overview":
            gaps.append(f"{tag} ({count} articles)")
    return gaps[:10]


def build_report(
    articles: list[dict],
    broken_links: list[dict],
    no_tags: list[dict],
    thin: list[dict],
    orphans: list[dict],
    missing_fm: list[dict],
    duplicates: list[tuple],
    concept_gaps: list[str],
    no_wikilinks: list[dict] = [],
    no_inline_tags: list[dict] = [],
    broken_wikilinks: list[dict] = [],
    not_in_index: list[dict] = [],
) -> str:
    today = date.today().isoformat()
    lines = [
        f"---",
        f"title: Wiki Health Report — {today}",
        f"date: {today}",
        f"type: linter-report",
        f"---",
        f"",
        f"# Wiki Health Report — {today}",
        f"",
        f"**Total articles scanned:** {len(articles)}",
        f"",
    ]

    def section(title: str, items: list, formatter):
        lines.append(f"## {title} ({len(items)})")
        lines.append("")
        if not items:
            lines.append("_None — all good!_")
        else:
            for item in items:
                lines.append(formatter(item))
        lines.append("")

    section(
        "Broken Internal Links",
        broken_links,
        lambda x: f"- **{x['article']}** (`{x['path']}`): broken link → `{x['broken_link']}`",
    )

    section(
        "Articles Without Tags",
        no_tags,
        lambda x: f"- [{x['title']}]({x['path']})",
    )

    section(
        f"Thin Articles (< {MIN_WORD_COUNT} words)",
        thin,
        lambda x: f"- [{x['title']}]({x['path']}) — {x['word_count']} words",
    )

    section(
        "Orphan Articles (not linked from anywhere)",
        orphans,
        lambda x: f"- [{x['title']}]({x['path']})",
    )

    section(
        "Missing Frontmatter Fields",
        missing_fm,
        lambda x: f"- [{x['title']}]({x['path']}): missing {', '.join(sorted(x['missing_fields']))}",
    )

    if duplicates:
        lines.append(f"## Potential Duplicates ({len(duplicates)})")
        lines.append("")
        for a, b, ratio in duplicates:
            lines.append(f"- **{a['title']}** ↔ **{b['title']}** (similarity: {ratio:.0%})")
        lines.append("")
    else:
        lines.append("## Potential Duplicates (0)")
        lines.append("")
        lines.append("_None found._")
        lines.append("")

    if concept_gaps:
        lines.append(f"## Suggested New Articles (concept gaps)")
        lines.append("")
        lines.append("These tags appear frequently but have no concept overview article:")
        lines.append("")
        for gap in concept_gaps:
            lines.append(f"- {gap}")
        lines.append("")

    # Obsidian health section
    lines += [
        "---",
        "",
        "## Obsidian Health",
        "",
    ]

    section(
        "No [[Wikilinks]] (invisible in graph view)",
        no_wikilinks,
        lambda x: f"- [[{Path(x['path']).stem}]]",
    )

    section(
        "No Inline #Tags (missing from Obsidian tag pane)",
        no_inline_tags,
        lambda x: f"- [[{Path(x['path']).stem}]]",
    )

    section(
        "Broken [[Wikilinks]]",
        broken_wikilinks,
        lambda x: f"- **{x['article']}**: `[[{x['broken_wikilink']}]]` not found",
    )

    section(
        "Articles Not in Index",
        not_in_index,
        lambda x: f"- `{x['path']}` — run `indexer.py` to fix",
    )

    return "\n".join(lines)


@click.command()
@click.option("--verbose", is_flag=True)
def main(verbose: bool):
    """Lint the wiki and produce a health report."""
    articles_index = parse_index()
    if not articles_index:
        console.print("[yellow]No articles in index. Run indexer.py first.[/yellow]")
        sys.exit(0)

    console.print(f"[dim]Scanning {len(articles_index)} articles...[/dim]")
    articles = collect_article_data(articles_index)

    broken_links = find_broken_links(articles)
    no_tags = find_no_tags(articles)
    thin = find_thin_articles(articles)
    orphans = find_orphans(articles)
    missing_fm = find_missing_frontmatter(articles)
    duplicates = find_duplicate_candidates(articles)
    concept_gaps = find_concept_gaps(articles)
    no_wikilinks = find_no_wikilinks(articles)
    no_inline_tags = find_no_inline_tags(articles)
    broken_wikilinks = find_broken_wikilinks(articles)
    not_in_index = find_not_in_index(articles)

    def status(n: int) -> str:
        return "[green]OK[/green]" if n == 0 else "[red]ISSUES[/red]"

    # General health table
    table = Table(title="Wiki Health Summary", show_header=True)
    table.add_column("Check", style="bold")
    table.add_column("Issues", justify="right")
    table.add_column("Status")
    table.add_row("Broken links", str(len(broken_links)), status(len(broken_links)))
    table.add_row("No tags", str(len(no_tags)), status(len(no_tags)))
    table.add_row(f"Thin articles (<{MIN_WORD_COUNT}w)", str(len(thin)), status(len(thin)))
    table.add_row("Orphan articles", str(len(orphans)), status(len(orphans)))
    table.add_row("Missing frontmatter", str(len(missing_fm)), status(len(missing_fm)))
    table.add_row("Potential duplicates", str(len(duplicates)), status(len(duplicates)))
    table.add_row("Concept gaps", str(len(concept_gaps)), "[dim]INFO[/dim]")
    console.print(table)

    # Obsidian health table
    obs_table = Table(title="Obsidian Health", show_header=True)
    obs_table.add_column("Check", style="bold")
    obs_table.add_column("Issues", justify="right")
    obs_table.add_column("Status")
    obs_table.add_row("No wikilinks", str(len(no_wikilinks)), status(len(no_wikilinks)))
    obs_table.add_row("No inline #tags", str(len(no_inline_tags)), status(len(no_inline_tags)))
    obs_table.add_row("Broken wikilinks", str(len(broken_wikilinks)), status(len(broken_wikilinks)))
    obs_table.add_row("Not in index", str(len(not_in_index)), status(len(not_in_index)))
    console.print(obs_table)

    if verbose:
        if broken_links:
            console.print("\n[bold red]Broken Links:[/bold red]")
            for bl in broken_links:
                console.print(f"  {bl['article']}: {bl['broken_link']}")
        if broken_wikilinks:
            console.print("\n[bold red]Broken Wikilinks:[/bold red]")
            for bw in broken_wikilinks:
                console.print(f"  {bw['article']}: [[{bw['broken_wikilink']}]]")

    # Write report
    OUTPUTS_DIR.mkdir(exist_ok=True)
    report = build_report(
        articles, broken_links, no_tags, thin, orphans, missing_fm, duplicates, concept_gaps,
        no_wikilinks, no_inline_tags, broken_wikilinks, not_in_index,
    )
    report_path = OUTPUTS_DIR / f"health-report-{date.today().isoformat()}.md"
    report_path.write_text(report, encoding="utf-8")
    console.print(f"\n[green]Report saved:[/green] {report_path}")


if __name__ == "__main__":
    main()
