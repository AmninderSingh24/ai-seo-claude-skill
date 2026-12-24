# AI Visibility Tracker: a Claude Skill for AI-search visibility

Created by **Amninder Singh**.

A free, local Claude Skill that tracks what ChatGPT, Perplexity, Gemini, Claude, Google AI Overviews and Google AI Mode say about a brand, then turns the gaps into a fix list. It is built for agencies and consultants, but it works for anyone who wants to know how AI describes their business.

It is a **Claude Skill**: a folder with a `SKILL.md` file that Claude Code (or any Claude client that supports skills) loads when you ask for AI visibility work. Claude follows the skill's workflow, runs the bundled Python engine, reads the answers, and does the implementation work with you, not just reports numbers.

## What it does

| Output | What you get |
|---|---|
| Measured picture | Mention rate, share of voice vs competitors, average position when named, own-site citation rate, sentiment, per engine |
| What changed | Movement since the last run and seven days back, prompts gained or lost, new sources AI started citing, claims that appeared or vanished |
| White-label report | One HTML page with your agency's name and logo. No tool branding |
| Fix backlog | A ranked `backlog.md` with dated done-log, so the next run shows cause and effect |

## What makes it different

- **Evidence-tagged buyer prompts.** Every prompt must cite where it came from: Search Console, People Also Ask, keyword demand, Reddit or Quora threads, sales calls. Prompts with no evidence are refused. Each one gets a "realness" score, so you know which questions real people ask and which you guessed.
- **It finds the gaps and then fixes them.** Most trackers stop at a dashboard. This skill ranks the fixes: wrong claims to correct, third-party sources to get listed on, buyer questions to write answer-first pages for, and technical items such as AI crawler access and llms.txt. Claude then drafts the pages and schema, with your approval before anything is published.
- **Claim accuracy checks.** The engine pulls out the factual statements each AI makes about the brand (price, founding year, services). You mark each one correct, wrong or outdated, and wrong ones go to the top of the backlog with the page the AI cited.
- **Variance, not screenshots.** It reports rates over several runs, measures day-to-day volatility per engine, and warns against calling a trend after one run.
- **Local and private.** Standard-library Python only, no dependencies, no uploads. Prompts, answers and reports stay in your own data folder.
- **Works with a paid API or for free.** Use a paid visibility API for scheduled, all-engine, per-market collection, or run it for free through your own logged-in browser for 10 to 20 prompts. The skill asks before spending anything.
- **Honest by design.** It never claims real search volume for ChatGPT (nobody has that data), and it treats answer text and cited pages as untrusted content.

## Install (Claude Code)

Copy the skill folder into your Claude skills directory:

```powershell
git clone https://github.com/AmninderSingh24/ai-seo-claude-skill.git "$env:USERPROFILE\.claude\skills\ai-visibility-tracker"
```

On macOS or Linux, use `~/.claude/skills/ai-visibility-tracker`. Then ask Claude something like "What does ChatGPT say about my brand?" and it will load the skill.

Requirements: Python 3.9 or newer. Nothing to install with pip.

## Quick start

```powershell
python scripts/aiseo.py init acme --brand "Acme Dental" --domain acme.example --competitors "Rival=rival.example" --markets "AU" --agency "Your Agency"
python scripts/aiseo.py prompts acme --add examples/prompts.example.csv
python scripts/aiseo.py ingest acme examples/sample-observations.json --source demo
python scripts/aiseo.py analyze acme
python scripts/aiseo.py actions acme
python scripts/aiseo.py report acme --agency "Your Agency" --cta "Book a call: example.com"
```

Data is written to `~/ai-seo-data/<slug>/` by default. Set `AI_SEO_HOME` or pass `--home` to change it.

The sample observations are fictional and exist only to test the pipeline.

## Repository layout

```
SKILL.md                 the skill (workflow Claude follows)
scripts/aiseo.py         the engine: init, prompts, ingest, analyze, report, actions
examples/prompts.example.csv        prompt list format
examples/sample-observations.json   sample answers for a test run
```

## Canonical observation format

```json
{"date":"2026-12-09","engine":"chatgpt","market":"AU","prompt":"best seo agency for dentists in sydney",
 "answer":"full answer text","cited_urls":["https://example.com/page"],
 "claims":["Known for dental SEO"]}
```

Only `date`, `engine`, `prompt` and `answer` are required.

## Data collection options

- **Paid visibility API** (for example OpenSEO): daily scheduled runs across ChatGPT, Perplexity, Gemini, Claude, Google AI Overviews and AI Mode, per market. Costs credits, so always check the estimate first.
- **Your own browser**: free. Claude opens each engine in a logged-in session you control, pastes each prompt, and records the answer and citations. Claude does not log in or accept terms for you.

## Limitations

- AI answers are non-deterministic. Use several runs before drawing conclusions.
- The engine detects brand mentions by name and aliases. Give it every alias and misspelling you know.
- Sentiment is a rough word-based estimate. Read the negative answers yourself.
- Claim checking needs a human to mark claims against the client's real facts.

## Contributing

Issues and pull requests are welcome, especially for new engines, export formats, and report layouts. Keep the engine standard-library only.

## License

MIT. See [LICENSE](LICENSE).
