# Documentation

Reference notes on the data sources, their APIs and the downloaded files. The data and API notes
are written from the official documentation (read 2026-11-25); places marked "tried" were checked
against the real services. The file descriptions in `files/` were computed from the files
themselves.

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

## Downloaded files

One description per file in `data/raw/`: format, every column, value ranges, oddities.

- [files/2026-11-24_istdaten.md](files/2026-11-24_istdaten.md): one day of IstDaten.
- [files/ogd-smn_sma_h_recent.md](files/ogd-smn_sma_h_recent.md): hourly weather at Zürich /
  Fluntern, 2026 so far.

Add a file here for every new file downloaded.
