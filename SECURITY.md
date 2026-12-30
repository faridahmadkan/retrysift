# Security and privacy

Treat the wrapped command as trusted code. It receives your real protocol traffic and inherits the launching environment and stderr. RetrySift does not sandbox the command. Use controlled test data when evaluating a new server.

Use owner-only storage on a local filesystem. Avoid shared or synchronized directories. Keep exports private. Report views can contain server, task and tool labels. Only enable redacted summaries after reviewing the allowed vocabulary in `privacy.py`. Treat model directories as trusted software inputs. Never install model files from an unverified source.

## Reporting a suspected vulnerability

Do not post sensitive details in a public issue. Use a private maintainer channel, such as a repository's private vulnerability reporting feature when available. This source distribution does not assume a public repository or a monitored security mailbox. If no private channel exists, request one without posting the details.

Include version, OS, a minimal synthetic reproduction, expected behavior, observed impact and any safe mitigation. Replace any real secret with a unique dummy value. Do not send database files, sidecars, real tokens, full logs or client configuration. If a credential may have been exposed, follow your organization's incident and rotation procedures.
