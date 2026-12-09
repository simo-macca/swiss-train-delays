# GTFS-Realtime and GTFS static: live delays and the planned timetable

- **GTFS static** is the planned timetable: every scheduled journey, including the ones missing from IstDaten because they had no real-time data.
- **GTFS-RT** is the live feed of delays for the next three hours.

## At a glance

| | GTFS static | GTFS-RT |
| --- | --- | --- |
| What | the planned timetable | live trip updates (delays) for the next three hours |
| Format | ZIP of CSV text files | Protocol Buffers |
| Key | no | yes (API "GTFS RT") |
| Updated | twice a week | every 30 seconds at most |
| Useful for | counting journeys missing from IstDaten, train numbers, stop details | the delays of journeys running now |

## GTFS static (planned timetable)

- One ZIP of CSV text files per publication, covering a timetable year (mid-December to mid-December; the 2026 timetable runs 14.12.2025 to 12.12.2026, so from 13.12.2026 the next year's timetable applies: look up its dataset on the portal).
- Published twice a week (Monday and Thursday, 09:00-10:00), no updates on public holidays. `trip_id` and `service_id` can change between publications.
- Download (no key), same pattern as IstDaten: `https://data.opentransportdata.swiss/dataset/3d2c18f9-9ef1-463f-a249-5c67604efd74/resource/<resource-uuid>/download/gtfs_fp2026_<YYYYMMDD>.zip`. Timetables of 2025 and older are in <https://archive.opentransportdata.swiss/>.
- Files: `agency.txt`, `calendar.txt`, `calendar_dates.txt`, `feed_info.txt`, `routes.txt`, `stop_times.txt`, `stops.txt`, `transfers.txt`, `trips.txt`, `frequencies.txt` (no `shapes.txt`).
- Useful details:
  - `trips.txt` `original_trip_id` holds the Swiss Journey ID, e.g. `ch:1:sjyid:100015:4185-001`; `trip_short_name` is the train number.
  - `stop_times.txt` times can go past `24:00`, counted from the operating day.
  - `stops.txt` `stop_id` is e.g. `8503054:0:1` (7-digit code + platform) or a SLOID.
  - `routes.txt` `route_type` uses extended types: S-Bahn `109`, IC `102`, bus `700`.

## GTFS-RT (live trip updates)

- Endpoint: `GET https://api.opentransportdata.swiss/la/gtfs-rt` (Protocol Buffers); `?format=JSON` exists but is only for testing and not standardised.
- Auth: API key from the API Manager (API "GTFS RT"), header `Authorization: Bearer <key>`; see [opentransportdata-downloads.md](opentransportdata-downloads.md#getting-a-key). Also send a `User-Agent`, allow redirects, accept compression.
- Content: one "trip update" per journey with changes in the next three hours: per stop `arrival.delay` / `departure.delay` in seconds (precision 0.1 min), `stop_id` (SLOID), `stop_sequence`. `Delay 0` means real time and on time; an update without stop updates means no real-time data.
- Freshness: cached for 30 seconds, so new data at most twice a minute.
- Limit: the cookbook says 2 requests per minute (sliding window), the limits page says 5 per minute. Plan for 2. Exceeding it returns `{"error": "Rate limit exceeded"}`.
- Each feed belongs to one GTFS static version (header `FeedVersion` = `feed_version` in `feed_info.txt`); always use the matching pair. `startDate` is the calendar day, not the operating day (a journey at `24:47:00` in GTFS static has `startTime 00:47:00`).
- Not published: vehicle positions.

```bash
curl -L -A "my-client" -H "Authorization: Bearer $OTD_GTFSRT_KEY" --compressed \
  -o gtfs_rt.pb "https://api.opentransportdata.swiss/la/gtfs-rt"
```

## Matching to IstDaten

The cookbook says there is no universal cross-system ID; the intended key is the Swiss Journey ID (SJYID), unique only together with the operating day. IstDaten `FAHRT_BEZEICHNER` and GTFS `original_trip_id` both use the `ch:1:sjyid:...` form, but the docs don't confirm that the full strings match: check this on real data before relying on it. Fallbacks named in the cookbook: train number, line and direction, start and end of the journey. Stops match via the 7-digit code or the SLOID.

## How to read them

- GTFS static: unzip and read the `.txt` files as ordinary CSV (header line, comma-separated).
- GTFS-RT: the Protocol Buffers format needs a parser, e.g. the Python package `gtfs-realtime-bindings` on PyPI. Poll at most every 30 seconds and within the rate limit.

## Sources

Official pages, read 2026-11-25:

- GTFS-RT cookbook: <https://opentransportdata.swiss/en/cookbook/realtime-prediction-cookbook/gtfs-rt/>
- GTFS-RT dataset: <https://data.opentransportdata.swiss/en/dataset/gtfsrt>
- GTFS static cookbook: <https://opentransportdata.swiss/en/cookbook/timetable-cookbook/gtfs/>
- GTFS 2026 dataset: <https://data.opentransportdata.swiss/dataset/timetable-2026-gtfs2020>
- Matching real-time to the timetable: <https://opentransportdata.swiss/en/cookbook/realtime-prediction-cookbook/matching/>
- Standard: <https://gtfs.org/documentation/realtime/reference/>
