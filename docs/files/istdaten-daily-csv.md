# File type: IstDaten daily CSV

The structure and logic of one daily IstDaten v2 file (`<YYYY-MM-DD>_istdaten.csv`), as found
when inspecting real files. Dataset background (what the columns mean, status values, licence):
[../data/istdaten.md](../data/istdaten.md). Numbers marked "e.g." were measured on one day
(2026-11-24) and only give the order of magnitude.

## Format

- UTF-8, `;`-separated, no quoting, one header line, 22 columns.
- Large: e.g. ~670 MB and ~2.6 million rows (~150,000 journeys) for one weekday. Read it lazily
  or in a database engine, not all at once into memory.
- Every value is text in the file. Let a reader infer types and it will guess `BPUIC` as an
  integer from the first rows, then fail on foreign IDs like `1300142LUINO1` further down: read
  all columns as text and convert explicitly.

## Logic of the rows

- One row = one stop of one journey. A journey is all rows with the same `FAHRT_BEZEICHNER`
  (unique only together with `BETRIEBSTAG`).
- A file holds a single operating day: `BETRIEBSTAG` has one value.
- First stop of a journey: no arrival (`ANKUNFTSZEIT`, `AN_PROGNOSE`, `AN_PROGNOSE_STATUS`
  empty). Last stop: no departure. That is why ~6% of the time values are empty.
- All modes are in the same file. Rows per mode, e.g.: bus ~82%, tram ~10%, train ~7%, plus
  metro, rack railway (`Zahnradbahn`) and boat (`Schiff`) well under 1%.
- Foreign stops are included (e.g. German regional trains); Swiss stops (code starting with
  `85`) make up the large majority.

## Columns and their values

| Column | Empty | Values |
|---|---|---|
| `BETRIEBSTAG` | never | `DD.MM.YYYY`, one value per file |
| `FAHRT_BEZEICHNER` | never | several formats, e.g. `ch:1:sjyid:...` or `80:07____:3280:000` |
| `BETREIBER_ID` / `_ABK` / `_NAME` | never | ~140 operators, Swiss and foreign (`85:...`, `80:...`) |
| `PRODUKT_ID` | never | `Bus`, `BUS`, `Tram`, `Zug`, `Metro`, `Zahnradbahn`, `Schiff` |
| `LINIEN_ID` | never | technical key, mostly a number |
| `LINIEN_TEXT` | never | line shown to passengers: `1`, `S12`; some foreign trains combine category and line, e.g. `RERE7` |
| `UMLAUF_ID` | about half | only filled when the operator sends circulations |
| `VERKEHRSMITTEL_TEXT` | never | ~30 categories, most frequent `B` (bus), `T` (tram), `S`, `R`, `RE`, `IR`, `M` (metro) |
| `ZUSATZFAHRT_TF`, `FAELLT_AUS_TF`, `DURCHFAHRT_TF` | never in practice | `true` / `false` |
| `BPUIC` | never | 7 digits, 9 digits, rarely other formats (foreign) |
| `HALTESTELLEN_NAME` | very rarely | free text from the operator |
| `ANKUNFTSZEIT`, `ABFAHRTSZEIT` | first / last stop | `DD.MM.YYYY HH:MM` (16 characters) |
| `AN_PROGNOSE`, `AB_PROGNOSE` | first / last stop, cancelled stops | `DD.MM.YYYY HH:MM:SS` (19 characters) |
| `AN_PROGNOSE_STATUS`, `AB_PROGNOSE_STATUS` | first / last stop | `REAL`, `PROGNOSE`, `GESCHAETZT`, `UNBEKANNT` |
| `SLOID` | ~2% | `ch:1:sloid:<number>[:<area>:<platform>]` |

Typical status shares (arrivals, e.g.): `REAL` ~88%, `PROGNOSE` ~4%, `GESCHAETZT` ~1%,
`UNBEKANNT` ~1%, empty ~6% (first stops). For trains at Swiss stops `REAL` is higher (~95%).

## Things to watch out for

- **Spelling variants:** `Bus` and `BUS` are the same mode.
- **Unexpected mode:** the Forchbahn (S18 near Zürich) is reported as `PRODUKT_ID = Tram` with
  line `18`, not as a train.
- **Ambiguous line numbers:** `S5`, `S11`, ... exist in several regional S-Bahn networks; a line
  name alone doesn't identify a network.
- **Stop IDs:** 9-digit `BPUIC` is the 7-digit stop code plus 2 digits for the platform. Trains
  use 7-digit codes. The dataset allows a SLOID in `BPUIC`, but it didn't occur on the day
  inspected; SLOIDs were only in the `SLOID` column.
- **Times outside the operating day:** the time columns carry the calendar date. A file contains
  times from the previous evening (night and international trains) to the next morning.
- **No time zone** in the time strings; the daily rhythm (night break ~01:00-05:00, peaks around
  07:00 and 17:00) fits Swiss local time.
- **Cancellations** are per stop: a journey can be fully or partly cancelled. A cancelled stop
  has status `UNBEKANNT` and no actual time.
- **Precision:** scheduled times have minutes, actual times seconds, so a train 30 s after its
  scheduled minute is already 0.5 min "late".
- **Data errors** occur, e.g. actual times dated one day off (delay of about -1440 min) or
  arrivals tens of minutes before schedule. Check delay ranges before using them.
- **Missing journeys:** a journey without any real-time data is not in the file at all.
