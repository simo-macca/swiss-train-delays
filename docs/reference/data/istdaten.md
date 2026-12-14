# IstDaten (actual data v2), opentransportdata.swiss

The scheduled and actual (or last forecast) times of every stop of every public transport journey in Switzerland with real-time data, one CSV per operating day.

## At a glance

| | |
| --- | --- |
| Publisher | "Echtzeitdaten – CUS" (Geschäftsstelle SKI), on opentransportdata.swiss |
| Content | scheduled and actual (or last forecast) times of every stop of every public transport journey in Switzerland with real-time data, plus foreign stops (journeys without real-time data are missing) |
| Granularity | one CSV per operating day, one row per stop of a journey |
| Format version | v2, since 13 July 2025 |
| Where | the dataset page (about the last 50 days) and monthly ZIP archives |
| Access | no registration for the files |
| Licence | opentransportdata.swiss terms of use; cite opentransportdata.swiss as the source |

How to download it: [../api/opentransportdata-downloads.md](../api/opentransportdata-downloads.md). Structure of a daily file as found in practice: [../file-formats/istdaten-daily-csv.md](../file-formats/istdaten-daily-csv.md).

## The dataset

- Publisher "Echtzeitdaten – CUS", organisation Geschäftsstelle SKI, contact `opendata@sbb.ch`.
- Version 2 since July 2025 (the cookbook says 13 July 2025, the dataset record was created 28 July 2025). Compared with v1 it also contains foreign stops (BPUIC not starting with `85`) and stops whose BPUIC is a SLOID.
- One file per operating day, named `YYYY-MM-DD_IstDaten.csv` (the download URL uses lowercase `_istdaten.csv`). The dataset page lists about the last 50 days; older days are in monthly ZIP archives. How long a daily file stays on the dataset page is not documented.
- Not documented: the time the daily file is published, the delimiter and the encoding.

## Columns

One row per stop of a journey; the journey is the set of rows with the same `FAHRT_BEZEICHNER` on the same `BETRIEBSTAG`.

| Column | Translation | Type | Meaning |
| --- | --- | --- | --- |
| `BETRIEBSTAG` | operating day | `DD.MM.YYYY` | operating day of the journey |
| `FAHRT_BEZEICHNER` | journey identifier | string | journey ID, e.g. `ch:1:sjyid:100060:SKI-280` (Swiss Journey ID, unique only together with the operating day) or older formats like `85:81:20920:001` |
| `BETREIBER_ID` | operator ID | string | country code + business organisation number, e.g. `85:81` |
| `BETREIBER_ABK` | operator abbreviation | string | e.g. `ASM-snb`, derived from the operator ID |
| `BETREIBER_NAME` | operator name | string | e.g. `Aare Seeland mobil (snb)` |
| `PRODUKT_ID` | product | enum | mode: `Zug` (train), `Bus`, `Tram`, `Schiff` (boat), ... |
| `LINIEN_ID` | line ID | string | technical line key, not for display |
| `LINIEN_TEXT` | line text | string | line as shown to passengers, e.g. `S29` |
| `UMLAUF_ID` | circulation ID | string | vehicle circulation, only if the operator sends it |
| `VERKEHRSMITTEL_TEXT` | means of transport | string | category, e.g. `S` |
| `ZUSATZFAHRT_TF` | extra journey (true/false) | boolean | journey not in the timetable; null = false |
| `FAELLT_AUS_TF` | cancelled (true/false) | boolean | null = false. Partial cancellations and diversions are described in the cookbook, but no separate field is documented |
| `BPUIC` | stop ID | string | see below |
| `HALTESTELLEN_NAME` | stop name | string | as sent by the operator, not from the official stop register |
| `ANKUNFTSZEIT` | arrival time | `DD.MM.YYYY HH:MM` | scheduled arrival, rounded to minutes |
| `AN_PROGNOSE` | arrival forecast | `DD.MM.YYYY HH:MM:SS` | actual or forecast arrival, not rounded; seconds can be missing if the operator rounds |
| `AN_PROGNOSE_STATUS` | arrival forecast status | enum | how reliable `AN_PROGNOSE` is, see below |
| `ABFAHRTSZEIT` | departure time | `DD.MM.YYYY HH:MM` | scheduled departure, rounded to minutes |
| `AB_PROGNOSE` | departure forecast | `DD.MM.YYYY HH:MM:SS` | actual or forecast departure |
| `AB_PROGNOSE_STATUS` | departure forecast status | enum | how reliable `AB_PROGNOSE` is |
| `DURCHFAHRT_TF` | pass-through (true/false) | boolean | the vehicle passes this planned stop without stopping; null = false |
| `SLOID` | Swiss Location ID | string | e.g. `ch:1:sloid:77990:0:01`; filled from the official stop register where the operator didn't send one; the column is missing from files before 2025-10-13 |

The cookbook's example header starts with an extra `_id` column that is not in the field table.

## Status values

From the cookbook (VDV 454 semantics):

- `REAL`: the measured time at a stop already passed.
- `PROGNOSE`: a forecast; an empty status also means `PROGNOSE`.
- `GESCHAETZT`: estimated, because the real time was not available.
- `UNBEKANNT`: no forecast or actual time known for this stop or any earlier stop. With empty times it means the data could not be transmitted.

The cookbook warns that the analyses must be read knowing that the file contains "not real actual data, but rather the last known forecast or even only the scheduled data".

## Stop IDs (BPUIC and SLOID)

- 7 digits: country code (`85` = Switzerland) + 5-digit stop code, e.g. `8506038`.
- 9 digits: the 7-digit code + 2 digits for the platform or stop edge, e.g. `850300002`. The meaning of digits 8 and 9 is not publicly documented.
- SLOID (15+ characters), e.g. `ch:1:sloid:77990:0:01`.

## Times and operating day

- No time zone is documented.
- The time columns carry the calendar date of the stop, which can differ from the operating day: a journey of operating day 02.11 can have times on 03.11 after midnight (cookbook example).

## Known gaps

- Journeys without any real-time data are missing from the file entirely ("Wenn keine Echtzeitinformationen vorhanden waren, so fehlt die entsprechende Fahrt."). Counting them needs the planned timetable (GTFS, see [../api/gtfs-realtime.md](../api/gtfs-realtime.md)).
- Journeys crossing the border are cut, so some have a single stop.
- Departures at some stops are computed from the arrival plus a dwell time; departure before arrival and similar anomalies are explained case by case in the cookbook.

## Licence and attribution

The opentransportdata.swiss terms of use (no named licence like CC BY). File data needs no registration. Publications and analyses must cite **opentransportdata.swiss** as the source of the raw data, and processed data must be published under the user's own name. No warranty.

## Sources

Official pages, read 2026-11-25:

- Dataset page: <https://data.opentransportdata.swiss/dataset/ist-daten-v2>
- Cookbook (column reference, mostly in German): <https://opentransportdata.swiss/en/cookbook/actual-data/>
- Archive of older months: <https://archive.opentransportdata.swiss/actual_data_archive.htm>
- Terms of use: <https://opentransportdata.swiss/en/terms-of-use/>
