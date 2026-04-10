Answer a question using the wiki knowledge base.

## Usage
```
/ask <question>
```

## Examples
```
/ask What do I know about transformer architectures?
/ask Summarize my notes on Python async patterns
/ask What are the tradeoffs between RAG and fine-tuning?
```

## What happens
1. The **qa agent** reads `wiki/_index.md` to find relevant articles
2. It fetches the full content of the most relevant articles
3. It calls the Anthropic API to synthesize a grounded answer
4. The answer is saved to `outputs/` and presented with citations

## Pipeline
Use the qa agent. Pass the full question `$ARGUMENTS` to the agent.

Specifically:
1. Run `python src/qa.py "$ARGUMENTS"` and capture the output.
2. Present the full answer to the user.
3. List which wiki articles were used as sources.
4. Tell the user the output file path in `outputs/`.

If the question is complex, first run `python src/search.py "$ARGUMENTS" --json` to identify relevant articles, then run `python src/qa.py "$ARGUMENTS"`.
