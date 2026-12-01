# Harrowgate weekly sync

Date: 2026-11-18
Customer: Harrowgate Freight
Integration: Dockside TMS
Integration: Lochgate SSO
Issue: FD-204
Issue: FD-219

Attendees: Dana Whitlock and Hollis Grant of Harrowgate Freight; Noor Haddad and Callum Voss of Wrenfield.

- FD-219: the fix works in staging. Callum ships connector 2.14 to production on 20 November.
- FD-204: the chunked export passed review. It splits each 6 GB backfill file into 1 GB chunks. Callum runs the 18-month backfill from 1 to 4 December.
- Hollis wants a dry run with the dispatch team on 7 December, the day before go-live.
- Dana asked for an alert when a nightly export lands more than an hour late. Noor will add it before go-live.
