# File type: service-point list CSV

The structure of `actual-date-swiss-service-point.csv` (every Swiss service point valid today), as found in the file of 2026-12-15. Dataset background: [../data/service-points.md](../data/service-points.md).

## At a glance

| | |
| --- | --- |
| Encoding, separator | UTF-8 with a byte-order mark, `;`, LF line endings |
| Columns | 56 |
| Rows | one per service point, 61,452 on 2026-12-15 (~27 MB) |
| Missing values | empty fields |
| Booleans | `true` / `false` |

## Format

- One header line. The first column name, `numberShort`, starts with the byte-order mark (U+FEFF) unless the reader strips it.
- Every value is text; numbers use a dot as decimal separator (`2683189.561`).

## Columns used for places

| Column | Meaning | Example (Zürich HB) |
| --- | --- | --- |
| `number` | 7-digit stop code: country code + 5 digits | `8503000` |
| `numberShort` | the 5-digit part | `3000` |
| `sloid` | Swiss location ID | `ch:1:sloid:3000` |
| `designationOfficial` | official name | `Zürich HB` |
| `lv95East`, `lv95North` | LV95 coordinates in metres | `2683189.561`, `1248065.978` |
| `wgs84East`, `wgs84North` | longitude and latitude in degrees | |
| `height` | metres above sea level; `0` means not recorded | `407.7` |
| `hasGeolocation` | whether the point has a place; if `false`, the coordinates are empty | `true` |
| `stopPoint` | whether passengers board there | `true` |
| `uicCountryCode` | country code (`85` Switzerland) | `85` |
| `validFrom`, `validTo` | validity of this version (`9999-12-31`: open-ended) | `2020-09-01`, `9999-12-31` |

The other columns describe the operator (`businessOrganisation...`), the canton, district and municipality, the operating point type, the means of transport and the editing dates.

## Watch out for

- `number` is unique in this file (one version per point); in `full-swiss-service-point.csv` a point appears once per version.
- A height of `0` is not sea level but a missing value (16,116 rows on 2026-12-15).
