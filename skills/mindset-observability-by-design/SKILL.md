---
name: mindset-observability-by-design
description: "Apply before writing new code, when reviewing whether failure can be diagnosed, or when deciding what logging or telemetry a change needs."
---

# Observability by Design

Code we make should be observable. Ask before writing code — how will this
look when it fails?

**Why:** unobservable code fails silently and gets debugged by archaeology.
Observable code answers for itself.

## The questions

- If this code fails, what fails?
- Why did it fail?
- Who owns it?
- When did it happen?
- How did it happen?
- How many times?

Use the least signal needed to diagnose relevant failures. Follow the project's
existing logging conventions; otherwise use an appropriate system log at a
useful failure boundary. Avoid secrets and sensitive payloads.

When Datadog, New Relic, or other telemetry patterns exist, follow them instead
of inventing a parallel telemetry system. Not every question warrants a new
metric or log: use the existing signals when they already answer it.
