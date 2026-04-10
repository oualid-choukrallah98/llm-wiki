Audit the wiki for health issues and generate a structured report.

## Usage
```
/lint
```

## What happens
1. The **linter agent** scans all wiki articles for issues
2. It checks: broken links, missing tags, thin content, orphan articles, missing frontmatter, duplicate candidates
3. A health report is saved to `outputs/health-report-<date>.md`
4. A summary is presented with the most critical issues and suggested fixes

## Pipeline
Use the linter agent.

Specifically:
1. Run `python src/linter.py --verbose` from the project root.
2. Read the generated report from `outputs/health-report-<date>.md`.
3. Present a summary: total issues by category, top 3 most critical problems.
4. For each critical issue, suggest a specific remediation action.
5. Ask the user if they'd like help fixing any specific category of issues.
