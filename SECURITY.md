# Security policy

## Supported versions

This is an early, single-student local utility. Only the latest release is intended for use. It has not undergone an independent security audit.

## Reporting a vulnerability

Use GitHub's private vulnerability reporting feature if enabled. If it is unavailable, contact the repository maintainer privately using the contact method shown on their profile. Do not post exploits, real grade data, credentials, school identifiers, full URLs containing tokens, session cookies or browser profiles in a public issue. Provide a minimal fictional reproduction and the affected version.

## Security boundaries

- Use only an account you are authorised to access, with school and platform permission.
- Never bypass login, account verification, rate limits, CAPTCHA or other access controls.
- No shared school-wide credentials; the browser is local and dedicated to one student.
- Verify SMTP certificates and use ports 465 or 587. Do not disable TLS to fix connectivity problems.
- The encryption key and mailbox password remain in the local Keychain. Local configuration and SQLite metadata are not encrypted. Anyone with access to the unlocked account or browser profile may be able to access sensitive information.
- Optional DPDash sync stores its personal API key in Keychain, validates the intended account, sends only assessment fields over verified HTTPS to the fixed API origin and rejects redirects. The key requires read subjects, read grades and add grades scopes. Revoke it in DPDash when no longer needed. No feedback or ManageBac credentials are sent. Optional assignment sync additionally requires `assignments:read` and `assignments:write`, explicit confirmation, and a fresh account-verified Upcoming snapshot. It sends minimal task metadata, uses stable IDs and never modifies or deletes existing DPDash assignments. Reconnecting or disconnecting turns assignment sync off. Review DPDash’s own privacy and security policy before connecting.
- The app does not guarantee confidentiality once an email reaches a mail provider or recipient.
- A confirmed DPDash connection also sends a boolean marker to hide the dashboard download recommendation (no device details or credentials beyond the existing key). This does not grant remote execution permission. Disconnect stops local sync even if marker removal fails; revoke the old key in DPDash to remove its server-side marker.
- Scheduled checks are off by default. Enable only with authorisation for the selected interval. They use the same visible browser, account validation, single-run lock, rate-limit cooldown and existing delivery settings as manual checks; a login prompt or failed check pauses scheduling for the running app session. No grades appear in the menu bar, no cloud scheduler or persistent daemon is installed, and quitting stops local scheduling.
- A detected layout or identity mismatch must stop grade collection. Review uncertain delivery before approving any retry.

Never attach real records to support requests. If credentials are exposed, revoke them with the provider and follow the school's incident procedure.


- Opt-in phone checks use the existing DPDash Worker and D1, a single-use five-minute pairing code and a revocable phone token; neither grants access to the gradebook or credentials. Only request state, time and device heartbeat are sent via the remote control channel. The paired phone can trigger the normal configured collection/email/sync workflow. Disable locally and unpair or revoke the key to invalidate server access. AC-only sleep prevention uses a temporary macOS assertion, not a persistent power setting.
- Explicit boundary imports update only a selected subject's verified percentage scale after review, using the existing account-checked key and additional subject-write scope. No automatic extraction or guessing of scales.
