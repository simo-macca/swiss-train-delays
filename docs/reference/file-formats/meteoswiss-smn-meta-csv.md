# File type: MeteoSwiss station list and data inventory CSV

Two metadata files of the automatic weather stations (SwissMetNet), as found on 2026-12-15: the station list `ogd-smn_meta_stations.csv` and the data inventory `ogd-smn_meta_datainventory.csv`. Both are assets of the collection itself in the STAC API ([../api/meteoswiss-stac.md](../api/meteoswiss-stac.md)). Dataset background: [../data/meteoswiss-weather.md](../data/meteoswiss-weather.md).

## At a glance

| | Station list | Data inventory |
| --- | --- | --- |
| Encoding, separator | Windows-1252 (accents such as `ü`), `;`, CRLF | ASCII in practice, `;`, CRLF |
| Columns | 24 | 6 |
| Rows | one per station, 158 | one per station and parameter, 19,546 |
| Missing values | empty fields | empty fields |

## Station list

| Column | Meaning | Example |
| --- | --- | --- |
| `station_abbr` | abbreviation, upper case (the station files use it in lower case) | `SMA` |
| `station_name` | name | `Zürich / Fluntern` |
| `station_canton` | canton | `ZH` |
| `station_wigos_id` | international station ID | `0-20000-0-06660` |
| `station_type_de` ... `_en` | station type in four languages | `Automatic weather stations - Measurement values` |
| `station_dataowner` | owner | `MeteoSchweiz` |
| `station_data_since` | first data, `dd.mm.yyyy` | `01.01.1864` |
| `station_height_masl` | height above sea level, m | `604.0` |
| `station_height_barometer_masl` | height of the barometer, m | `605.0` |
| `station_coordinates_lv95_east`, `_north` | LV95 coordinates, m | `2685223.0`, `1248410.0` |
| `station_coordinates_wgs84_lat`, `_lon` | latitude and longitude | `47.381003`, `8.567194` |
| `station_exposition_de` ... `_en` | where the station stands, four languages | `southern oriented slope` |
| `station_url_de` ... `_en` | the station's page | |

## Data inventory

| Column | Meaning | Example |
| --- | --- | --- |
| `station_abbr` | station | `SMA` |
| `parameter_shortname` | parameter code of any granularity: the second-to-last character gives the time step, e.g. `rre150h0` hourly, `rre150d0` daily | `rre150h0` |
| `meas_cat_nr` | measurement category | `1` |
| `data_since` | first value, `dd.mm.yyyy HH:MM` | `01.01.1981 00:00` |
| `data_till` | last value; empty while the station still measures it | `17.07.2007 06:00` |
| `owner` | data owner | `MeteoSchweiz` |

## Watch out for

- Stations measure very different sets of parameters: Uetliberg (`UEB`) only sunshine, Lachen / Galgenen (`LAC`) hourly only rain, temperature and humidity; the foehn index (`wcc006h0`) exists at a few stations only.
- A parameter can start years after the station (`SMA` snow depth since 14.05.2024) or stop (`SMA` soil temperature until 2007), so the station list alone doesn't tell what a station measures over a period.
