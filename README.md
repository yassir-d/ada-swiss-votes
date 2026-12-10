# Calling a Swiss vote early

Using only how each municipality voted in the past, how accurately can the national result of a Swiss federal vote be predicted once the first 10–20% of municipalities have reported? This project compresses the municipal results of all federal votes since 1981 with PCA, then compares Ridge regression, k-nearest neighbours and a Gaussian process at projecting the national yes-share from partial counts.

Ali Yassir Dhina — Advanced Data Analytics, HEC Lausanne, autumn 2026.

## Install

Python 3.10 or newer, then:

    pip install -r requirements.txt

## Run, in this order

| Step | Command | Time | Produces |
|---|---|---|---|
| 1. Get the data | `python code/01_get_data.py` | a few minutes | `data/processed/votes_municipal_long.csv.gz` |
| 2. Clean the data | `python code/02_clean_data.py` | about 10 seconds | `data/processed/votes_clean.csv.gz`, `data/processed/cleaning_log.csv` |
| 3. First look at the data | open `code/03_explore_data.ipynb` and run all cells | about 15 seconds | `figures/explore_1` to `explore_5` (.png) |

Later stages (PCA, projection, figures) will be added here as the project progresses.

## Data

Swiss Federal Statistical Office (FSO), real-time data on federal popular votes, published on [opendata.swiss](https://opendata.swiss/en/dataset/echtzeitdaten-am-abstimmungstag-zu-eidgenoessischen-abstimmungsvorlagen). Results of past votes are harmonised to today's municipalities. The raw files (about 370 MB) are not stored in this repository: step 1 downloads them into `data/raw/`. The processed table it builds, `data/processed/votes_municipal_long.csv.gz` (398 proposals × 2,117 municipalities, 1981–2026), is included.

Terms of use (opendata.swiss): open use, but commercial use requires the FSO's permission; this is a non-commercial university project. The exact terms are saved to `data/source_licence.json` by step 1.

## Tools declared

Code written with the help of Claude (Anthropic) is marked in each file's header and listed in the paper's appendix.
