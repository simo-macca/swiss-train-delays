# File type: IstDaten daily CSV

The structure and logic of one daily IstDaten v2 file (`<YYYY-MM-DD>_istdaten.csv`), as found when inspecting real files: six consecutive days, 20 to 25 November 2026 (Friday to Wednesday). Dataset background (what the columns mean, status values, licence): [../data/istdaten.md](../data/istdaten.md). Numbers are ranges over these six days and only give the order of magnitude.

## At a glance

| | |
| --- | --- |
| Encoding, separator | UTF-8, `;`, no quoting, LF line endings |
| Columns | 22 (21 before 2025-10-13, without `SLOID`), all text |
| Rows | one stop of one journey; ~1.7 million (Sunday) to ~2.6 million (weekday) |
| Size | ~430 MB (Sunday) to ~690 MB (weekday) |
| Times | `DD.MM.YYYY HH:MM[:SS]`, no time zone (fits Swiss local time) |
| Read it | lazily, all columns as text, then convert |

## Format

- UTF-8, `;`-separated, no quoting, LF line endings, one header line, 22 columns. The header was identical on all six days. Older files have only 21 columns: the `SLOID` column is missing from 2025-07-13 (the first v2 day in the monthly archive) to 2025-10-12 and present from 2025-10-13 on (checked on the first line of every archived day of October 2025 and the first and last day of each other month up to October 2026).
- Large: a weekday is ~660-690 MB with ~2.6 million rows and ~155,000 journeys; a Saturday ~550 MB / 2.1 million rows, a Sunday ~430 MB / 1.7 million rows. Read it lazily or in a database engine, not all at once into memory.
- Every value is text in the file. Let a reader infer types and it will guess `BPUIC` as an integer from the first rows, then fail on foreign IDs like `1300142LUINO1` further down: read all columns as text and convert explicitly.

## Logic of the rows

- One row = one stop of one journey. A journey is all rows with the same `FAHRT_BEZEICHNER` (unique only together with `BETRIEBSTAG`).
- A file holds a single operating day: `BETRIEBSTAG` has one value.
- First stop of a journey: no arrival (`ANKUNFTSZEIT`, `AN_PROGNOSE`, `AN_PROGNOSE_STATUS` empty). Last stop: no departure. That is why ~6% of the time values are empty. This holds for all but at most ~170 rows per day; a few journeys have a single stop.
- All modes are in the same file. Rows per mode: bus ~80-83% (`Bus` and `BUS` together), tram ~10%, train ~7% on weekdays (~8% on Saturday, ~10% on Sunday, when fewer buses run), plus metro, rack railway (`Zahnradbahn`) and boat (`Schiff`) well under 1%.
- Foreign stops are included (e.g. German regional trains); Swiss stops (code starting with `85`) are ~98.5% of the rows.

## Columns and their values

| Column | Empty | Values |
| --- | --- | --- |
| `BETRIEBSTAG` | never | `DD.MM.YYYY`, one value per file |
| `FAHRT_BEZEICHNER` | never | several formats: `ch:1:sjyid:...` (more than half of the rows), `85:801:...`, `80:07____:3280:000`, ... |
| `BETREIBER_ID` / `_ABK` / `_NAME` | never | ~145-150 operators, Swiss and foreign (`85:...`, `80:...`) |
| `PRODUKT_ID` | never | `Bus`, `BUS`, `Tram`, `Zug`, `Metro`, `Zahnradbahn`, `Schiff` |
| `LINIEN_ID` | never | technical key, mostly a number |
| `LINIEN_TEXT` | almost never (see cancellations below) | line shown to passengers: `1`, `S12`; sometimes only the category without a number (`S`, e.g. some SBB and RhB S-Bahn journeys); some foreign trains combine category and line, e.g. `RERE7` |
| `UMLAUF_ID` | about half | only filled when the operator sends circulations |
| `VERKEHRSMITTEL_TEXT` | almost never (see cancellations below) | ~28-31 categories, most frequent `B` (bus), `T` (tram), `S`, `R`, `RE`, `IR`, `M` (metro); also e.g. `BN` (night bus) and `SN` (night S-Bahn) on weekend nights |
| `ZUSATZFAHRT_TF`, `FAELLT_AUS_TF`, `DURCHFAHRT_TF` | never in practice | `true` / `false` |
| `BPUIC` | never | 7 digits, 9 digits, rarely other formats (foreign) |
| `HALTESTELLEN_NAME` | very rarely | free text from the operator |
| `ANKUNFTSZEIT`, `ABFAHRTSZEIT` | first / last stop | `DD.MM.YYYY HH:MM` (16 characters) |
| `AN_PROGNOSE`, `AB_PROGNOSE` | first / last stop, status `UNBEKANNT`, cancelled stops (always for trains, about half for bus and tram) | `DD.MM.YYYY HH:MM:SS` (19 characters on all six days) |
| `AN_PROGNOSE_STATUS`, `AB_PROGNOSE_STATUS` | first / last stop | `REAL`, `PROGNOSE`, `GESCHAETZT`, `UNBEKANNT` |
| `SLOID` | ~2% (whole column missing before 2025-10-13) | `ch:1:sloid:<number>[:<area>:<platform>]` |

Status shares (arrivals): `REAL` ~88-90%, `PROGNOSE` ~3-4%, `GESCHAETZT` ~1%, `UNBEKANNT` ~1%, empty ~6% (first stops). For trains at Swiss stops `REAL` is higher (~93-96%, lowest on the weekend).

## Things to watch out for

- **Spelling variants:** `Bus` and `BUS` are the same mode.
- **Unexpected mode:** the Forchbahn (S18 near Zürich) is reported as `PRODUKT_ID = Tram` with line `18`, not as a train.
- **Ambiguous line numbers:** `S5`, `S11`, ... exist in several regional S-Bahn networks; a line name alone doesn't identify a network.
- **Stop IDs:** 9-digit `BPUIC` is the 7-digit stop code plus 2 digits for the platform. ~80% of the rows use 9 digits, ~20% 7 digits, a few hundred at most other formats; trains always use 7-digit codes. The dataset allows a SLOID in `BPUIC`, but it didn't occur on any of the six days; SLOIDs were only in the `SLOID` column.
- **Times outside the operating day:** the time columns carry the calendar date. A file contains times from the previous evening (night and international trains) to the next morning.
- **No time zone** in the time strings; the daily rhythm fits Swiss local time. On weekdays there is a night break ~01:00-05:00 and peaks around 07:00 and 17:00. On weekend nights (Friday to Saturday, Saturday to Sunday) night services run through the night, and Saturday and Sunday have no morning or evening peak.
- **Cancellations** are per stop: a journey can be fully or partly cancelled. What a cancelled stop looks like depends on the mode:
  - trains: always status `UNBEKANNT` and no actual time;
  - bus and tram: usually status `PROGNOSE` (sometimes `REAL`), and about half of them still have an actual time.

  A few cancelled SBB train rows per day (0-12) have no scheduled arrival or departure and no `LINIEN_TEXT` / `VERKEHRSMITTEL_TEXT`.
- **Precision:** scheduled times have minutes, actual times seconds, so a train 30 s after its scheduled minute is already 0.5 min "late".
- **Data errors** occur every day, often on the same lines: actual times dated one day off (delay of about -1440 min, ~11-17 train arrivals per day) and arrivals tens of minutes before schedule (~40-110 train arrivals per day more than 10 min early). Check delay ranges before using them. The largest real delay of a day was 80 min to 3 hours.
- **Missing journeys:** a journey without any real-time data is not in the file at all.
