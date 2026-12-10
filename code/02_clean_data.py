"""
Stage 2 - Clean the vote table.

Reads   data/processed/votes_municipal_long.csv.gz   (made by 01_get_data.py)
Writes  data/processed/votes_clean.csv.gz            one row per municipality and proposal
        data/processed/cleaning_log.csv              what each step removed

Steps
  1. Drop Zurich's counting circles. They split the cities of Zurich and
     Winterthur, which are already in the table as municipalities.
  2. Drop the 15 non-geographic reporting units (Swiss abroad and postal votes,
     ids from 9000). They are not municipalities and appear only in some years.
  3. Drop the deciding questions ("question subsidiaire"). They ask which of an
     initiative and its counter-proposal you prefer, not yes or no.
Then add each proposal's national yes-share rebuilt from its municipalities:
this is the true result the projections are compared with.

How to run (from the project folder):  python code/02_clean_data.py

Attribution: written by Claude (Anthropic) at the student's request ("clean the
vote table and log each step"). Declared in the paper's appendix.
"""

from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent if HERE.name == "code" else HERE
IN_FILE = ROOT / "data" / "processed" / "votes_municipal_long.csv.gz"
OUT_FILE = ROOT / "data" / "processed" / "votes_clean.csv.gz"
LOG_FILE = ROOT / "data" / "processed" / "cleaning_log.csv"

DECIDING_QUESTION = 6   # FSO code (vorlagenArtId) for a deciding question
FIRST_PSEUDO_ID = 9000  # Swiss-abroad and postal-vote units have ids from 9000

df = pd.read_csv(IN_FILE, parse_dates=["vote_date"])
log = []


def record(step, data):
    """Remember how much data is left after each step."""
    log.append({"step": step, "rows": len(data),
                "proposals": data["proposal_id"].nunique(),
                "units": data["geo_id"].nunique()})


record("Downloaded table", df)
df = df[df["level"] == "gemeinde"]
record("Drop Zurich counting circles", df)
df = df[df["geo_id"] < FIRST_PSEUDO_ID]
record("Drop Swiss-abroad and postal-vote units", df)
df = df[df["proposal_type"] != DECIDING_QUESTION]
record("Drop deciding questions", df)

# Keep only the columns the next stages use.
df = df[["vote_date", "proposal_id", "title_fr", "proposal_type", "accepted",
         "double_majority", "national_yes_pct", "canton", "geo_id", "name",
         "yes", "valid", "eligible"]].copy()

# After these steps no counts should be missing (the only gaps were in the dropped units).
assert df[["yes", "valid", "eligible"]].notna().all().all(), "missing counts left"
assert (df["valid"] > 0).all(), "a municipality with no valid votes"

# The true national result = all municipal yes votes / all municipal valid votes.
totals = df.groupby("proposal_id")[["yes", "valid"]].transform("sum")
df["national_yes_rebuilt"] = 100 * totals["yes"] / totals["valid"]
df["yes_pct"] = 100 * df["yes"] / df["valid"]

df.to_csv(OUT_FILE, index=False, compression="gzip")
pd.DataFrame(log).to_csv(LOG_FILE, index=False)

# Summary
print(pd.DataFrame(log).to_string(index=False))
props = df.drop_duplicates("proposal_id")
gap = (props["national_yes_rebuilt"] - props["national_yes_pct"]).abs()
print(f"\nrebuilt vs official national yes-share: median gap {gap.median():.2f} pts, "
      f"{(gap > 0.5).sum()} proposals above 0.5 pts (max {gap.max():.2f})")
in_every_vote = df.groupby("geo_id")["proposal_id"].nunique() == props["proposal_id"].nunique()
print(f"municipalities present in every proposal: {in_every_vote.sum()} of {len(in_every_vote)}")
print(f"saved {OUT_FILE.relative_to(ROOT)} and {LOG_FILE.relative_to(ROOT)}")
