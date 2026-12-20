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
- Optional DPDash sync stores its personal API key in Keychain, validates the intended account, sends only assessment fields over verified HTTPS to the fixed API origin and rejects redirects. The key requires read subjects, read grades and add grades scopes. Revoke it in DPDash when no longer needed. No feedback or ManageBac credentials are sent.
- The app does not guarantee confidentiality once an email reaches a mail provider or recipient.
- A detected layout or identity mismatch must stop grade collection. Review uncertain delivery before approving any retry.

Never attach real records to support requests. If credentials are exposed, revoke them with the provider and follow the school's incident procedure.

