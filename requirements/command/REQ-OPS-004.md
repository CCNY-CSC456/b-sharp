# REQ-OPS-004: Dashboard Layout

**Owning Team:** Command
**Subsystem:** Visibility

## Requirement

The Command dashboard shall show a single header row and three side by side panels: the airport map, runway availability, and Tower messages.

## Acceptance criteria

- The page heading reads "b-sharp ATC Midterm Demo".
- The header row shows Coordinates, Perimeter, Runways, and Latest record time next to the heading.
  - Coordinates use the form `40.6413° N / 73.7781° W`.
  - Perimeter shows Tower's number as is, labeled "demo units", with no conversion.
  - Latest record time is the newest supplied runway or assignment timestamp. Tower's timezone-less timestamps are not relabeled UTC (REQ-OPS-005).
- There is no separate Airport ID card. The airport ID stays visible as the map's label (for example "DEMO-001 / Airport"), so REQ-OPS-001 is still met.
- On wide screens the three panels sit side by side in this order: the airport map (widest), runway availability, and Tower messages.
- On medium screens the map spans the full width, with runway availability and Tower messages side by side below it. On phones all three stack in the same order.
- Runway availability lists all 10 runways in one column, with a summary such as "9 available / 1 not available". Each runway keeps its ID, status, and full `yyyy-mm-ddTHH:MM:SS` timestamp (REQ-OPS-001).
- Tower messages keep the inbox and the send form (REQ-OPS-002). The send button reads "Send to Tower".
- The element IDs that REQ-OPS-001 and REQ-OPS-002 tests rely on are kept, and the REQ-OPS-003 colors are unchanged.
- The three-panel layout remains in place when Command reads Tower's actual state (REQ-OPS-005).
- The page uses the screen's width up to 1800 pixels. The map column takes twice the share of each of the other two.
- Incident support and Tower alerts sit side by side on wide screens and stack on narrow ones. Feed details, alert settings and cleared alerts stay folded until opened, and each aircraft and runway record uses a short row.
