# `ogd-smn_sma_h_recent.csv`

Hourly values of the MeteoSwiss station SMA (Zürich / Fluntern) for the current year. Dataset
documentation: [../data/meteoswiss-weather.md](../data/meteoswiss-weather.md).

- Downloaded from:
  <https://data.geo.admin.ch/ch.meteoschweiz.ogd-smn/sma/ogd-smn_sma_h_recent.csv>, saved as
  `data/raw/ogd-smn_sma_h_recent.csv`. The file on the server changes every day (`recent`).
- Size: 1.1 MB.
- Format: `;`-separated, CRLF line endings, a header line, 36 columns. Documented as
  Windows-1252; this copy contains only ASCII characters. Empty field = missing.
- Content: 7,872 rows, one per hour, from `01.01.2026 00:00` to `24.11.2026 23:00`, no gaps.

## Time stamp

`reference_timestamp` is `dd.mm.yyyy HH:MM` in **UTC** and marks the **end** of the hour:
`24.11.2026 08:00` covers 07:10-08:00 UTC, i.e. 08:10-09:00 Swiss winter time (CET = UTC+1,
summer time CEST = UTC+2). The Swiss calendar day 24.11 (CET) is covered by the stamps
`24.11.2026 00:00` to `24.11.2026 23:00`.

## Columns

Meaning and unit from `ogd-smn_meta_parameters.csv`; range = minimum to maximum in this file;
"empty" = number of missing hours.

| Column | Meaning | Unit | Range | Empty |
|---|---|---|---|---|
| `station_abbr` | station abbreviation, always `SMA` | | | 0 |
| `reference_timestamp` | end of the hour, UTC | | | 0 |
| `tre200h0` | air temperature 2 m above ground, hourly mean | °C | -9.6 to 36.2 | 0 |
| `tre200hn` | air temperature 2 m, hourly minimum | °C | -10.1 to 35.7 | 0 |
| `tre200hx` | air temperature 2 m, hourly maximum | °C | -9.4 to 37.1 | 0 |
| `tre005h0` | air temperature 5 cm above grass, hourly mean | °C | -11.9 to 44.3 | 0 |
| `tre005hn` | air temperature 5 cm above grass, hourly minimum | °C | -12.2 to 44.0 | 0 |
| `ure200h0` | relative humidity 2 m, hourly mean | % | 14.4 to 100.0 | 0 |
| `pva200h0` | vapour pressure 2 m, hourly mean | hPa | 2.7 to 22.1 | 0 |
| `tde200h0` | dew point 2 m, hourly mean | °C | -10.9 to 19.1 | 0 |
| `prestah0` | pressure at station altitude (QFE), hourly mean | hPa | 919.0 to 965.9 | 0 |
| `pp0qffh0` | pressure reduced to sea level (QFF), hourly mean | hPa | 982.9 to 1031.1 | 0 |
| `pp0qnhh0` | pressure reduced to sea level, standard atmosphere (QNH), hourly mean | hPa | 982.6 to 1032.1 | 0 |
| `ppz700h0` | geopotential height of the 700 hPa level | gpm | | all |
| `ppz850h0` | geopotential height of the 850 hPa level | gpm | | all |
| `fkl010h1` | gust peak (1 s), hourly maximum | m/s | 0.3 to 25.3 | 7 |
| `dkl010h0` | wind direction, hourly mean | ° | 0 to 360 | 7 |
| `fkl010h0` | wind speed, hourly mean | m/s | 0.0 to 10.8 | 7 |
| `fu3010h0` | wind speed, hourly mean | km/h | 0.0 to 38.9 | 7 |
| `fu3010h1` | gust peak (1 s), hourly maximum | km/h | 1.1 to 91.1 | 7 |
| `fkl010h3` | gust peak (3 s), hourly maximum | m/s | 0.2 to 24.1 | 7 |
| `fu3010h3` | gust peak (3 s), hourly maximum | km/h | 0.7 to 86.8 | 7 |
| `wcc006h0` | foehn index, hour value | min | 0 to 50 | 9 |
| `fve010h0` | wind speed vectorial, hourly mean | m/s | | all |
| `rre150h0` | precipitation, hourly total | mm | 0.0 to 30.8 | 0 |
| `htoauths` | snow depth (automatic), current value | cm | 0 to 21 | 2 |
| `gre000h0` | global radiation, hourly mean | W/m² | 0 to 1001 | 0 |
| `oli000h0` | longwave incoming radiation, hourly mean | W/m² | 194 to 441 | 0 |
| `olo000h0` | longwave outgoing radiation, hourly mean | W/m² | | all |
| `osr000h0` | shortwave reflected radiation, hourly mean | W/m² | | all |
| `ods000h0` | diffuse radiation, hourly mean | W/m² | | all |
| `sre000h0` | sunshine duration, hourly total | min | 0 to 60 | 0 |
| `erefaoh0` | reference evaporation (FAO), hourly total | mm/h | -0.03 to 0.812 | 7 |
| `tso005hs` | soil temperature at 5 cm depth, current value | °C | | all |
| `tso010hs` | soil temperature at 10 cm depth, current value | °C | | all |
| `tso020hs` | soil temperature at 20 cm depth, current value | °C | | all |

Nine columns are completely empty: these parameters are not measured at SMA.
