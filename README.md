# Catalog QA Agent

Catches metadata, credit, split and rights problems in a music catalog before they reach distribution, and says how sure it is about each one.

I built it as a working answer to SoundOn's Music Partnerships Intern role: the QA pass I'd want running on day one.

## Results

Three synthetic partner catalogs, 395 real recordings, 39 planted errors:

| | |
|---|---|
| Planted errors caught | **36 of 36** scored |
| False alarms | **0** |
| Stress test: 25 fresh sets of randomly planted errors | **877 of 877** caught, 0 false alarms |
| Same-recording ISRC reuse correctly left alone | 45 tracks |
| Time to check all 395 tracks | about 0.1 seconds |

Not counted yet: 3 errors (a changed title, a dropped featured artist) that need the MusicBrainz comparison, which is the next milestone.

How seriously to take those numbers: I wrote the rules against an earlier build of the catalogs. The results above come from a rebuild with seven artists the rules had never seen, plus the stress test. Still, I also wrote the error generator, so this measures the rules against my own model of mistakes. Real partner data will be messier, which is why the scorecard lists every miss and false alarm instead of hiding them.

## What it checks

| Check | What it catches | How |
|---|---|---|
| Identifiers | Missing, malformed or display-formatted ISRCs; UPC/EAN check-digit failures; one UPC on two releases | Rules: ISO 3901 structure, GTIN mod-10 |
| Credits | No writer or artist; a producer missing when the rest of the release credits one; one person spelled several ways | Rules now, Claude with MusicBrainz evidence next |
| Splits | Writer or master shares that don't add to 100%; share holders who aren't credited writers | Rules, rounding tolerant |
| Rights | One ISRC attached to different recordings; covers with no original writer | Rules |
| Consistency | Release date, label or type that disagree within one release; one recording with two titles | Rules now, MusicBrainz lookup and Claude next |

Things it deliberately does **not** flag:

- **A single and its album sharing one ISRC.** If it's the same recording, that's correct. The agent compares title, artist and duration, marks those as verified, and only flags an ISRC shared by *different* recordings.
- **Splits like 33.33 / 33.33 / 33.33.** Rounding isn't an error.

And one thing it won't do: guess a corrected ISRC. ISRCs have no check digit, so a malformed one goes back to the partner instead of being "fixed".

## How it decides what to trust

Every flag carries its evidence and a confidence label, and one rule decides where it goes:

| Route | When | Example from the demo |
|---|---|---|
| auto-fix | Mechanical and certain | `us-qx9-25-04223` becomes `USQX92504223` |
| report | Certain, but the partner has to supply the fix | UPC on *Moon Safari* has check digit 8, should be 4 |
| human review | Medium or low confidence | "K. Parker" may be "Kevin Parker" |
| verified | Looked suspicious, checked out fine | A single and its album sharing one ISRC |

Cheap, certain rules run first. Claude (next milestone) only handles what needs judgment, and anything it isn't sure about goes to a person along with the evidence.

## Run it

Needs Python 3.10 or newer.

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python -m catalogqa
```

No API key or network needed: everything the demo uses is in `data/`. Results go to `out/`:

| File | What's in it |
|---|---|
| `flags.csv` | Every flag with its evidence, confidence, suggested fix and route |
| `human_review.csv` | The flags a person should decide |
| `auto_fixes.csv` | Safe mechanical fixes |
| `scorecard.md` | Caught vs planted, false alarms, stress test |

Other commands:

- Rebuild the demo catalogs from MusicBrainz: `python -m catalogqa build-data --online` (a few minutes; MusicBrainz allows about one request per second, and every response is cached in `data/mb_cache/`)
- Run the unit tests: `pip install pytest && python -m pytest -q`

## The data, and what's synthetic

- **Recordings are real.** Titles, ISRCs, UPCs, writers, producers and release dates come from [MusicBrainz](https://musicbrainz.org), whose core data is CC0.
- **Partners are fictional:** Saguaro Static Records (indie label), Night Drive Collective (producer collective) and a simulated self-release account for Tame Impala.
- **Synthetic:** writer and master splits (MusicBrainz has none), 28-day streams and saves, and every planted error. Nothing here says anything about the real artists' metadata.
- **Clean by construction.** The builder keeps only tracks with complete public data, so the clean catalogs raise zero flags and any flag on an untouched row counts as a false alarm.
- **Answer key.** `data/answer_key.csv` lists every planted error. The agent never reads it; only the scorer does.

## What's next (by Dec 14)

1. MusicBrainz consistency check: look up each ISRC, compare title, artists and date, and let Claude judge the ambiguous differences.
2. Claude name matching with evidence and a confidence label, plus a plain-English fix list per partner.
3. Partner review page (HTML): catalog health score, top issues ranked by streams at risk.
4. My own catalog as Velvet Ripple, added as a real fourth partner.

## Repo map

```
catalogqa/
  checks/          one module per check, plus the shared ISRC-reuse logic
  build/           builds the demo catalogs and plants the errors
  musicbrainz.py   rate-limited, cached MusicBrainz client
  identifiers.py   ISRC and UPC/EAN validation
  names.py         name and title matching
  score.py         caught, missed and false alarms vs the answer key
  evaluate.py      the stress test
data/
  catalogs/        partner submissions (the agent's input)
  truth/           clean versions, used only for scoring
  performance/     synthetic streams and saves
  answer_key.csv   every planted error
  mb_cache/        cached MusicBrainz responses
tests/             unit tests for the rules
```

## About

I'm Vrish, an AI in Business student at ASU with a minor in popular music. I write, record, mix and master my own music as Velvet Ripple, so the metadata side of releasing isn't abstract to me. Built with Claude as a coding partner.
