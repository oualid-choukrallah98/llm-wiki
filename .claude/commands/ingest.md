Run the full ingest pipeline on a source file or URL.

## Usage
```
/ingest <file_or_url>
```

## Examples
```
/ingest raw/my-article.md
/ingest raw/research-paper.pdf
/ingest https://example.com/some-article
```

## What happens
1. The **ingestor agent** processes the source and creates a wiki article in `wiki/`
2. The **indexer agent** updates `wiki/_index.md` with the new entry
3. The **linker agent** adds backlinks and updates concept overviews

## Pipeline
Use the ingestor, indexer, and linker agents in sequence. Pass the full argument `$ARGUMENTS` as the source to the ingestor agent.

Specifically:
1. Run `python src/ingestor.py "$ARGUMENTS" --no-index` and capture the output article path.
2. Run `python src/indexer.py` to rebuild the index.
3. Run `python src/linker.py --skip-concepts` to add backlinks (skip full concept generation for speed).
4. Report the new article title, file path, tags, and a one-sentence summary.
