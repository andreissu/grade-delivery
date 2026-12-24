# Grade Delivery — product roadmap

## Product purpose

Grade Delivery (Sisu's MB Collect) is a free local macOS utility that securely
retrieves a student's authorised ManageBac assessment records, detects changes,
and delivers them by email and optionally to the student's existing DPDash
gradebook and assignments tab. Its job is reliable collection and delivery, not building a second
academic dashboard.

No subscription, required hosting, developer-operated student database,
analytics service, or new integrations. DPDash remains the place for grade
analysis, predictions, planning and academic dashboards. Existing optional
DPDash integration and email delivery remain supported.

## Now — make routine checks effortless

- Native macOS menu bar shortcut for a manual check, with generic activity
  status and the ability to show, hide or quit the main app.
- Optional local scheduled checks, off by default, with selectable intervals,
  clear status and explicit consent. No cloud or installed background job.
- Retain the current graphical Configuration and DPDash connection pages:
  the account/email setup flow already exists; avoid building a redundant wizard.
- Validate the menu bar, timer, login expiry and update/installation experience
  on real Intel and Apple Silicon Macs before promoting a release.

## Next — upcoming assignment delivery and reliability

- Separate optional import of upcoming ManageBac tasks into the existing DPDash
  Assignments tab, using the documented assignment scopes, stable IDs and
  verified dates/subject mappings. Never change or delete existing tasks;
  report conflicts and let users manage their tasks in DPDash.

- Better diagnostics for failed authentication, layout changes, rate limits,
  missing dates, SMTP queue issues and DPDash reconciliation, without logging
  grades, credentials or other private records.
- Clearer result summaries: last successful collection, change count, delivery
  and sync outcomes, and whether action is required. Do not replicate DPDash.
- Expand synthetic layout fixtures and controlled testing across authorised
  school configurations; preserve the fail-closed behaviour.
- Keep installer and updater dependable, including dependency reuse and
  migration of existing settings; test on supported macOS/Python combinations.
- Improve first-run guidance within the existing graphical forms rather than
  requiring Terminal or introducing more settings than users need.

## Later — study planning handoff and polish

- Consider a user-reviewed study planning handoff using DPDash’s documented
  assignment, timetable, calendar and study-block endpoints. Build on a reliable
  assignment import first. Review study preferences and conflicts, then allow
  selected study periods to be queued using separately approved planner scopes.
  No automatic AI API calls, hosted scheduler, or duplicate academic dashboard.

- Accessibility, keyboard navigation, clear error recovery, and a consistent
  native macOS experience.
- Better privacy controls and a safe, explicit local data cleanup workflow.
- Carefully scoped support for additional ManageBac layouts or languages,
  only with representative fictional fixtures and authorised validation.

## Non-goals

A hosted or always-on cloud collector, paid infrastructure, extra platform
integrations, AI grade analysis, an academic analytics dashboard, and a mobile
or Windows rewrite are not planned. Do not add these just to expand the feature
list. The app should be useful even if DPDash is disconnected.
