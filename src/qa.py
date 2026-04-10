"""
qa.py — Answer questions against the wiki using the Anthropic API.

Usage:
    python qa.py "What do I know about transformers?"
    python qa.py "Summarize my notes on Python" --save-to-wiki
"""

import json
import os
import re
import sys
from datetime import date
from pathlib import Path

import anthropic
import click
from dotenv import load_dotenv
from rich.console import Console
from rich.markdown import Markdown
from rich.progress import Progress, SpinnerColumn, TextColumn

load_dotenv()
console = Console()

WIKI_DIR = Path(__file__).parent.parent / "wiki"
OUTPUTS_DIR = Path(__file__).parent.parent / "outputs"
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


def select_relevant_articles(question: str, articles: list[dict], client: anthropic.Anthropic) -> list[dict]:
    """Use LLM to pick the most relevant articles from the index."""
    index_text = "\n".join(
        f"{i+1}. [{a['title']}] ({', '.join(a['tags'])}) — {a['summary']} | path: {a['path']}"
        for i, a in enumerate(articles)
    )

    message = client.messages.create(
        model=os.getenv("ANTHROPIC_MODEL", "claude-sonnet-4-20250514"),
        max_tokens=512,
        system=(
            "You are a research assistant. Given a question and a list of wiki articles, "
            "output ONLY a JSON array of article paths (strings) that are most relevant to answer the question. "
            "Return at most 8 paths. Example: [\"wiki/article-one.md\", \"wiki/article-two.md\"]"
        ),
        messages=[
            {
                "role": "user",
                "content": f"Question: {question}\n\nAvailable articles:\n{index_text}",
            }
        ],
    )

    raw = message.content[0].text.strip()
    # Extract JSON array even if wrapped in markdown fences
    match = re.search(r"\[.*?\]", raw, re.DOTALL)
    if not match:
        return []

    try:
        paths = json.loads(match.group())
    except json.JSONDecodeError:
        return []

    path_set = {a["path"] for a in articles}
    return [a for a in articles if a["path"] in paths and a["path"] in path_set]


def read_article_content(article: dict) -> str:
    path = Path(article["path"])
    if not path.is_absolute():
        path = WIKI_DIR.parent / article["path"]
    if not path.exists():
        return f"[File not found: {article['path']}]"
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError as e:
        return f"[Error reading file: {e}]"


def generate_answer(question: str, articles: list[dict], client: anthropic.Anthropic) -> str:
    if not articles:
        return (
            "I could not find any relevant articles in the wiki to answer this question. "
            "Try ingesting more sources with `/ingest` first."
        )

    context_parts = []
    for a in articles:
        content = read_article_content(a)
        context_parts.append(
            f"### Article: {a['title']}\n**Path:** {a['path']}\n\n{content[:6000]}"
        )
    context = "\n\n---\n\n".join(context_parts)

    system = (
        "You are a knowledgeable assistant answering questions based solely on the user's personal wiki. "
        "Your answer must:\n"
        "1. Be thorough and well-structured\n"
        "2. Cite the specific wiki articles you used (by title and path)\n"
        "3. Acknowledge when the wiki doesn't fully cover the question\n"
        "4. Never fabricate information not present in the provided articles\n"
        "5. Use markdown formatting for clarity"
    )

    message = client.messages.create(
        model=os.getenv("ANTHROPIC_MODEL", "claude-sonnet-4-20250514"),
        max_tokens=4096,
        system=system,
        messages=[
            {
                "role": "user",
                "content": (
                    f"Question: {question}\n\n"
                    f"Wiki context:\n\n{context}"
                ),
            }
        ],
    )
    return message.content[0].text


def save_answer(question: str, answer: str, sources: list[dict]) -> Path:
    OUTPUTS_DIR.mkdir(exist_ok=True)
    slug = re.sub(r"[^\w\s-]", "", question.lower())
    slug = re.sub(r"[\s_]+", "-", slug.strip())[:60]
    today = date.today().isoformat()
    filename = f"{today}-{slug}.md"
    out_path = OUTPUTS_DIR / filename

    source_list = "\n".join(f"- [[{Path(a['path']).stem}]] — {a['title']}" for a in sources)

    content = (
        f"---\n"
        f"title: Q&A — {question[:80]}\n"
        f"date: {today}\n"
        f"type: qa-output\n"
        f"---\n\n"
        f"# Q&A: {question}\n\n"
        f"## Answer\n\n"
        f"{answer}\n\n"
        f"## Sources Used\n\n"
        f"{source_list if source_list else '_No sources identified._'}\n"
    )
    out_path.write_text(content, encoding="utf-8")
    return out_path


def _save_to_wiki(question: str, answer: str, sources: list[dict]) -> Path:
    slug = re.sub(r"[^\w\s-]", "", question.lower())
    slug = re.sub(r"[\s_]+", "-", slug.strip())[:60]
    today = date.today().isoformat()
    wiki_path = WIKI_DIR / f"qa-{today}-{slug}.md"

    source_list = "\n".join(f"- [[{Path(a['path']).stem}]] — {a['title']}" for a in sources)
    content = (
        f"---\n"
        f"title: {question[:80]}\n"
        f"tags: [qa, auto-generated]\n"
        f"source: qa-agent\n"
        f"date_added: {today}\n"
        f"summary: Auto-generated answer to: {question[:120]}\n"
        f"---\n\n"
        f"# {question}\n\n"
        f"#qa #auto-generated\n\n"
        f"{answer}\n\n"
        f"## Sources\n\n"
        f"{source_list}\n"
    )
    wiki_path.write_text(content, encoding="utf-8")
    return wiki_path


@click.command()
@click.argument("question")
@click.option("--save-to-wiki", is_flag=True, help="Also file the answer back into wiki/.")
@click.option("--quiet", is_flag=True, help="Only print file path (for agent use).")
def main(question: str, save_to_wiki: bool, quiet: bool):  # noqa: F811
    """Answer QUESTION using the wiki knowledge base."""
    api_key = os.getenv("ANTHROPIC_API_KEY")
    if not api_key:
        console.print("[red]ANTHROPIC_API_KEY not set.[/red]")
        sys.exit(1)

    client = anthropic.Anthropic(api_key=api_key)

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        console=console,
        transient=True,
    ) as progress:
        task = progress.add_task("Reading index...", total=None)

        articles = parse_index()
        if not articles:
            console.print("[yellow]Wiki index is empty. Run indexer.py first.[/yellow]")
            sys.exit(0)

        progress.update(task, description=f"Selecting relevant articles from {len(articles)} in index...")
        relevant = select_relevant_articles(question, articles, client)

        progress.update(task, description=f"Generating answer from {len(relevant)} articles...")
        answer = generate_answer(question, relevant, client)

    # Save to outputs/
    out_path = save_answer(question, answer, relevant)

    # Optionally file into wiki/
    wiki_path = None
    if save_to_wiki:
        wiki_path = _save_to_wiki(question, answer, relevant)

    if quiet:
        print(str(out_path))
        return

    console.print()
    console.rule(f"[bold]Answer to: {question[:60]}[/bold]")
    console.print(Markdown(answer))
    console.rule()
    console.print(f"\n[dim]Sources used ({len(relevant)}):[/dim]")
    for a in relevant:
        console.print(f"  • [cyan]{a['title']}[/cyan] — {a['path']}")
    console.print(f"\n[green]Saved to:[/green] {out_path}")
    if wiki_path:
        console.print(f"[green]Filed to wiki:[/green] {wiki_path}")


if __name__ == "__main__":
    main()
