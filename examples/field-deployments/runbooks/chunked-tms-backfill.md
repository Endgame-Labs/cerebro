# Backfill a large Dockside TMS export

Date: 2026-11-24
Integration: Dockside TMS

Callum Voss owns this runbook. Use it when a Dockside TMS export has files over 2 GB, which time out on the SFTP hop (FD-204).

1. Split the export by week, so no file is over 1 GB.
2. Load the weeks oldest first.
3. After each week, compare its row count with the TMS daily shipment totals. Stop if they differ by more than 0.5 percent.
4. If a load fails, resume from the last week whose counts matched. Do not reload the whole backfill.
5. Post in the customer's channel when the last week lands.
