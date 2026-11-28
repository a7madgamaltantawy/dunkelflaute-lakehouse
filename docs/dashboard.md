# Dashboard

One Databricks AI/BI dashboard, three pages plus a data-quality page, one global **Zone** filter
(multi-select parameter `:zones`). All queries are in [`dashboards/queries.sql`](../dashboards/queries.sql).

| Page | Widget | Chart | Query |
| --- | --- | --- | --- |
| 1 · Risk overview | Worst event (days) by zone × climate year | Heatmap | 1a |
| 1 · Risk overview | 1-in-10 and 1-in-20 year event duration | Bar | 1b |
| 1 · Risk overview | Longest event, largest deficit, zone, year, total events | Counters | 1c |
| 2 · Event drill-down | Events by start month | Stacked bar | 2a |
| 2 · Event drill-down | Worst event per zone, hourly, ±3 days | Line | 2b |
| 2 · Event drill-down | All events | Table | 2c |
| 3 · Market link | Price vs residual load, event hours highlighted | Scatter | 3a |
| 3 · Market link | Price in event hours vs other hours | Box plot | 3b |
| 3 · Market link | Median price inside and outside events | Table | 3c |
| Data quality | Latest check results | Table | last query |

## Build it

1. In the workspace: **Dashboards → Create dashboard**.
2. **Data** tab: add one dataset per query in `dashboards/queries.sql`; in each, add a parameter
   `zones` (multi-select, string) with default values `DE_LU, FR, NL`.
3. **Canvas** tab: add the widgets in the table above. Add a **Filter** widget bound to the `zones` parameter
   of every dataset and place it at the top of each page.
4. **Publish** with embedded credentials, then share the link with "anyone in my organization", or keep
   screenshots if the link cannot be made public.

## Record the demo

On macOS: **QuickTime Player → File → New Screen Recording**, record about 90 seconds:
filter to three zones → heatmap → open the worst event → market link page. Save as `docs/media/dashboard-demo.mp4`
and a short GIF (`ffmpeg -i dashboard-demo.mp4 -vf "fps=10,scale=960:-1" dashboard-demo.gif`), then reference
them in the README.
