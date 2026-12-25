# Changelog

## 0.7.0 — Phone checks, sleep handling and grade boundaries

- Add opt-in phone-triggered checks using single-use DPDash pairing, an AC-only macOS power assertion, and reviewed subject percentage-boundary imports.

- Register an explicitly confirmed DPDash connection to hide its Grade Delivery download recommendation. Existing connections register on their next check; unsupported API versions do not interrupt grade or assignment sync.

## 0.6.1 — Ignore unmapped DPDash subjects

- Treat unmatched subjects as non-fatal ignored records in both grade and upcoming assignment sync, instead of failing an otherwise successful check or pausing scheduled checks. Report their count separately from records needing review. Keep account, API and duplicate safeguards unchanged.

## 0.6.0 — Optional DPDash assignment import

- Add an independent opt-in for importing current upcoming assignments into DPDash, requiring separate read/write assignment permissions. Existing grade-only keys and settings still work.
- Reuse the verified ManageBac snapshot and subject mappings; submit only supported, ungraded upcoming tasks with current verified deadlines and minimal metadata.
- Use the documented paginated API, duplicate-safe creation and pending-change acknowledgement; never overwrite or delete existing assignments.
- Report accepted, duplicate/deleted, skipped and uncertain-status tasks; open DPDash to apply pending changes. Study-period integration remains a future step.

## 0.5.2 — macOS menu bar registration

- Use a native desktop launcher which loads the existing Python runtime in the original Finder-registered process, rather than replacing that process with Python.
- Ship prebuilt Intel and Apple Silicon launchers; validate the real runtime before replacing an installed bundle. Preserve the existing Python environment, Keychain and private data.
- Use a compact native inbox icon with MB text fallback, and register it after Tk startup. Add an isolated Finder launch diagnostic.
- Keep Cocoa menu actions free of Tcl/Tk calls; process them on the normal Tk event loop to avoid native menu-tracking reentrancy. Exercise every menu command in the installed app diagnostic without touching user data.

## 0.5.1 — Updater compatibility hotfix

- Prefer the existing installed Python interpreter when upgrading introduces new dependencies (including the menu bar Cocoa bridge); create a separate validated runtime without modifying the old environment.
- Use the updater's current Python as a fallback and recognise its installed runtime from the graphical installer.
- Report actionable installation stages while avoiding disclosure of raw dependency output.
- Add a release workflow regression test for the actual v0.4.0 updater extraction and dependency migration with a Finder-like PATH.

## 0.5.0 — Local scheduling and menu bar

- Add an opt-in desktop schedule (15–240 minutes), off by default, with private preferences and no persistent background service.
- Add a native MB menu bar item for manual checks, showing or hiding the desktop window, and quitting.
- Preserve visible browser sessions, normal manual sign-in, the single-run lock and rate-limit cooldown; scheduled checks stop on sign-in or other failures.
- Document the focused product scope alongside DPDash; no new integrations or cloud monitoring.

## 0.4.0 — Desktop configuration redesign

- Replace sequential configuration prompts with dedicated, scrollable native settings pages, Gmail or Custom SMTP provider selection, masked passwords, and inline save/test feedback.
- Verify DPDash keys before explicitly enabling grade sync; refresh and save subject mappings using dropdowns, or disconnect without deleting grades.
- Perform Keychain and network operations off the UI thread while preserving the existing run lock, encrypted history, account identity and delivery safeguards.
- Retain advanced CLI configuration and all existing credentials.

## 0.3.4 — macOS application menu name

- Use "Sisu's MB Collect" next to the Apple menu in both the main app and updater.
- Set Cocoa bundle metadata in memory before launching Tk and supply an explicit application menu to avoid the Python launcher name.
- Keep the existing Finder app names, bundle identifiers, configuration and Keychain items unchanged.

## 0.3.3 — Direct Tasks & Deadlines date extraction

- Read the deadline beside the clock icon directly on every task card, across all Show More pages.
- Resolve omitted years from the chronological past/upcoming/overdue views and local date, including New Year transitions.
- Retain calendar recovery only for dates not found on the overview; remove individual assignment-page traversal.
- Retry earlier unsynced graded records without resetting configuration or sending historical emails.

## 0.3.2 — ManageBac calendar deadline recovery

- Resolve yearless task card dates using the rendered ManageBac student calendar: match the full class/task URL to a calendar day with an exact ISO date, including previous academic years.
- Traverse up to 24 previous months and three future months if needed, respect school rate limits, and retain explicit-date task-detail fallback.
- Backfill saved graded records by ID without generating historical email notifications; leave unknown or conflicting dates unimported.
- Keep your DPDash key, local history, and existing configuration.

## 0.3.1 — DPDash connection hotfix

- Identify HTTPS requests using the Grade Delivery product/version User-Agent rather than Python’s default signature, which Cloudflare rejected with HTTP 403 / Error 1010.
- Distinguish scope, invalid key and Cloudflare errors with safe endpoint-specific diagnostics. GET requests no longer send an unnecessary Content-Type.
- Preserve saved configuration, private grade history and email delivery.

## 0.3.0 — DPDash integration

- Optional DPDash connection with a personal Keychain-backed API key, account confirmation and subject mapping.
- First and subsequent checks reconcile the saved assessment history with DPDash, including manual entries, without sending historical emails.
- Use verified assignment deadlines, stable external IDs, and TOK assessment grades; skip ambiguous or unsupported data.
- Sequential bounded requests, duplicate-safe retries and independent email delivery.
- Local data, existing Keychain items, browser profile and updater remain compatible.
- Offline API tests; live ManageBac deadline extraction and DPDash account sync require verification.

## 0.2.4 — macOS menu branding

- Set the native macOS process name and Tk application class before creating the first window, so the app menu uses the Grade Delivery name rather than Python.
- Apply matching names to the installer and standalone updater.
- No changes to grade collection, database, Keychain or login profile.
- Menu-bar rendering requires confirmation on a real Mac.

## 0.2.3 — graphical installation and branding

- Finder-based installer with an Install/Update action, progress output and confirmation that both apps exist.
- Original macOS-style green envelope/checkmark icon and matching updater icon; desktop sidebar branding.
- Software updates shortcut in the main sidebar opens the separate updater.
- Manual GitHub workflow builds the installer ZIP and checks installation and upgrade in an isolated macOS home directory before optional release publication.
- Python with Tk remains a prerequisite; the installer links to the official graphical Python installer if missing. Apple notarisation is not included.
- Live installation and icon rendering still require verification.

## 0.2.2 — standalone updater

- Separate Update Grade Delivery.app with manual release checks, optional early-access updates and explicit installation confirmation.
- Public GitHub releases require no account or Git installation; expected release asset, SHA-256 and archive version/layout are validated.
- Reuse compatible installed Python and Chromium; stage replacement application bundles and preserve previous bundles for rollback.
- Keep existing settings, Keychain entries, browser profile and grade history unchanged.
- Offline updater regression tests added; actual macOS update and published-asset installation require live verification.

## 0.2.1 — session persistence hotfix and interface refresh

- Redesigned desktop workspace with a forest-green sidebar, ivory background, focused primary actions, progress indicator and separate activity views.

- Restore the consistent visible Chromium mode from v0.1.0 after repeated sign-in was reported in v0.2.0.
- Preserve the existing profile, Keychain entries and grade database.
- No automatic headless retry; users can minimise the browser after identity verification.
- Actual session persistence requires confirmation on macOS.

## 0.2.0 — desktop preview

- Single locally installed Tk desktop application and user-local installer.
- Headless browser checks with visible normal school login when required.
- Existing data directory and Keychain identifiers unchanged.
- Legacy CLI launchers remain available.

Live macOS desktop installation, Keychain access and headless session persistence still require verification.

## 0.1.0 — initial public source edition

- Configurable HTTPS ManageBac school origin and student name.
- Configurable authenticated SMTP sender, display name and recipient, with a numbered Gmail App Password setup option.
- On-demand macOS launchers, persistent dedicated browser and Keychain settings.
- Encrypted local snapshot and history, conservative removal detection, transactional notification queue and independent fictional email test.
- SMTP review workflow for uncertain handoffs.
- Offline regression tests and public documentation.

Known limitations: generalised edition requires live macOS validation; only the supported English-language task layout is implemented. No Windows/Linux interactive app, scheduled checks, central server or official ManageBac affiliation.

