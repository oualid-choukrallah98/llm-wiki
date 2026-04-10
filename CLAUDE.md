# Knowledge Base — Global Rules for All Agents

## Project overview
This is a personal LLM-powered knowledge base. Raw sources go into `raw/`, the LLM converts them into wiki articles in `wiki/`, and `wiki/_index.md` is the master index.

## Directory roles
| Directory | Purpose |
|-----------|---------|
| `raw/` | Drop zone for source files (PDFs, markdown, URLs, text) |
| `wiki/` | LLM-maintained wiki articles (never edit manually unless needed) |
| `wiki/concepts/` | Auto-generated concept overview articles |
| `wiki/_index.md` | Master index — source of truth for all agents |
| `outputs/` | Q&A results, health reports, generated content (ephemeral) |
| `src/` | Python modules — do not modify unless asked |

## Article format rules
All wiki `.md` files **must** use YAML frontmatter with these fields:
```yaml
---
title: <Specific, descriptive title>
tags: [tag1, tag2, tag3]   # lowercase, hyphenated
source: <URL or filename>
date_added: YYYY-MM-DD
summary: <One sentence — what this article covers>
---
```

Immediately after the `# Title` heading, add inline tags matching the frontmatter:
```
# Title

#tag1 #tag2 #tag3
```

## Obsidian compatibility rules
- **All internal links must use `[[wikilink]]` format** — never `[text](path.md)`
- Use the filename stem as the slug: `[[attention-mechanism-in-transformers]]`
- Every article must have **at least 3 `[[wikilinks]]`** in its body or Related Articles section
- Every article must have **inline `#tags`** in the body (in addition to YAML frontmatter tags)
- `_index.md` is the Obsidian vault home page — rebuild it with `indexer.py` after every change
- Never use absolute file paths in links — only `[[slug]]` form

## Core behavioral rules

### Article integrity
- **Never rewrite** an existing article from scratch — only append sections or update specific fields.
- **Never delete** wiki articles without explicit user confirmation.
- Always preserve the original frontmatter when editing an article.

### Index discipline
- `_index.md` is the Obsidian home page and source of truth — rebuild after every wiki change.
- Update `_index.md` via `python src/indexer.py`, never by hand-editing.
- The index is rebuilt automatically after every ingest.

### Source citation
- Every Q&A answer must cite the specific wiki articles used (by title and file path).
- Never present synthesized information without attributing it to source articles.
- If the wiki doesn't cover a question, say so — don't add external knowledge silently.

### outputs/ handling
- `outputs/` is **ephemeral** — do not index it into the wiki unless the user explicitly asks.
- Q&A answers are saved to `outputs/` by default; only write to `wiki/` when asked.

## API configuration
- Model: `claude-sonnet-4-20250514` (override with `ANTHROPIC_MODEL` env var)
- API key: stored in `.env` as `ANTHROPIC_API_KEY`, loaded via `python-dotenv`
- Never hardcode API keys or commit `.env` to version control

## Agent chain
Standard pipeline after any ingest:
```
ingestor → indexer → linker
```

For Q&A:
```
qa (reads _index.md first → fetches relevant articles → generates answer)
```

For health checks:
```
linter (read-only on wiki/) → report saved to outputs/
```

## Tags guidelines
- Use lowercase, hyphenated tags: `machine-learning`, `python`, `data-structures`
- Aim for 3–6 tags per article
- Prefer specific tags over generic ones (`transformer-architecture` > `ai`)
- Consistent tags enable the linker to build a useful knowledge graph

## When in doubt
Ask the user before: deleting files, overwriting existing articles, making changes outside your designated write directories, or making API calls outside the standard pipeline.
