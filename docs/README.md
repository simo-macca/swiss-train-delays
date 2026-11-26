# Documentation

Reference notes on the data sources, their APIs and the structure of their files. The data and
API notes are written from the official documentation (read 2026-11-25); places marked "tried"
were checked against the real services. The file type descriptions in `files/` come from
inspecting real files.

## Data sources

- [data/istdaten.md](data/istdaten.md): the train data (IstDaten v2 from opentransportdata.swiss):
  columns, status values, stop IDs, times, gaps, licence.
- [data/meteoswiss-weather.md](data/meteoswiss-weather.md): MeteoSwiss automatic weather stations:
  files, update times, UTC time stamps, parameters, station SMA, licence.

## APIs

- [api/opentransportdata-downloads.md](api/opentransportdata-downloads.md): downloading IstDaten
  files directly, via the CKAN API (key) or from the monthly archive.
- [api/meteoswiss-stac.md](api/meteoswiss-stac.md): finding and downloading weather files via
  the STAC API (no key).
- [api/gtfs-realtime.md](api/gtfs-realtime.md): planned timetable (GTFS static) and live delays
  (GTFS-RT, key).

## File types

The structure and logic of each type of file, its columns and the things to watch out for.

- [files/istdaten-daily-csv.md](files/istdaten-daily-csv.md): a daily IstDaten CSV.
- [files/meteoswiss-smn-hourly-csv.md](files/meteoswiss-smn-hourly-csv.md): an hourly MeteoSwiss
  station CSV.

Add a description only for a new type of file, not for every download.
