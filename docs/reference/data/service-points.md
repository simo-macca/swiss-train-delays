# Service points: where each stop is

The official list of Swiss public transport service points (stops, stations, operating points) of opentransportdata.swiss, dataset `service-point-v2`: number, name, place and height of each point. File structure: [../file-formats/service-point-csv.md](../file-formats/service-point-csv.md).

## At a glance

| | |
| --- | --- |
| Dataset | `service-point-v2` on opentransportdata.swiss |
| Files | three CSVs: points valid today, all versions, points valid in the timetable years |
| Updated | daily (the files on the dataset page were dated 2026-12-15 02:17 when checked on 2026-12-15) |
| Size | ~27 MB (today), ~68 MB (all versions) |
| Key | none needed: the files are linked on the dataset page |
| Place | Swiss LV95 (`lv95East`, `lv95North`, metres) and WGS84 (`wgs84East`, `wgs84North`) |

## Files

| File | Content |
| --- | --- |
| `actual-date-swiss-service-point.csv` | every service point valid today, one row each (61,452 rows on 2026-12-15) |
| `full-swiss-service-point.csv` | every version of every service point, with `validFrom` / `validTo` |
| `timetable-years-swiss-service-point.csv` | the versions valid in the current timetable years |

An older dataset, `service-points-actual-date` (one ZIP), was still listed on 2026-12-15 with files dated 2026-06-30, so it is no longer updated.

## Stop numbers

`number` is the 7-digit stop code, the same code as the stop ID (BPUIC) of the actual train data ([istdaten.md](istdaten.md#stop-ids-bpuic-and-sloid)): country code (`85` for Switzerland) plus 5 digits. The list also holds foreign points near the border (country codes 11, 12, 14 and others) and points that are not stops (`stopPoint` false). Each point has a SLOID (`sloid`, e.g. `ch:1:sloid:3000`).

## Place and height

- `lv95East` / `lv95North` are Swiss LV95 coordinates in metres (east around 2,480,000 to 2,840,000, north around 1,070,000 to 1,300,000 in Switzerland); the straight-line distance between two points is the usual Pythagoras over these two numbers.
- 1,958 points (3%) have no place (`hasGeolocation` false, empty coordinates) on 2026-12-15.
- `height` is metres above sea level; 16,116 points have 0, which means not recorded (the lowest point of Switzerland is 193 m).

## Licence and attribution

The opentransportdata.swiss terms of use apply, as for the train data ([istdaten.md](istdaten.md#licence-and-attribution)); the CKAN record of the dataset names no separate licence (checked 2026-12-15).

## Sources

Read and tried 2026-12-15:

- Dataset page: <https://data.opentransportdata.swiss/dataset/service-point-v2>
- CKAN record: `package_show?id=service-point-v2` (see [../api/opentransportdata-downloads.md](../api/opentransportdata-downloads.md#2-ckan-api-needs-a-key))
