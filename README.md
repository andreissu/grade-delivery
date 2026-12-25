# Grade Delivery

**Your grades. Your device. Your inbox.**

Grade Delivery is a private, local-first macOS utility for students who are authorised to access their own ManageBac assessments. It reads visible assessment results in a dedicated local browser, compares them with the last successful check, and sends a clean email digest when a grade or teacher comment changes.

No required cloud account. No subscription. No developer-controlled grade database. Manual checks are the default; optional local scheduling runs only while the desktop app is open. DPDash is optional and remains the separate academic dashboard. See the [product roadmap](ROADMAP.md).

> **Early release (v0.6.1):** The original collector has worked on one school's English-language student interface. This generalised edition passes offline regression tests, but has not yet been live-tested on macOS or across different school layouts. Check that your school and ManageBac permit the intended use before installing. Not affiliated with or endorsed by ManageBac or Faria Education Group.

### Desktop settings

Open **Configuration** for the student account and email form. Choose Gmail (Google App Password) or Custom SMTP, enter the delivery details, then select **Save changes**. Blank passwords retain existing credentials when the mailbox login is unchanged. **Send test email** sends one fictional message to your saved recipient after changes are saved. Existing school/account identity remains locked to protect local history.

The **DPDash integration** page separates API-key verification from enabling grade sync, with a separate opt-in for upcoming assignments. It also includes a saved connection status, refreshable subject dropdowns, and a disconnect control. Verification and mapping do not upload grades; the next successful check performs sync. After explicit connection, Grade Delivery sends a boolean registration marker to hide its download recommendation in DPDash. It sends no device name or grade data in this request. Older DPDash APIs may not support registration; regular sync continues. Disconnect locally and revoke the key in DPDash to clear its marker if offline.

## What you get

| Feature | Behaviour |
| --- | --- |
| Manual grade checks | Check from the desktop, the Grade Delivery menu bar icon, or a Finder launcher. |
| Optional scheduled checks | Choose an interval; run on your Mac only while the desktop app is open. Off by default. |
| Change detection | New grades, revised marks, visible comments and confirmed removals. |
| DPDash integration | Optional, personal API key; backfills missing grades and sends new grades during checks; optionally adds upcoming assignments. |
| Personal email delivery | Use your own authorised SMTP mailbox and recipient. |
| Private records | Encrypted grade and notification payloads in local SQLite; metadata remains visible. |
| Dedicated browser | Sign in normally; session data stays on your Mac. |
| Independent test email | One fictional message, without accessing any grades. |
| Delivery review | Uncertain SMTP results are not blindly retried. |

## Requirements

- macOS on Intel or Apple Silicon, on a version supported by the installed Python and Playwright releases.
- Python 3.11 or later (3.12 recommended), installed from [python.org](https://www.python.org/downloads/macos/).
- A student account at an HTTPS `*.managebac.com` school URL with the supported English-language Tasks & Deadlines interface.
- Permission to run the application against your account; permission granted to another student does not cover you.
- An authorised SMTP sender mailbox, a recipient address and its secure SMTP settings.
- A network that allows outbound HTTPS and secure SMTP (465 or 587).

Windows and Linux are **not currently supported** by the interactive app; the offline regression tests can run on Linux. No administrator access, hosting service or shared SMTP credentials are required. Installation downloads Python packages and Chromium, which may take a few minutes.

## Desktop app (recommended)

Download the **Grade-Delivery-vX.Y.Z-macOS.zip** asset from the Releases page (not GitHub's automatic Source code ZIP). Extract it and double-click **Install Grade Delivery.app**. Click Install, or Update if an existing installation is detected. Both Grade Delivery and Update Grade Delivery will be installed in your **home** Applications folder (`~/Applications`), not the system `/Applications` folder. If Python 3.11+ with Tk is missing, the installer offers to open the official Python download page; install Python using its graphical macOS installer, then reopen Grade Delivery's installer. No Terminal, Git or administrator access is required for Grade Delivery itself. The app is unsigned, and Gatekeeper may request approval; inspect the source and follow Apple's documented procedure only if you trust the release. Quit Grade Delivery (including any hidden window) before updating.

Updates preserve `~/.grade-delivery/settings.json`, the browser profile, database and the existing Keychain service and installation ID. macOS may ask you to approve Keychain access again. The browser uses one consistent visible Chromium mode and the existing profile, because switching to headless mode caused repeated sign-in on a tested installation. If already signed in, you may minimise the window while the check finishes. Access denials, identity mismatches and rate limits stop the check. Other SSO redirect layouts may need separate support.

## Menu bar and optional scheduled checks

Open Grade Delivery normally. The **Grade Delivery** inbox icon (or **MB** text on older systems) in the macOS menu bar offers **Check grades now**, **Open Grade Delivery**, **Hide window**, and **Quit Grade Delivery**. A manual check opens the desktop results and uses the existing login flow. The menu shows only generic activity status, not marks, feedback or account details. Hide the window using the menu item to keep the app running; the ordinary Close button or Quit exits the app and stops all scheduled checks. If the menu is unavailable, the desktop Check grades button still works. On macOS Tahoe, check System Settings → Menu Bar → Allow in the Menu Bar for Grade Delivery. Version 0.5.2 uses a native Finder entry point instead of replacing the app process with Python, to address macOS status-item registration problems. Menu commands are queued for the normal desktop event loop instead of invoking Tk from Cocoa menu callbacks.

To opt in to scheduling:

1. Save your normal account and email configuration; perform a manual check to establish your session if you have not already.
2. Open **Scheduled checks** in the sidebar, enable scheduled grade checks, and choose 15, 30, 60, 120 or 240 minutes (60 is the initial selection). Only enable an interval your school and ManageBac permit.
3. Confirm and **Save schedule**, then return to Overview. The first scheduled check waits the full interval. You can use the menu's **Hide window** to leave the app running.
4. To stop, disable and save the schedule, or quit Grade Delivery. Preferences persist on your Mac; reopening starts a new full interval. The schedule is disabled for existing and fresh installations unless opted in.

Scheduled checks use the same visible Chromium browser, same profile, collection, email queue and optional DPDash reconciliation as manual checks. The browser may appear; an expired session stops a scheduled check instead of waiting for interactive sign-in. Checks defer while an operation or settings form is active. An unsuccessful check (including a rate limit or sync failure) pauses scheduling for the current app session. Review the activity, respect any cooldown and complete a successful manual check or explicitly save the schedule again to resume. A successful manual check resets the interval. Definite email failures remain in the durable queue under the existing retry rules; ambiguous deliveries still require review. Missed intervals are not replayed.

There is no cloud monitoring, launch-at-login job, or background daemon. The Mac must be awake, connected, and running the desktop app (the window can be hidden). No checks run while it is quit or powered off. The menu bar is a manual shortcut and does not automatically enable scheduling.

## Connect Sisu's DPDash (optional)

1. In [DPDash](https://dpdash.andreisisu.com/), open **Settings → API & Integrations** and confirm your PIN there.
2. Create a separate key named **Grade Delivery** with **Add grades**, **Read subjects**, and **Read grades** enabled. Copy the key when shown. Do not share it or paste your PIN into Grade Delivery.
3. In Grade Delivery, select **DPDash integration** in the sidebar, paste the key, click **Verify key**, then **Connect & enable sync** after confirming the displayed account is yours. The key is stored in macOS Keychain, not in settings.json or the repo.
4. Select **Check grades**. Existing local assessments and all currently visible graded assignments are considered on the first successful check, even if email has already established a baseline. Every later check also reconciles the local grade history. Email delivery continues separately.
5. Inspect the DPDash results in Grade Delivery and your DPDash gradebook. Open or return to DPDash to refresh. If subjects are unmatched, use **DPDash integration → Refresh subjects**, choose matches from the dropdowns, and **Save subject mappings**, then check again.

The integration reads your DPDash gradebook to avoid reimporting existing entries, and uses a stable ManageBac assessment ID with every write. Exact manual matches are skipped; conflicting title/subject matches are flagged for review instead of creating a possible duplicate. Assignment due dates (not marking or import dates) are used. Grades missing a verified date or supported score are reported for review and not fabricated. Subjects without an unambiguous DPDash match are ignored (counted separately) without failing the check or pausing scheduled checks; you can map them later if you want to import them. Grade Delivery reads the due date beside the clock icon on the Tasks & Deadlines list, including all Show More pages. If the year is hidden, it uses the local date and the chronological order of the Past, Upcoming and Overdue views to resolve the year. Only missing dates or historical tasks no longer listed use exact-ID calendar recovery (up to 24 previous months and three future months); individual assignment pages are not opened. Historical records are enriched when their exact calendar entry is still visible; otherwise they require a previously captured due date. Letter-marked TOK assessment grades are supported; the final TOK core grade is not modified. When the source category matches one of your DPDash categories it is used; otherwise DPDash uses its documented default category, which you can edit in DPDash to correct the weight.

If connecting returns HTTP 403, update to v0.3.1 or later: the client identifies itself as Grade Delivery instead of the default Python client, which Cloudflare may reject. If the error says insufficient scope, enable all three required permissions.

Grade and assignment sync is create-only: although the updated API supports edits and deletions, edited grades, removals and changed dates of already imported grades must be handled in DPDash itself. Interrupted imports can safely be retried on the next check. API errors do not undo local storage or email delivery. No grade feedback or credentials are sent to DPDash. Disable the integration from the DPDash integration page; revoke its key in DPDash Settings if you no longer use it. See [API documentation](https://dpdash.andreisisu.com/developers/).

### Upcoming assignments (optional)

1. Keep the existing grade integration connected. In DPDash **Settings → API & Integrations**, enable `assignments:read` and `assignments:write` on the same personal key, in addition to the existing grade permissions. An existing grade-only key continues to work without these permissions.
2. In Grade Delivery, open **DPDash integration → Upcoming assignments → Enable assignment sync** and confirm. This checks the saved key and account without uploading anything. Reconnecting with a key or disconnecting resets assignment sync to off.
3. Run **Check grades** (or allow an already opted-in scheduled check). The app considers only tasks from the current ManageBac Upcoming view, not stale local history, and imports ungraded tasks with a supported pending/unassessed status, a verified current due date (today or later) and an unambiguous DPDash subject. Submitted, graded, overdue and unknown-status tasks are not imported. An unassessed task may already have been completed without a visible submission marker; review its status in DPDash.
4. Open DPDash → **Assignments** to apply and review accepted changes. API writes are queued; acceptance is not confirmation that the dashboard has applied them. The app reports accepted, existing/deleted-by-user, ignored (unmapped subjects), skipped-for-review and unsupported-status counts. Unmatched subjects (for example Advisory, CAS or EE if they have no DPDash subject mapping) are ignored without interrupting other imports or failing the check. Use the same subject mappings as for grades.

Assignment sync sends only title, subject, due date, a supported task type if identified, source and stable external ID. DPDash defaults to homework when no type is known; review type, priority, estimated effort and completion in DPDash. Manual matches and earlier imports are not duplicated, and deleted imports are not recreated. Changed deadlines or conflicting matches are flagged for manual review; the app never edits or deletes existing assignments or automatically marks them complete. Disabling assignment sync does not remove any data already in DPDash. Review the [DPDash privacy policy and security limitations](https://dpdash.andreisisu.com/privacy.html) before enabling. No study periods or planner permissions are used yet.

## Updating without Git or a GitHub account

Version 0.2.3 installs a separate **Update Grade Delivery.app** in your home Applications folder alongside the main app. Use Software updates in the main sidebar to locate/open the updater, then quit the main app, choose Check for updates, and confirm Download and update. The updater reads the public release list only when requested. It includes early-access releases by default for 0.x installations; you can turn that off. Only a strictly newer version, with the expected official release asset and SHA-256 digest, is offered. The archive is verified before it is extracted and installed. This is a digest check using GitHub's HTTPS metadata, not independent code signing or Apple notarisation.

Compatible Python and Chromium installations are reused. If dependencies are incompatible or missing, the installer prefers the Python interpreter recorded in the existing app and creates a separate runtime so the previous app retains its original environment. This includes upgrades from releases before the menu bar dependency was introduced. The main and updater app bundles are staged and the previous bundles retained in `~/Library/Application Support/Grade Delivery/backups/`. Your private data directory and Keychain are never migrated or deleted by the updater. No scheduled updater, login, git clone or token is required. GitHub may impose public API rate limits. If an update is interrupted or fails, quit Grade Delivery completely (including any hidden menu bar window), and try again. The updater reports a safe installation stage without exposing command output. If it still fails, open the official release ZIP's graphical installer and review its output instead; do not disable macOS security controls. A stale installer lock may need removal only after verifying no installer process is active.

**Maintainers:** run the **Build macOS release** workflow on main, with Publish selected to create a prerelease after automated checks. The workflow builds the canonical asset using `python -m tools.package_release`; plain `git archive` is no longer sufficient for public installation because it omits the generated installer bundle and prebuilt native desktop launchers. Building from source requires the macOS Xcode Command Line Tools; official ZIPs include both architectures and require no compiler on the user’s Mac. Alternatively build locally with the same packaging command and upload the resulting ZIP under its exact generated name. The package version and installer bundle version must match the release tag. The updater requires GitHub's asset SHA-256 digest. Never include a local working directory or private data.

## Quick start (legacy CLI launchers)

1. Download the source ZIP from the repository's **Code → Download ZIP** menu or clone the repository.
2. Extract/open the folder. In Terminal, change to that folder and run:

   ```bash
   chmod +x *.command
   open .
   ```

3. Double-click **Setup.command**. Enter the school URL, exact student profile name, and your own email settings. If Gatekeeper asks you to review the downloaded script, inspect its contents before opening; do not disable macOS security controls.
4. Open **Test Email.command** and verify the fictional message arrived in your inbox (check spam if necessary).
5. Open **Check Grades.command**, sign in normally if prompted and wait for the initial baseline. No historical grades are emailed on that first check.
6. Open **Check Grades.command** whenever you want to check again. A digest is sent only if there are new changes or eligible queued notifications.

### Your five launchers

| File | Purpose |
| --- | --- |
| `Setup.command` | Create the virtual environment, install dependencies and configure the app. |
| `Check Grades.command` | Perform one foreground collection and deliver eligible notifications. |
| `Test Email.command` | Send one independent fictional email without opening ManageBac. |
| `Configure.command` | Update email settings or SMTP password. |
| `Review Email.command` | Resolve uncertain email deliveries after verifying provider records. |

### Choose your email provider

During Setup or Configure, enter **1** for custom SMTP (your domain or another mail provider), or **2** for Gmail. Gmail automatically uses `smtp.gmail.com`, port `465` (TLS), and your Gmail address as both username and sender. You only enter your Gmail address, optional display name and recipient, and a Google App Password. The recipient defaults to your Gmail address on a fresh setup. Enable Google 2-Step Verification, then generate an app password at <https://myaccount.google.com/apppasswords>. Do not enter your regular Google password. Some Google accounts do not permit app passwords; use an authorised custom SMTP mailbox instead. Spaces in pasted Gmail app passwords are removed automatically. Both options store the password in macOS Keychain. Use Test Email.command to verify delivery.

### Example configuration (fictional)

| Setting | Example |
| --- | --- |
| School origin | `https://example.managebac.com` |
| Student profile | `Example Student` |
| Sender email | `notifications@example.invalid` |
| Display name | `Grade Delivery` |
| SMTP hostname | `smtp.example.invalid` |
| SMTP port | `465` (implicit TLS) or `587` (STARTTLS) |
| SMTP username | As supplied by your mail provider |
| SMTP password | Mailbox password or provider-issued app password |
| Recipient | `student@example.invalid` |

The example addresses above are intentionally non-deliverable. Use your actual authorised addresses. Some providers require an app-specific password or an approved sender alias. Grade Delivery does not supply or share a sender mailbox. Certificate validation is always enabled. Never publish your password, browser profile or database key.

## How it works

```mermaid
flowchart LR
    A[Manual or opt-in desktop check] --> B[Dedicated local browser]
    B --> C[Validate assessment snapshot]
    C --> D[(Encrypted local records)]
    D --> E{Changes?}
    E -->|Yes| F[Durable email queue]
    F --> G[Your TLS SMTP server]
    G --> H[Your inbox]
    E -->|No| I[Show current grades]
```

The collector uses ordinary browser navigation, not a school-wide API key, credential interception or an authentication bypass. Only class task tiles in the student view are read. It checks the school origin and the displayed profile name before processing. A missing row is not considered a grade removal; an explicit unassessed status must be observed twice before removal is reported. Unsupported formats cause the check to fail closed. No collection occurs after a single-check launcher exits, or after the desktop app quits.

## Privacy and account boundaries

The default local data directory is `~/.grade-delivery/`:

- `settings.json`: school, display name, SMTP host, username, sender and recipient; private file permissions, but not encrypted.
- `browser/`: sensitive dedicated Chromium profile and session data.
- `state.sqlite`: encrypted assessment/feedback payloads, private change history and encrypted mail queue. Task identifiers, timestamps and delivery metadata are not encrypted.
- `schedule.json`: optional scheduling preference and interval, with private file permissions, no grade data.
- `run.lock`: prevents overlapping operations on the same data directory.

The Fernet encryption key and SMTP password are stored in macOS Keychain under the service **Grade Delivery**. Keep the computer, profile and account private, enable FileVault, and store any backups securely. Email providers and recipients can read the email contents. Grade Delivery does not implement end-to-end email encryption. It has no telemetry, public dashboard or developer-controlled server. With DPDash enabled, assessment title, marks, due date, subject/category, source and stable assignment ID are also sent to the DPDash API, and the app reads the connected gradebook and subject list. If assignment sync is separately enabled, the app also reads the assignment list and sends eligible upcoming task titles, subjects, deadlines, supported types, source and stable IDs. No assignment descriptions, marks, feedback or ManageBac credentials are sent to the assignment endpoint. Without the integration, the only live service connections are the browser's normal login/student-page traffic, your configured SMTP server, and public GitHub release metadata/assets when you explicitly use the separate updater. Installation or dependency repair may also fetch Python packages and Chromium. The updater does not transmit grades, email settings or Keychain values. The DPDash API key is an additional Keychain entry; its account mapping is encrypted in local SQLite.

Use a dedicated student account. Display-name verification is not a globally unique identity check, so do not switch accounts inside the dedicated browser. To configure a different student or school, use a separate data directory with the CLI; the existing database's account binding cannot be changed in place. Do not copy your old private project's database into this edition.

## Troubleshooting

| Issue | What to do |
| --- | --- |
| SMTP timeout | Check the exact provider hostname, VPN, network, firewall, and ports 465/587. |
| Authentication rejected | Confirm the mailbox username and provider-required password/app password in Configure. |
| Login requested | Sign in normally, including any school-required authentication. |
| Account or page mismatch | Verify your exact school URL and student display name. Do not bypass the identity check. |
| Unsupported assessment format | Stop; report the issue using a redacted fictional example, never actual student data. |
| HTTP 429 / rate limit | Wait until the printed cooldown expires. Respect longer provider limits. |
| Uncertain email | Verify inbox/provider records before using Review Email. Never retry blindly. |
| Keychain unavailable | Unlock or restore the original Keychain item. Do not delete the database to fix a missing key. |
| Missing browser | Rerun Setup to install the supported Chromium build. |

A successful SMTP handoff is not a guarantee of inbox delivery. Failed definite deliveries remain in the local queue with a retry cooldown and are attempted on a future check. After repeated failures, an email requires review. If the collection itself fails, no new snapshot is committed.

## Command-line interface

After setup, from the project directory:

```bash
.venv/bin/python -m grade_delivery check
.venv/bin/python -m grade_delivery configure
.venv/bin/python test_email.py
.venv/bin/python -m grade_delivery review
.venv/bin/python -m grade_delivery --data-dir ~/.grade-delivery-other configure
```

When using a custom data directory, pass `--data-dir` to each CLI operation; the Finder launchers use the default directory.

## Development

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m unittest discover -s tests -v
```

Offline tests use fictional records and mock SMTP transport. They do not contact ManageBac, Keychain or any real mail server. See [CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md). The optional GitHub CI workflow runs these offline tests only; it does not collect grades, run live scheduled checks, read secrets or send email.

Licensed under the [MIT License](LICENSE). ManageBac and related marks belong to their respective owners. Use is subject to school and platform rules; the software licence does not grant permission to access third-party services.


## Phone checks, sleep and grade boundary imports (unreleased)

With the matching DPDash update deployed, open **DPDash integration → Phone checks → Generate pairing code** on the Mac and confirm remote-triggered checks. In your own DPDash account on your phone, paste the five-minute code in the Grade Delivery card. Return the Mac app to Overview and leave it running (the window may be hidden). Tap **Check grades now** on the phone. The Mac polls every 30 seconds; requests expire after 15 minutes. A failed check pauses remote checks until a successful manual check or re-pairing. Login, email and grade sync use the normal noninteractive check rules. One phone per paired API key; generate a new code or disable/revoke the key to remove the old pairing.

**Scheduled checks → Keep Mac awake on AC power** is an independent opt-in, temporary assertion while the app runs. The display can sleep. It does not wake a sleeping Mac, override lid closure or guarantee a browser/Keychain session while locked. An unexpired phone request can be claimed when the Mac resumes. No new server or daemon is installed.

**DPDash integration → Import grade boundaries** requires the additional Change subjects permission. Choose the exact subject and paste all seven verified minimum percentages, ordered by grade 1 through 7 (or labelled rows). Preview old/new values and confirm. Only that subject's boundaries are sent; grades, assignments, categories and other settings are not edited. Open DPDash to apply. Do not infer a scale from individual marks or use raw points; an authoritative full scale must be visible to you.
