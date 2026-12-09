# File type: MeteoSwiss station CSV, hourly

The structure and logic of an hourly SwissMetNet station file (`ogd-smn_<station>_h_<period>.csv`, e.g. `ogd-smn_sma_h_recent.csv`), as found when inspecting real files. Dataset background (granularities, periods, update times, licence): [../data/meteoswiss-weather.md](../data/meteoswiss-weather.md).

## At a glance

| | |
| --- | --- |
| Encoding, separator | documented as Windows-1252, `;`, CRLF line endings |
| Columns | 36: `station_abbr`, `reference_timestamp`, 34 parameters |
| Rows | one per hour, ~8,760 per year (~1.2 MB) |
| Time stamp | `dd.mm.yyyy HH:MM` in UTC, the end of the hour |
| Missing values | empty fields; parameters a station doesn't measure are empty columns |

## Format

- `;`-separated, CRLF line endings, one header line. Documented as Windows-1252; the SMA file inspected was plain ASCII.
- Small: one row per hour, so a full year is ~8,760 rows and about 1.2 MB.
- Empty field = missing value. In the SMA file inspected, the hours were continuous, without gaps (the row exists even when values are missing).
- 36 columns: `station_abbr`, `reference_timestamp` and 34 parameters. The header was identical for the stations checked (SMA, ABO, KLO, BER); parameters a station doesn't measure are empty columns.

## Time stamp

`reference_timestamp` is `dd.mm.yyyy HH:MM` in **UTC** and marks the **end** of the hour: `24.11.2026 08:00` covers 07:10-08:00 UTC, i.e. 08:10-09:00 Swiss winter time (CET = UTC+1; summer time CEST = UTC+2). A Swiss calendar day in winter is covered by the stamps `00:00` to `23:00` UTC of the same date.

## Columns

Meaning and unit from `ogd-smn_meta_parameters.csv`.

| Column | Meaning | Unit |
| --- | --- | --- |
| `station_abbr` | station abbreviation, e.g. `SMA` | |
| `reference_timestamp` | end of the hour, UTC | |
| `tre200h0` | air temperature 2 m above ground, hourly mean | °C |
| `tre200hn` | air temperature 2 m, hourly minimum | °C |
| `tre200hx` | air temperature 2 m, hourly maximum | °C |
| `tre005h0` | air temperature 5 cm above grass, hourly mean | °C |
| `tre005hn` | air temperature 5 cm above grass, hourly minimum | °C |
| `ure200h0` | relative humidity 2 m, hourly mean | % |
| `pva200h0` | vapour pressure 2 m, hourly mean | hPa |
| `tde200h0` | dew point 2 m, hourly mean | °C |
| `prestah0` | pressure at station altitude (QFE), hourly mean | hPa |
| `pp0qffh0` | pressure reduced to sea level (QFF), hourly mean | hPa |
| `pp0qnhh0` | pressure reduced to sea level, standard atmosphere (QNH), hourly mean | hPa |
| `ppz700h0` | geopotential height of the 700 hPa level | gpm |
| `ppz850h0` | geopotential height of the 850 hPa level | gpm |
| `fkl010h1` | gust peak (1 s), hourly maximum | m/s |
| `dkl010h0` | wind direction, hourly mean | ° |
| `fkl010h0` | wind speed, hourly mean | m/s |
| `fu3010h0` | wind speed, hourly mean | km/h |
| `fu3010h1` | gust peak (1 s), hourly maximum | km/h |
| `fkl010h3` | gust peak (3 s), hourly maximum | m/s |
| `fu3010h3` | gust peak (3 s), hourly maximum | km/h |
| `wcc006h0` | foehn index, hour value | min |
| `fve010h0` | wind speed vectorial, hourly mean | m/s |
| `rre150h0` | precipitation, hourly total | mm |
| `htoauths` | snow depth (automatic), current value | cm |
| `gre000h0` | global radiation, hourly mean | W/m² |
| `oli000h0` | longwave incoming radiation, hourly mean | W/m² |
| `olo000h0` | longwave outgoing radiation, hourly mean | W/m² |
| `osr000h0` | shortwave reflected radiation, hourly mean | W/m² |
| `ods000h0` | diffuse radiation, hourly mean | W/m² |
| `sre000h0` | sunshine duration, hourly total | min |
| `erefaoh0` | reference evaporation (FAO), hourly total | mm/h |
| `tso005hs` | soil temperature at 5 cm depth, current value | °C |
| `tso010hs` | soil temperature at 10 cm depth, current value | °C |
| `tso020hs` | soil temperature at 20 cm depth, current value | °C |

Wind speed and gusts appear twice, in m/s (`fkl...`) and km/h (`fu3...`), with the same information.

## Things to watch out for

- **Empty columns depend on the station.** At SMA (Zürich / Fluntern) nine are always empty: `ppz700h0`, `ppz850h0`, `fve010h0`, `olo000h0`, `osr000h0`, `ods000h0`, `tso005hs`, `tso010hs`, `tso020hs`. Check the data inventory (`ogd-smn_meta_datainventory.csv`) for other stations.
- **Single missing hours** occur in otherwise complete columns (e.g. a few hours of wind or snow depth), so don't assume a column without gaps.
- **UTC vs local time:** join with data in Swiss local time only after converting, and remember the stamp is the end of the hour.
- **Number formats differ by column:** in the SMA file sunshine minutes, snow depth, wind direction, foehn index and radiation are written as integers, the others with decimals (`parameter_decimals` / `parameter_datatype` in the parameter list).
