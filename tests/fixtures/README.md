# Test fixtures

Tiny hand-made files in the format of the real ones (see `docs/reference/file-formats/`). They never come from a real download: every row was written for a test. A CSV can't hold comments, so what each part covers is listed here; change a fixture only together with this list and the tests that use it.

## trains_sample.csv

One IstDaten file, 22 columns, 26 rows, mostly of operating day 24.11.2026 (two journeys have another day, see the table). Each journey (`FAHRT_BEZEICHNER`) covers one case:

| Journey | Rows | What it covers |
| --- | --- | --- |
| `test:s12` | 7 | The main journey, S12 Winterthur - Zürich - Brugg: first stop without arrival, a 9-digit BPUIC (Stadelhofen), delays of 4:10, exactly 3:00 and 2:59 min (`REAL`), an unconfirmed `PROGNOSE` arrival, a foreign stop (dropped), a cancelled last stop (Brugg, `UNBEKANNT`). |
| `test:bern-s1` | 2 | An S-Bahn that never calls at Zürich: dropped by the region filter. |
| `test:ic` | 2 | An InterCity through Zürich HB: dropped, not S-Bahn. |
| `test:bus` | 2 | A bus (`PRODUKT_ID = Bus`): dropped, and not kept in the staged layer either. |
| `test:s-midnight` | 2 | Line written only as `S`; times after midnight (25.11) on operating day 24.11. |
| `test:sn1` | 2 | Night S-Bahn (category `SN`), kept with the region; operating day 21.11.2026. |
| `test:cancelled-only` | 1 | A single cancelled row without category: dropped. |
| `test:s-rules` | 6 | The label rules: a pass-through stop (no label), an actual time dated a day off (about -1440 min, implausible), exactly +6 h and exactly -15 min (still plausible), -16 min (implausible). |
| `test:s-dst` | 2 | The October clock change (operating day 24.10.2026): 25.10.2026 02:10 and 02:30 local exist twice, so they get no UTC time and no label. |

Tests that need a variant build it from this file in a temporary folder instead of adding rows here, e.g. a file without the `SLOID` column, shuffled rows, or the March clock change.

## weather_sample.csv

One MeteoSwiss hourly file of station SMA: the real header (34 parameters), 3 hours of 24.11.2026 (07:00 to 09:00 UTC) in shuffled order, with empty fields and parameters that SMA doesn't measure.
