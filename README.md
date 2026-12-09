# Net-zero target credibility: are European companies on track for the climate targets they publish?

Checks companies' published climate targets against what their European plants actually emitted. Targets are read from the companies' own target wording (text), matched to regulator-verified emissions for every EU ETS installation from 2008 to 2025, and scored against a straight-line path to each target.

![Required against actual cut](outputs/charts/required_vs_actual.png)

## The question

When a company says it will cut its direct emissions by X% by a given year, is its reported emissions trend consistent with that promise? And how many of Europe's biggest emitters have a target that can be checked this way at all?

## The answer

- **Half of the companies tested are on track, and a third are behind.** Of 111 companies with a validated near-term target covering scope 1 and traceable EU plants, 55 (50%) have cut EU ETS emissions at least as fast as a straight line to their target requires, 39 (35%) are behind, and 17 (15%) emit more than in their base year. Using a two-year average for the latest emissions, the split is 47 ahead, 47 behind, 17 up.
- **Weighted by emissions, the picture looks far better than it is.** 88% of base-year emissions sit with companies that are ahead, but most of that is two utilities, Enel and EDF, which closed coal and oil plants. The typical company sits close to the line: the median gap is −0.8 percentage points.
- **Four of the 17 "emissions up" results need checking before anyone calls them a miss.** In each, one plant more than doubled or appeared between the base year and 2025 (for example SSAB's Luleå site, which rose from 1.1 to 2.9 Mt). That usually means a change in what the plant's permit covers or a new plant, not a like-for-like rise. These are flagged in the output, not judged.
- **Most of Europe's biggest emitters cannot be checked at all.** Of the 50 largest EU ETS emitting groups in 2025, only 5 have an absolute target that covers scope 1. Nine use intensity targets (emissions per unit of output), which can be met while total emissions rise. Two have only a commitment, and 34, together emitting 221 Mt of CO2, have no SBTi target or commitment.

![Top 50 coverage](outputs/charts/top50_coverage.png)

## Method

| Step | What it does | File |
|---|---|---|
| 1. Data | SBTi target dashboard (every validated target, with its published wording); EU Union Registry verified emissions per installation 2008-2025 and the operator list; GLEIF legal entity and parent-company records | `src/download.py` |
| 2. Linking plants to companies | Each plant's owner LEI comes from the operator list, or, if missing, from its company registration number matched to GLEIF. The plant is then assigned to its ultimate parent (GLEIF). This raised the plants with a known owner from 3,729 to 8,207 | `src/gleif_registry_index.py`, `src/build_db.py` |
| 3. SQL | Views for plant ownership, testable targets, emissions per group per year, and matched companies | `sql/views.sql` |
| 4. Reading targets from text | A text parser reads each target sentence ("commits to reduce absolute scope 1 and 2 GHG emissions 42% by 2030 from a 2020 base year") and extracts the cut, base year and target year. It also picks each company's headline target when the SBTi lists several | `src/extract_targets.py` |
| 5. Scoring | Required cut by 2025 on a straight-line path, against the actual change in EU ETS emissions since the base year | `src/score.py` |

**Checking the text parser:** it reads 95.1% of the 3,234 testable targets, and for those it reads, the cut, base year and target year all match the SBTi's own structured fields in 94.8% of cases. Most mismatches are companies with several scope 1 targets, where the parser picks the first one stated. That is the reason the headline target is chosen by the text: in 101 of the 111 scored companies it came from the parser, and in 10 from the largest stated cut.

## Limits

- **Partial coverage of each company.** EU ETS covers direct (scope 1) emissions at large EU plants only. Most targets cover scope 1 and 2 worldwide, so the test compares a company's promise with the part of its emissions that a regulator verifies. It fits heavy industry and utilities best.
- **Today's ownership is used for every year.** Each company's history covers the plants it owns now. That keeps the comparison like for like, but it ignores plants sold since the base year, which companies may count when they report progress.
- **Linking is incomplete.** Only plants whose owner could be tied to an LEI are included, and GLEIF does not record every parent link. Two of the top 50 groups were matched by hand after checking names (`data/manual_name_matches.csv`); automatic name matching produced false matches and was not used.
- **A straight-line path is a simplification.** Companies may plan cuts late in the period, for example when a new furnace comes online, so "behind path" is a question to ask, not a verdict.
- **Single years are noisy.** Power plant output swings with weather and prices, which is why the two-year average is also reported.
- **Not a judgement on any company.** Results show where reported emissions and stated targets diverge, as a starting point for engagement or due diligence.

## How to run

```
pip install -r requirements.txt
bash run_all.sh
```

All sources are public and need no key. The download is about 600 MB, mostly GLEIF files.

## Outputs

- `outputs/credibility_scores.csv`: one row per company: target, emissions, required and actual cut, status, review flag and the target sentence the parser read
- `outputs/top_emitters_coverage.csv`: the 50 largest EU ETS groups and what kind of target each has
- `outputs/text_extraction_check.csv`: the parser's reading of each target against the SBTi's structured fields
- `outputs/company_emissions.csv`: yearly EU ETS emissions for each matched company

## How AI was used

AI (Claude) drafted the code, the SQL and this README under the author's direction.
