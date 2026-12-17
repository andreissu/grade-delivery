# Changelog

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
