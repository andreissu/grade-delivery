# Contributing to Grade Delivery

Thank you for helping improve a privacy-focused local tool.

1. Fork the repository and create a feature branch.
2. Set up a Python virtual environment and install `requirements.txt`.
3. Run `python -m unittest discover -s tests -v` and add a regression test for any parser or delivery change.
4. Submit a focused pull request describing the behaviour, limitations and test results.

## Scope

Use fictional fixtures and mock transports. Do not include real student names, school domains, credentials, personal mailboxes, authentication state or grade records. Do not test against accounts you are not authorised to access. Changes must preserve the identity checks, normal interactive authentication, TLS certificate validation, rate-limit cooldown, transactional snapshot and uncertain-delivery safeguards.

For layout differences, describe the format using a minimal synthetic example. Features requiring central student data storage, shared passwords, hosted or persistent background collection, academic dashboards or bypassing authentication are outside this project's current scope.

Keep the optional local schedule opt-in, manual checks available, and the native menu bar minimal. See [ROADMAP.md](ROADMAP.md).

Please keep the macOS quick start simple and update documentation when configuration or command-line options change.
