"""
Stage 1 - Download the municipal results of every Swiss federal vote.

Source
    Swiss Federal Statistical Office (FSO), "Real-time data on federal popular
    votes", published on opendata.swiss (dataset id below). One JSON file per
    voting day since 14 June 1981. Results of past votes are harmonised to the
    current municipal structure.

What this script does
    1. Asks the opendata.swiss catalogue (CKAN API) for the list of files.
    2. Downloads each file into data/raw/ (files already there are skipped,
       so running the script again is quick).
    3. Writes one row per (proposal, municipality) to
       data/processed/votes_municipal_long.csv.gz
    4. Prints a summary and a sanity check: the national yes-share rebuilt
       from the municipalities, compared with the official national figure.

How to run (from the project folder)
    pip install requests pandas        # only if they are missing
    python code/01_get_data.py

Running time: a few minutes (a few hundred files to download).

Attribution: written by Claude (Anthropic) at the student's request ("a script
that downloads all FSO federal vote files from opendata.swiss and builds a
municipality-level table"). Declared in the paper's appendix.
"""

import json
import sys
import time
from pathlib import Path

import pandas as pd
import requests

DATASET_ID = "echtzeitdaten-am-abstimmungstag-zu-eidgenoessischen-abstimmungsvorlagen"
CKAN_URL = "https://ckan.opendata.swiss/api/3/action/package_show"
HEADERS = {"User-Agent": "UNIL student project (Advanced Data Analytics)"}

# Folders: the script lives in code/, the data goes to data/ next to it.
HERE = Path(__file__).resolve().parent
ROOT = HERE.parent if HERE.name == "code" else HERE
RAW_DIR = ROOT / "data" / "raw"
OUT_DIR = ROOT / "data" / "processed"
OUT_FILE = OUT_DIR / "votes_municipal_long.csv.gz"
LICENCE_FILE = ROOT / "data" / "source_licence.json"


# ---------------------------------------------------------------- download --

def get_with_retries(url, params=None, tries=3, timeout=60):
    """GET a URL, retrying a couple of times if the server hiccups."""
    for attempt in range(1, tries + 1):
        try:
            resp = requests.get(url, params=params, headers=HEADERS, timeout=timeout)
            resp.raise_for_status()
            return resp
        except requests.RequestException as err:
            if attempt == tries:
                raise
            print(f"     retry {attempt}/{tries - 1} after error: {err}")
            time.sleep(2 * attempt)


def list_resources():
    """Ask opendata.swiss for the dataset's files and keep the JSON ones.

    Returns the list of files (id + url) and the licence information,
    which the README must state (Requirement 4.15).
    """
    package = get_with_retries(CKAN_URL, params={"id": DATASET_ID}).json()["result"]
    files = []
    for res in package.get("resources", []):
        url = res.get("download_url") or res.get("url") or ""
        fmt = (res.get("format") or "").lower()
        if url and ("json" in fmt or url.lower().endswith(".json")):
            files.append({"id": res["id"], "url": url})
    first = next((r for r in package.get("resources", []) if r.get("id") == files[0]["id"]), {}) if files else {}
    licence = {
        "dataset": DATASET_ID,
        "publisher": "Swiss Federal Statistical Office (FSO)",
        "landing_page": f"https://opendata.swiss/en/dataset/{DATASET_ID}",
        "package_licence": package.get("license_title") or package.get("license_id"),
        "resource_licence": first.get("license"),
        "resource_rights": first.get("rights"),
    }
    return files, licence


def download_all(files):
    """Save every file as data/raw/<resource id>.json, skipping existing ones."""
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    failed = 0
    for i, f in enumerate(files, 1):
        path = RAW_DIR / f"{f['id']}.json"
        if path.exists() and path.stat().st_size > 0:
            continue
        print(f"     [{i}/{len(files)}] {f['url']}")
        try:
            path.write_bytes(get_with_retries(f["url"], timeout=120).content)
        except requests.RequestException as err:
            failed += 1
            print(f"     FAILED, skipped: {err}")
        time.sleep(0.2)  # be polite to the server
    return failed


# ------------------------------------------------------------------- parse --

def iter_units(node, canton=(None, None)):
    """Walk one proposal and yield (level, unit, canton) for every
    municipality ('gemeinde') and Zurich counting circle ('zaehlkreis').

    Walking the whole tree (instead of assuming exact key positions) keeps
    the parser working if a file nests districts and municipalities
    slightly differently.
    """
    if isinstance(node, list):
        for item in node:
            yield from iter_units(item, canton)
    elif isinstance(node, dict):
        for key, value in node.items():
            if key == "kantone" and isinstance(value, list):
                for kanton in value:
                    if isinstance(kanton, dict):
                        here = (kanton.get("geoLevelnummer"), kanton.get("geoLevelname"))
                        yield from iter_units(kanton, here)
            elif key in ("gemeinden", "zaehlkreise") and isinstance(value, list):
                level = "gemeinde" if key == "gemeinden" else "zaehlkreis"
                for unit in value:
                    if isinstance(unit, dict):
                        yield level, unit, canton
            elif key != "resultat" and isinstance(value, (dict, list)):
                yield from iter_units(value, canton)


def rows_from_file(doc):
    """One row per (proposal, municipality or counting circle) in one file."""
    rows = []
    for v in (doc.get("schweiz") or {}).get("vorlagen") or []:
        titles = {t.get("langKey"): t.get("text") for t in v.get("vorlagenTitel") or []}
        national = v.get("resultat") or {}
        meta = {
            "vote_date": doc.get("abstimmtag"),
            "file_timestamp": doc.get("timestamp"),
            "proposal_id": v.get("vorlagenId"),
            "title_de": titles.get("de"),
            "title_fr": titles.get("fr"),
            "proposal_type": v.get("vorlagenArtId"),
            "main_proposal_id": v.get("hauptvorlagenId"),
            "double_majority": v.get("doppeltesMehr"),
            "accepted": v.get("vorlageAngenommen"),
            "national_yes_pct": national.get("jaStimmenInProzent"),
        }
        for level, unit, (canton_id, canton_name) in iter_units(v):
            r = unit.get("resultat") or {}
            rows.append({
                **meta,
                "level": level,
                "canton_id": canton_id,
                "canton": canton_name,
                "geo_id": unit.get("geoLevelnummer"),
                "name": unit.get("geoLevelname"),
                "parent_id": unit.get("geoLevelParentnummer"),
                "yes": r.get("jaStimmenAbsolut"),
                "no": r.get("neinStimmenAbsolut"),
                "valid": r.get("gueltigeStimmen"),
                "ballots": r.get("eingelegteStimmzettel"),
                "eligible": r.get("anzahlStimmberechtigte"),
                "yes_pct": r.get("jaStimmenInProzent"),
                "turnout_pct": r.get("stimmbeteiligungInProzent"),
                "fully_counted": r.get("gebietAusgezaehlt"),
            })
    return rows


def build_table():
    """Parse every file in data/raw/ into one long table."""
    rows, unreadable = [], []
    paths = sorted(RAW_DIR.glob("*.json"))
    for path in paths:
        try:
            doc = json.loads(path.read_bytes().decode("utf-8-sig"))
        except (ValueError, UnicodeDecodeError):
            unreadable.append(path.name)
            continue
        if not isinstance(doc, dict) or "schweiz" not in doc:
            unreadable.append(path.name)
            continue
        rows.extend(rows_from_file(doc))

    df = pd.DataFrame(rows)
    if df.empty:
        return df, unreadable, len(paths)

    # The same unit can be reached twice (e.g. through a district), and a vote
    # could appear in two files: keep one row, from the most recent file.
    df = (df.sort_values("file_timestamp", ascending=False, na_position="last")
            .drop_duplicates(subset=["vote_date", "proposal_id", "level", "geo_id"])
            .sort_values(["vote_date", "proposal_id", "level", "geo_id"])
            .reset_index(drop=True))
    df["vote_date"] = pd.to_datetime(df["vote_date"], format="%Y%m%d", errors="coerce")
    numeric = ["yes", "no", "valid", "ballots", "eligible",
               "yes_pct", "turnout_pct", "national_yes_pct"]
    df[numeric] = df[numeric].apply(pd.to_numeric, errors="coerce")
    return df, unreadable, len(paths)


# ----------------------------------------------------------------- summary --

def summarise(df, unreadable, n_files):
    """Print what was downloaded, plus a check that the parsing is right."""
    print(f"files read: {n_files - len(unreadable)} of {n_files}"
          + (f"   (unreadable: {len(unreadable)}, e.g. {unreadable[:3]})" if unreadable else ""))
    if df.empty:
        print("No municipality rows found - send this output to Claude.")
        return
    munis = df[df["level"] == "gemeinde"]
    last_day = munis["vote_date"].max()
    last = munis[munis["vote_date"] == last_day]
    print(f"voting days: {munis['vote_date'].nunique()}"
          f"   ({munis['vote_date'].min():%d.%m.%Y} to {last_day:%d.%m.%Y})")
    print(f"proposals: {munis['proposal_id'].nunique()}"
          f"   (since 2010: {munis.loc[munis['vote_date'] >= '2010-01-01', 'proposal_id'].nunique()})")
    print(f"municipalities in the latest vote: {last['geo_id'].nunique()}")
    print(f"rows in the table: {len(df):,}")
    missing_canton = munis["canton_id"].isna().mean()
    if missing_canton > 0:
        print(f"note: {missing_canton:.0%} of municipality rows have no canton attached")

    # Sanity check: rebuild each national yes-share from the municipalities.
    agg = munis.groupby("proposal_id").agg(
        yes=("yes", "sum"), valid=("valid", "sum"),
        official=("national_yes_pct", "first"))
    agg["rebuilt"] = 100 * agg["yes"] / agg["valid"]
    gap = (agg["rebuilt"] - agg["official"]).abs().dropna()
    if len(gap):
        print(f"check - national yes-share rebuilt from municipalities vs official: "
              f"median gap {gap.median():.2f} pts, max {gap.max():.2f} pts")

    print(f"\nlatest voting day ({last_day:%d.%m.%Y}):")
    for _, r in last.drop_duplicates("proposal_id").iterrows():
        title = r["title_fr"] or r["title_de"] or f"proposal {r['proposal_id']}"
        print(f"  - {title}: {r['national_yes_pct']}% yes")


# -------------------------------------------------------------------- main --

def main():
    print("1/3  asking opendata.swiss for the list of files ...")
    try:
        files, licence = list_resources()
    except (requests.RequestException, KeyError, ValueError) as err:
        sys.exit(f"Could not get the file list from opendata.swiss ({err}). "
                 "Check the internet connection and try again.")
    print(f"     {len(files)} JSON files listed")
    LICENCE_FILE.parent.mkdir(parents=True, exist_ok=True)
    LICENCE_FILE.write_text(json.dumps(licence, indent=2, ensure_ascii=False), encoding="utf-8")

    print("2/3  downloading (files already in data/raw/ are skipped) ...")
    failed = download_all(files)
    if failed:
        print(f"     {failed} downloads failed - run the script again to retry them")

    print("3/3  building the municipality table ...")
    df, unreadable, n_files = build_table()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    df.to_csv(OUT_FILE, index=False, compression="gzip")
    print(f"     saved {OUT_FILE.relative_to(ROOT)}\n")
    summarise(df, unreadable, n_files)


if __name__ == "__main__":
    main()
