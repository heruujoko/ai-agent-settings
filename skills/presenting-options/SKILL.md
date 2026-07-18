---
name: presenting-options
description: Present concise human decision options with trade-offs. Use when an agent must ask the user to choose between approaches, clarify scope, approve a risky action, resolve ambiguity, or decide among viable next steps.
disable-model-invocation: true
---

# Presenting Options

When human input is needed, make the decision easy to answer. Do not ask a broad open-ended question when you already know the realistic choices.

## Rules

- Ask only when the decision is genuinely blocking, changes risk, or materially changes the result.
- Present 2-4 concrete, mutually exclusive options.
- Put the recommended/default option first when one is defensible.
- Explain the practical impact of each option, not just the implementation difference.
- Name the trade-offs plainly: speed, quality, risk, cost, reversibility, and follow-up work.
- Keep each option actionable so the user can answer with the option name.
- State what you will do by default only when it is safe to continue without an answer.

## Format

Start with one sentence naming the decision. Then use a Markdown table:

| Option | Impact | Pros | Cons | Best when |
| --- | --- | --- | --- | --- |
| A - Recommended | What changes if we choose this | Main upside | Main downside or risk | When this is the right fit |
| B | What changes if we choose this | Main upside | Main downside or risk | When this is the right fit |

End with one direct question, for example:

`I recommend Option A because it keeps the scope tight and preserves reversibility. Which option should I use?`

## Avoid

- Asking "What do you want me to do?" without options.
- Hiding uncertainty, risk, or extra work.
- Offering too many options.
- Presenting internal implementation details as if they are user-facing trade-offs.
- Including an obviously bad option just to make the table look balanced.
