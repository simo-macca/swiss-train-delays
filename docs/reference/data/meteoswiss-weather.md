# MeteoSwiss weather: SwissMetNet automatic weather stations

Measurements from about 160 automatic weather stations (the STAC collection says 158), every 10 minutes, also aggregated per hour, day, month and year.

## At a glance

| | |
| --- | --- |
| Publisher | MeteoSwiss |
| Content | measurements of about 160 automatic weather stations (SwissMetNet) |
| Granularity | 10 minutes, hour, day, month, year; one CSV per station, granularity and period |
| Time stamps | UTC; for 10-minute and hourly values the end of the interval |
| Where | data.geo.admin.ch, found through the STAC API |
| Access | open data, no key ([STAC API](../api/meteoswiss-stac.md)) |
| Licence | CC BY 4.0, "Source: MeteoSwiss" |

How to download it: [../api/meteoswiss-stac.md](../api/meteoswiss-stac.md). Structure of an hourly station file as found in practice: [../file-formats/meteoswiss-smn-hourly-csv.md](../file-formats/meteoswiss-smn-hourly-csv.md); of the station list and data inventory: [../file-formats/meteoswiss-smn-meta-csv.md](../file-formats/meteoswiss-smn-meta-csv.md).

## Files

One CSV per station and granularity, all parameters of the station in one file:

`ogd-smn_<station>_<granularity>[_<period>].csv`, e.g. `ogd-smn_sma_h_recent.csv`

| Granularity | Code | Periods |
| --- | --- | --- |
| 10 minutes | `t` | `historical_<decade>`, `recent`, `now` |
| hourly | `h` | `historical_<decade>` (station SMA: from 1980-1989), `recent`, `now` |
| daily | `d` | `historical`, `recent` |
| monthly | `m` | one file |
| yearly | `y` | one file |

| Period | Covers | Updated |
| --- | --- | --- |
| `historical` | start of measurement until 31 December of last year | once a year |
| `recent` | 1 January of this year until yesterday | daily, runs start at 01:00 and 10:00 UTC and take about an hour |
| `now` | yesterday 12:00 UTC until now | every 10 minutes |

So a `recent` file grows by one day each day, and on 1 January the past year moves into the `historical` file of the current decade.

Also available: one file with the latest values of all stations (<https://data.geo.admin.ch/ch.meteoschweiz.messwerte-aktuell/VQHA80.csv>, every 10 minutes) and a data inventory with start and end date per station and parameter (`ogd-smn_meta_datainventory.csv`).

## Format

- `;`-separated, decimal point `.`, encoding Windows-1252.
- Missing values are empty fields; a parameter not measured at a station is an empty column.
- Time stamps `dd.mm.yyyy HH:MM`, **all in UTC**.
- For `t` and `h` the time stamp is the **end** of the interval: hourly `16:00` = 15:10 to 16:00. For `d`, `m`, `y` it is the start. Daily precipitation and snow run from 06:00 to 05:50 UTC. Hourly values before 2018 used another scheme (`16:00` = 15:50 to 16:40).
- For hourly and daily values, MeteoSwiss recommends downloading that granularity instead of computing it from the 10-minute values.

## Parameter codes

The letter before the last character of a code gives the granularity: `s` or `z` ten minutes, `h` hour, `d` day, `m` month, `y` year (e.g. `tre200s0`, `rre150z0`, `tre200hx`, `htoauths`). Main hourly parameters (from `ogd-smn_meta_parameters.csv`):

| Code | Meaning | Unit |
| --- | --- | --- |
| `tre200h0` | air temperature 2 m above ground, hourly mean | °C |
| `tre200hn` / `tre200hx` | the same, hourly minimum / maximum | °C |
| `rre150h0` | precipitation, hourly total | mm |
| `fu3010h0` | wind speed, hourly mean | km/h |
| `fkl010h0` | wind speed, hourly mean | m/s |
| `fu3010h1` | gust peak (one second), hourly maximum | km/h |
| `htoauths` | snow depth (automatic), current value | cm |
| `sre000h0` | sunshine duration, hourly total | min |
| `ure200h0` | relative humidity 2 m above ground, hourly mean | % |

Every column of an hourly station file is explained in [../file-formats/meteoswiss-smn-hourly-csv.md](../file-formats/meteoswiss-smn-hourly-csv.md).

## Station SMA

From `ogd-smn_meta_stations.csv`: Zürich / Fluntern, canton ZH, WIGOS ID `0-20000-0-06660`, 604 m above sea level, WGS84 47.381003 N / 8.567194 E (LV95 2685223 / 1248410), data since 01.01.1864, on a south-facing slope.

## Licence and attribution

Open data under **CC BY 4.0**. Any reproduction must name the source as **"Source: MeteoSwiss"** and must not suggest that MeteoSwiss endorses the use. No warranty. Excessive download frequency or volume is forbidden and can get you blocked.

## Sources

Official pages, read 2026-11-25:

- Dataset docs: <https://opendatadocs.meteoswiss.ch/a-data-groundbased/a1-automatic-weather-stations>
- File formats, time stamps, update times: <https://opendatadocs.meteoswiss.ch/general/download>
- Parameter list: <https://data.geo.admin.ch/ch.meteoschweiz.ogd-smn/ogd-smn_meta_parameters.csv>
- Station list: <https://data.geo.admin.ch/ch.meteoschweiz.ogd-smn/ogd-smn_meta_stations.csv>
- Terms of use: <https://opendatadocs.meteoswiss.ch/general/terms-of-use>
