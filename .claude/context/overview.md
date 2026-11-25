# Overview

## Data flow

```
data/raw/<day>_istdaten.csv  --ingest.py-->  data/processed/<day>_zurich_sbahn.parquet
data/raw/ogd-smn_sma_h_recent.csv  (read directly in notebooks for now)
```

## Folder map

- `src/swiss_train_delays/ingest.py`: reads one daily IstDaten CSV lazily, keeps S-Bahn trains
  that call at a City of Zürich station (only their Swiss stops), normalises the stop ID to the
  7-digit BPUIC, parses times, renames columns to English, writes Parquet.
- `notebooks/01_explore_istdaten.ipynb`: first look at the train data.
- `notebooks/02_explore_weather.ipynb`: first look at the MeteoSwiss hourly file.
- `tests/`: pytest tests; `tests/fixtures/` holds tiny hand-made CSV samples.
- `data/raw/`, `data/processed/`: git-ignored data.
- `NOTES.md`: findings about the data and open questions for the user.
