---
name: mindset-build-the-lever
description: "Apply when hand-done work would recur or must be re-proven, when a result needs to be regenerable or contractable, when a problem proves flaky historically or deterministically, or when deciding whether a check belongs in the project's tests or stays a throwaway."
---

# Build the Lever

After learning the recipe of a problem by hand, codify it: build the tool that
does the work or proves the result — script, codemod, verify harness — instead
of repeating the hand-work.

**Why:** the lever turns the work into a contract — verifiable and regenerable,
easily rerun in the future. The artifact is the proof; nobody re-derives it or
trusts a report.

## When the lever is earned

- Hand-code first. The lever is made after learning the recipe of the problem;
  no recipe, no lever.
- Gate is triviality. Trivial one-off work stays hand-work; non-trivial work
  earns the lever.
- Proven flaky — historically or deterministically — earns the lever regardless
  of size.

## The lever is the contract

- One command a reviewer can rerun; no tribal knowledge, no memory of it.
- The future run regenerates the result instead of re-deriving it.

## Worthy gate — when a lever is committed

- A single-use lever, unable to be reused, is not committable; it stays throwaway.
- A good lever reproduces the problem and verifies it over and over; that lever
  is committable — as part of the unit tests.

## Guide for making levers

- Mechanical levers live in a dedicated directory: `test/levers/` in the project
  repository.
- Levers may generate output; keep output in tmp folders — the OS tmp location
  differs, never hardcode it.
- Levers, like tests, can be seeded and cleaned.
- Cleaning is performed after each done — every run.
