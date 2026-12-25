---
name: research
description: Investigate a question against high-trust primary sources and capture the findings as a Markdown file in the repo. Use when the user wants a topic researched, docs or API facts gathered, or reading legwork delegated to a background agent.
---

> **Adapted from** `mattpocock/skills` @ `688f28b1` (MIT). The background agent is optional; the primary-source rule is not.

Hand the reading to a **background agent** with a fresh context window when your harness has one, so you keep working while it reads. Otherwise do it inline. The rules below do not change.

Its job:

1. Investigate the question against **primary sources** (official docs, source code, specs, first-party APIs), not a secondary write-up of them. Follow every claim back to the source that owns it.
2. Write the findings to a single Markdown file, citing each claim's source.
3. Save it where the repo already keeps such notes; match the existing convention, and if there is none, put it somewhere sensible and say where.
