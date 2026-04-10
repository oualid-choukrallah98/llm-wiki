# LLM Wiki

A personal knowledge base powered by Claude. Drop raw sources (PDFs, articles, URLs) into `raw/` — the system converts them into structured wiki articles, keeps everything indexed and cross-linked, and lets you query your notes in natural language.

The entire wiki is plain markdown, fully compatible with **Obsidian** as a visual frontend.

---

## How it works

```
raw/paper.pdf  ──►  ingestor.py  ──►  wiki/article.md
                   (Claude API)         │
                                        ▼
                                  indexer.py  ──►  wiki/_index.md (home page)
                                        │
                                        ▼
                                  linker.py  ──►  [[wikilinks]] + concepts/
```

For Q&A:
```
/ask "my question"
        │
        ▼
   reads _index.md  ──►  fetches relevant articles  ──►  Claude API  ──►  cited answer
```

---

## Features

- **Auto-ingest** — PDFs, markdown, plain text, and URLs → structured wiki articles with YAML frontmatter
- **Smart index** — `_index.md` doubles as an Obsidian home page with Recent, All Articles, and Concepts sections
- **Knowledge graph** — the linker adds `[[wikilinks]]` between related articles and generates concept overview articles automatically
- **Natural language Q&A** — ask questions against your notes; answers are grounded in your wiki and cite their sources
- **Wiki health checks** — linter reports broken links, orphan articles, missing tags, thin content, and Obsidian-specific issues
- **File watcher** — drop a file into `raw/` and it's ingested automatically
- **Obsidian-native** — `[[wikilinks]]`, `#tags`, graph view, backlinks panel all work out of the box

---

## Project structure

```
├── .claude/
│   ├── agents/          # Claude Code subagents (ingestor, indexer, linker, qa, linter)
│   └── commands/        # Slash commands (/ingest, /ask, /lint)
├── src/
│   ├── ingestor.py      # Source → wiki article (Claude API)
│   ├── indexer.py       # Maintains wiki/_index.md as Obsidian home page
│   ├── linker.py        # Backlinks + concept overview articles
│   ├── search.py        # CLI keyword + tag search
│   ├── qa.py            # Question answering against the wiki
│   ├── linter.py        # Health checks + Obsidian compatibility audit
│   └── watcher.py       # Auto-ingest on file drop (watchdog)
├── raw/                 # Drop sources here
├── wiki/                # LLM-maintained articles (open this folder in Obsidian)
│   ├── _index.md        # Auto-generated home page
│   └── concepts/        # Auto-generated concept overview articles
├── outputs/             # Q&A answers, health reports (gitignored)
├── CLAUDE.md            # Global rules for all agents
├── .env.example         # Copy to .env and add your API key
└── requirements.txt
```

---

## Setup

### 1. Clone and install

```bash
git clone https://github.com/oualid-choukrallah98/llm-wiki.git
cd llm-wiki
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Add your API key

```bash
cp .env.example .env
# Edit .env — add your ANTHROPIC_API_KEY
```

Get a key at [console.anthropic.com](https://console.anthropic.com).

### 3. Ingest your first source

```bash
# Single file
python src/ingestor.py raw/sample-attention-mechanism.md

# URL
python src/ingestor.py https://example.com/some-article

# Entire folder
python src/ingestor.py raw/
```

### 4. Open in Obsidian

1. Install [Obsidian](https://obsidian.md)
2. **Open folder as Vault** → select the `wiki/` folder
3. Everything renders immediately — graph view, backlinks, index, tags

---

## Usage

### CLI

```bash
# Ingest a source
python src/ingestor.py raw/my-paper.pdf

# Ask a question
python src/qa.py "What do I know about attention mechanisms?"

# Search
python src/search.py "transformer architecture"
python src/search.py "python" --tag machine-learning

# Rebuild the index / home page
python src/indexer.py

# Add backlinks and concept articles
python src/linker.py

# Health check
python src/linter.py

# Auto-watch raw/ for new files
python src/watcher.py
```

### Claude Code slash commands

From inside the project in [Claude Code](https://claude.ai/code):

```
/ingest raw/my-paper.pdf
/ask What are the tradeoffs between RAG and fine-tuning?
/lint
```

---

## Article format

Every wiki article uses YAML frontmatter and Obsidian-compatible formatting:

```markdown
---
title: Attention Mechanism in Transformers
tags: [transformers, attention, deep-learning]
source: https://arxiv.org/abs/1706.03762
date_added: 2026-04-08
summary: How scaled dot-product attention works and why it replaced recurrence.
---

# Attention Mechanism in Transformers

#transformers #attention #deep-learning

## Summary
...

## Related Articles

- [[transformer-architecture]] — Overview of the full transformer model
- [[flash-attention]] — IO-aware implementation for efficiency
```

---

## Module reference

| Module | Purpose | Key flags |
|--------|---------|-----------|
| `ingestor.py` | Convert source to wiki article | `--force`, `--no-index` |
| `indexer.py` | Rebuild `_index.md` home page | — |
| `linker.py` | Add backlinks + concept articles | `--retrofit`, `--skip-concepts`, `--min-cluster N` |
| `search.py` | Keyword + tag search | `--tag`, `--top N`, `--json` |
| `qa.py` | Answer questions from wiki | `--save-to-wiki`, `--quiet` |
| `linter.py` | Health check + Obsidian audit | `--verbose` |
| `watcher.py` | Auto-ingest on file drop | `--raw-dir` |

---

## Requirements

- Python 3.12+
- An [Anthropic API key](https://console.anthropic.com)
- Obsidian (optional, for graph view and visual navigation)

---

## License

MIT
