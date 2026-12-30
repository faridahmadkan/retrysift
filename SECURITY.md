# Security and privacy

Treat the wrapped command as trusted code. It receives your real protocol traffic and inherits the launching environment and stderr. RetrySift does not sandbox the command. Use controlled test data when evaluating a new server.

Use owner-only storage on a local filesystem. Avoid shared or synchronized directories. Keep exports private. Report views can contain server, task and tool labels. Only enable redacted summaries after reviewing the allowed vocabulary in `privacy.py`. Treat model directories as trusted software inputs. Never install model files from an unverified source.

## Reporting a suspected vulnerability

Do not post sensitive details in a public issue. Contact [Farid Ahmad Khan](https://faridahmad.com/) privately. Use GitHub’s private vulnerability reporting feature if it is available on the [official repository](https://github.com/faridahmadkan/retrysift/security). If you need a private channel, request one without disclosing the vulnerability.

Include version, OS, a minimal synthetic reproduction, expected behavior, observed impact and any safe mitigation. Replace any real secret with a unique dummy value. Do not send database files, sidecars, real tokens, full logs or client configuration. If a credential may have been exposed, follow your organization's incident and rotation procedures.
