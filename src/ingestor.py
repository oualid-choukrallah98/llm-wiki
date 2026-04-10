"""
ingestor.py — Convert raw sources into structured wiki articles.

Usage:
    python ingestor.py <file_path_or_url>
"""

import os
import sys
import hashlib
import re
from datetime import date
from pathlib import Path
from urllib.parse import urlparse

import anthropic
import click
import yaml
from dotenv import load_dotenv
from rich.console import Console
from rich.progress import Progress, SpinnerColumn, TextColumn

load_dotenv()
console = Console()

WIKI_DIR = Path(__file__).parent.parent / "wiki"
RAW_DIR = Path(__file__).parent.parent / "raw"

ARTICLE_SYSTEM_PROMPT = """You are a knowledge base curator. Your job is to read source material and produce a well-structured wiki article compatible with Obsidian.

The article must follow this exact format:

---
title: <concise, specific title>
tags: [tag1, tag2, tag3]
source: <original source URL or filename>
date_added: <YYYY-MM-DD>
summary: <one sentence summary of the article>
---

# <Title>

#tag1 #tag2 #tag3

## Summary
<One paragraph summary of the key points.>

## Key Concepts
<Bullet list of the most important concepts, definitions, or ideas covered.>

## Main Content
<Well-organized, informative content drawn from the source. Use headers, bullets, and code blocks as appropriate. Be thorough but concise. Do not pad.
Where relevant, reference related concepts using [[wikilink]] format — e.g. [[neural-networks]], [[attention-mechanism]]. Use the slug form (lowercase, hyphenated). Only link to concepts that are genuinely related to the content.>

## Takeaways
<3-5 bullet points: what someone should remember after reading this.>

## Related Articles
<List at least 3 related topics or articles using [[wikilink]] format. These should be the most relevant concepts or articles a reader would want to explore next. Use [[slug-form]] — lowercase, hyphenated.>

Rules:
- Use YAML frontmatter exactly as shown above
- Tags in frontmatter: lowercase, hyphenated (e.g. machine-learning, python, data-structures)
- Inline #tags immediately after the title heading must match the frontmatter tags (use #tag format)
- Use [[wikilink]] format for ALL internal links — never use [text](path.md) format
- The title should be specific enough to be unique in a wiki
- Never fabricate information not in the source
- Always include at least 3 [[wikilinks]] in the article body or Related Articles section
"""


def extract_text_from_url(url: str) -> str:
    import trafilatura
    downloaded = trafilatura.fetch_url(url)
    if not downloaded:
        raise ValueError(f"Could not fetch URL: {url}")
    text = trafilatura.extract(downloaded, include_links=False, include_images=False)
    if not text:
        raise ValueError(f"Could not extract text from URL: {url}")
    return text


def extract_text_from_pdf(path: Path) -> str:
    from pypdf import PdfReader
    reader = PdfReader(str(path))
    parts = []
    for page in reader.pages:
        text = page.extract_text()
        if text:
            parts.append(text)
    return "\n\n".join(parts)


def extract_text_from_file(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return extract_text_from_pdf(path)
    elif suffix in (".md", ".txt", ".rst", ".html", ".htm"):
        if suffix in (".html", ".htm"):
            import trafilatura
            raw = path.read_text(encoding="utf-8", errors="replace")
            text = trafilatura.extract(raw)
            return text or path.read_text(encoding="utf-8", errors="replace")
        return path.read_text(encoding="utf-8", errors="replace")
    else:
        # Try as plain text
        return path.read_text(encoding="utf-8", errors="replace")


def is_url(source: str) -> bool:
    parsed = urlparse(source)
    return parsed.scheme in ("http", "https")


def slug_from_title(title: str) -> str:
    title = re.sub(r"[^\w\s-]", "", title.lower())
    title = re.sub(r"[\s_]+", "-", title.strip())
    return re.sub(r"-+", "-", title)[:80]


def generate_article(source_text: str, source_ref: str) -> str:
    api_key = os.getenv("ANTHROPIC_API_KEY")
    if not api_key:
        raise EnvironmentError("ANTHROPIC_API_KEY not set in environment.")

    client = anthropic.Anthropic(api_key=api_key)

    today = date.today().isoformat()
    user_message = (
        f"Source reference: {source_ref}\n"
        f"Date: {today}\n\n"
        f"Source content:\n\n{source_text[:40000]}"  # cap to avoid token limits
    )

    message = client.messages.create(
        model=os.getenv("ANTHROPIC_MODEL", "claude-sonnet-4-20250514"),
        max_tokens=4096,
        system=ARTICLE_SYSTEM_PROMPT,
        messages=[{"role": "user", "content": user_message}],
    )
    return message.content[0].text


def parse_frontmatter_title(article_text: str) -> str:
    """Extract title from YAML frontmatter."""
    match = re.search(r"^---\s*\n(.*?)\n---", article_text, re.DOTALL)
    if match:
        try:
            fm = yaml.safe_load(match.group(1))
            if isinstance(fm, dict) and "title" in fm:
                return fm["title"]
        except yaml.YAMLError:
            pass
    # Fallback: first # heading
    match = re.search(r"^#\s+(.+)$", article_text, re.MULTILINE)
    if match:
        return match.group(1).strip()
    return "untitled"


def find_existing_article(source_ref: str) -> Path | None:
    """Return the wiki path of an already-ingested source, or None."""
    index = WIKI_DIR / "_index.md"
    if not index.exists():
        return None
    text = index.read_text(encoding="utf-8")
    for line in text.splitlines():
        if not line.startswith("|"):
            continue
        parts = [p.strip() for p in line.strip("|").split("|")]
        if len(parts) < 4:
            continue
        path_str = parts[3]
        if not path_str or path_str == "File":
            continue
        candidate = Path(path_str)
        if not candidate.is_absolute():
            candidate = WIKI_DIR.parent / candidate
        if not candidate.exists():
            continue
        try:
            content = candidate.read_text(encoding="utf-8", errors="replace")
            fm_match = re.match(r"^---\s*\n(.*?)\n---", content, re.DOTALL)
            if fm_match:
                fm = yaml.safe_load(fm_match.group(1))
                if isinstance(fm, dict) and fm.get("source") == source_ref:
                    return candidate
        except (OSError, yaml.YAMLError):
            continue
    return None


def fix_yaml_colons(article_text: str) -> str:
    """Quote frontmatter field values that contain unquoted colons (breaks YAML)."""
    def quote_if_colon(m):
        key, value = m.group(1), m.group(2).strip()
        if ":" in value and not (value.startswith('"') or value.startswith("'")):
            value = f'"{value}"'
        return f"{key}: {value}"
    # Only operate inside the frontmatter block
    fm_match = re.match(r"^(---\s*\n)(.*?)(\n---)", article_text, re.DOTALL)
    if not fm_match:
        return article_text
    fixed_fm = re.sub(r"^(\w[\w_-]*):\s*(.+)$", quote_if_colon, fm_match.group(2), flags=re.MULTILINE)
    return fm_match.group(1) + fixed_fm + fm_match.group(3) + article_text[fm_match.end():]


def save_article(article_text: str, source_ref: str) -> Path:
    article_text = fix_yaml_colons(article_text)
    title = parse_frontmatter_title(article_text)
    slug = slug_from_title(title)

    # Avoid overwriting — append hash suffix if needed
    output_path = WIKI_DIR / f"{slug}.md"
    if output_path.exists():
        h = hashlib.md5(source_ref.encode()).hexdigest()[:6]
        output_path = WIKI_DIR / f"{slug}-{h}.md"

    output_path.write_text(article_text, encoding="utf-8")
    return output_path


SUPPORTED_EXTENSIONS = {".md", ".txt", ".pdf", ".html", ".htm", ".rst"}


def ingest_single(source: str, no_index: bool, force: bool) -> bool:
    """Ingest one source. Returns True on success."""
    if not is_url(source):
        _p = Path(source)
        if not _p.is_absolute() and not _p.exists():
            _p = RAW_DIR / _p
        early_ref = _p.name
    else:
        early_ref = source

    if not force:
        existing = find_existing_article(early_ref)
        if existing:
            console.print(f"[yellow]Skip (already ingested):[/yellow] {early_ref} → {existing.name}")
            return False

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        console=console,
    ) as progress:
        task = progress.add_task(f"Extracting {Path(source).name if not is_url(source) else source[:50]}...", total=None)
        try:
            if is_url(source):
                text = extract_text_from_url(source)
                source_ref = source
            else:
                path = Path(source)
                if not path.is_absolute() and not path.exists():
                    path = RAW_DIR / path
                if not path.exists():
                    console.print(f"[red]File not found:[/red] {path}")
                    return False
                text = extract_text_from_file(path)
                source_ref = path.name
        except Exception as e:
            console.print(f"[red]Extraction failed:[/red] {e}")
            return False

        progress.update(task, description="Generating wiki article via LLM...")
        try:
            article = generate_article(text, source_ref)
        except Exception as e:
            console.print(f"[red]LLM generation failed:[/red] {e}")
            return False

        progress.update(task, description="Saving article to wiki/...")
        output_path = save_article(article, source_ref)

    console.print(f"[green]Saved:[/green] {output_path.name}")

    if not no_index:
        import subprocess
        indexer = Path(__file__).parent / "indexer.py"
        result = subprocess.run([sys.executable, str(indexer)], capture_output=True, text=True)
        if result.returncode != 0:
            console.print(f"[yellow]Indexer warning:[/yellow] {result.stderr.strip()}")

    return True


@click.command()
@click.argument("source")
@click.option("--no-index", is_flag=True, help="Skip running indexer after ingest.")
@click.option("--force", is_flag=True, help="Re-ingest even if source was already ingested.")
def main(source: str, no_index: bool, force: bool):
    """Ingest a file path, URL, or directory of source files."""
    path = Path(source)

    # Directory batch mode
    if not is_url(source) and path.is_dir():
        files = sorted(
            f for f in path.iterdir()
            if f.is_file() and f.suffix.lower() in SUPPORTED_EXTENSIONS
        )
        if not files:
            console.print(f"[yellow]No supported files found in:[/yellow] {path}")
            sys.exit(0)

        console.print(f"[dim]Batch ingesting {len(files)} files from {path}...[/dim]")
        succeeded, skipped, failed = 0, 0, 0
        for f in files:
            result = ingest_single(str(f), no_index=True, force=force)
            if result is True:
                succeeded += 1
            elif result is False:
                # check if it was a skip or a failure (ingest_single prints reason)
                skipped += 1

        # Rebuild index once at the end
        if not no_index and succeeded > 0:
            console.print("[dim]Rebuilding index...[/dim]")
            import subprocess
            indexer = Path(__file__).parent / "indexer.py"
            subprocess.run([sys.executable, str(indexer)], check=False)

        console.print(
            f"\n[green]Batch complete:[/green] {succeeded} ingested, {skipped} skipped."
        )
        return

    # Single file / URL mode
    ingest_single(source, no_index=no_index, force=force)


if __name__ == "__main__":
    main()
