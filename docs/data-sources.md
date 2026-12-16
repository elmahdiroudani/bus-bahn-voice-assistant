# Data sources and licences

The hardest part of this project isn't the voice pipeline. It is finding departure data that may
legally be shown in a public demo. This page records what was checked and what follows from it.

Findings are from 1 December 2026. They are an engineering assessment, not legal advice, and terms
can change.

## Rules

1. No scraping of passenger websites and no undocumented endpoints.
2. Publicly readable doesn't mean licensed for reuse.
3. Timetable data is never presented as live data.
4. Without an authorised source, the assistant says that departures are unavailable.

## Live departures

| Source | Covers | Finding | Used here |
|---|---|---|---|
| VRR journey planner and departure monitor | Trams, buses and trains in the region | Passenger websites; no developer API or reuse licence was found | No |
| DB OpenBoards API | Trains only, no trams or buses | Official API with a free plan, but permission for public display isn't confirmed | Local tests only |
| DB Timetables API | Trains | Reported by third parties to be in the process of being replaced; not confirmed on an official page | No |
| gtfs.de realtime | Aggregated real-time feed | Lists VRR data as available only by separate agreement | No |
| DELFI real-time feed on Mobilithek | Nationwide | Labelled as open data; terms and local coverage still have to be checked | No |

### DB OpenBoards

The product page refers to the terms of use of Deutsche Bahn's web departure board, which require
consent for uses other than viewing it. The marketplace terms say that registering doesn't by itself
grant usage rights.

Until DB InfraGO confirms that a non-commercial public demo is acceptable, the integration is
restricted:

- it is off by default and needs a personal key;
- the application refuses to start with it in production mode;
- responses aren't stored, and the repository contains no real ones, only invented test data in the
  same format.

## Timetables and stops

[GTFS.DE](https://gtfs.de) publishes timetable data based on DELFI. It is a candidate for real stop
names and IDs. The licence is understood to be CC BY 4.0; the exact attribution text has to be
confirmed first. It would be treated as timetable data, not as live data.

Until then the demo uses invented stops, recognisable by IDs that start with `SYN:`.

## Tickets and fares

Planned sources are the ticket pages of [BOGESTRA](https://www.bogestra.de),
[DSW21](https://www.dsw21.de), [Ruhrbahn](https://www.ruhrbahn.de) and [VRR](https://www.vrr.de).
None of them has been imported. Each document first needs a suitable licence or permission, and will
be stored with its address, version, retrieval date and attribution, because prices change.

## Lost items

No operator offers an authorised interface for this project. The planned feature will use a
simulated ticket service and won't pretend to submit real reports.
