# Refoldly demo dataset (Synthetic)

Refoldly is a fictional resale marketplace. Everything here is invented, apart from a few public facts about real rivals that the rival memo and the AI listing items cite. Story day N is November N, 2026, New York time.

| Path | What's there |
|---|---|
| `emails.json` | 50 emails |
| `slack_messages.json` | 100 Slack messages |
| `meetings/` | 20 transcripts |
| `documents/` | 20 documents: 10 Word, 6 PDF, 4 Excel |
| `database/` | 8 tables, one workbook each, plus `SCHEMA.md` |
| `queries/` | 11 SQL queries, each with its business question |
| `manifest.json` | One entry per item: owner, collection, level, day, topics, outcome, and where each number came from |
| `news_simulated.json` | 2 invented press items about Refoldly, outside the document count |
| `answer_key.json` | 15 questions, the collections to share first and the items an answer must cite |
| `metrics.py` | Named numbers: SQL, format and the moment each is knowable |
| `source/` | The written text and the builder's parts. Edit here, not in the outputs |

## Rebuild

```
pip install openpyxl XlsxWriter python-docx pymupdf reportlab
python build_database.py    # 8 workbooks and SCHEMA.md, fixed seed
python build_content.py     # emails, Slack, meetings, documents, manifest, answer key
python validate.py          # must end with 0 failed
```

## Query

```
python load_sqlite.py --out /tmp/refoldly.sqlite
sqlite3 -header -column /tmp/refoldly.sqlite < queries/03_paused_versus_live_group.sql
```

With no `--out`, the SQLite file goes to the system temp folder, outside the repo.

## Two rules for anyone editing

- `outcome` in the manifest is only true from `outcome_day` on.
- Each clue starts private, in its own collection: `ceo-board`, `prod-prd`, `tech-release-gap`, `mkt-campaign`, `fin-fee-model`, and the memo in `mkt-rival-memo`. Until day 13 nothing else carries it. The memo's rivals aren't named anywhere else for all 30 days. `validate.py` checks this.
- Checkout completion is the only alert. Payout per order is shown as an effect.
