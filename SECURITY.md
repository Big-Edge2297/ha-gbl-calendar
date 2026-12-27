# Security policy

## Supported versions

Only the latest release gets security fixes.

| Version        | Supported |
| -------------- | --------- |
| Latest release | ✅        |
| Older releases | ❌        |

## Reporting a vulnerability

Please **don't** open a public issue for security problems.

Report it privately through GitHub instead: open the **Security** tab of this
repository and choose **Report a vulnerability**. Include what you found, how to
reproduce it and which version you use.

You can expect a first reply within a week. Once a fix is released, the
advisory is published and you're credited unless you'd rather not be.

## What this integration does

To help you judge its risk:

- It makes outgoing HTTPS requests to `www.esake.gr`, the official site of the
  Stoiximan Greek Basketball League, to read the public schedule pages, and, if
  you pick the Greek Cup, to `apps.basket.gr`, the Hellenic Basketball
  Federation's public results app. No account, API key or personal data is
  sent.
- It reads those pages as text and never runs scripts from them.
- It stores a copy of the schedule in Home Assistant's `.storage` folder so the
  calendar works offline.
- It has no Python dependencies beyond Home Assistant itself.
- Code scanning (CodeQL) and Dependabot run on this repository.
