# Design decisions

The choices that shaped the project, with the alternatives and the price paid for each.

## 1. A pipeline instead of a speech-to-speech model

**Decision:** speech-to-text, a language model with tools, and text-to-speech run as separate
streaming stages.

**Why:** each stage can be swapped, tested and measured by itself, and the text in between makes
tool calls checkable.

**Cost:** more moving parts, and every stage adds latency.

## 2. Rules live in code, not in the prompt

**Decision:** `DepartureInquiry` owns which stops were offered, which one is confirmed and what may
be answered. The model only interprets speech and phrases replies.

**Why:** a prompt is a request, not a guarantee. Code can be tested without calling a model.

**Cost:** the tools need explicit states such as `needs_readback`, and the model has to react to
them sensibly.

## 3. Confirmation must happen in a later turn

**Decision:** a stop can't be confirmed in the same caller turn in which it was offered. The check
counts the caller's messages in the conversation history.

**Why:** otherwise the model could search and confirm in one step, and the caller would never hear
the read-back.

**Rejected:** matching words like "ja" in code, because people confirm in many ways. Also rejected:
the framework's end-of-turn hook, because text input bypasses it.

## 4. One application, two processes

**Decision:** a modular monolith with a web process and a voice process.

**Why:** the voice worker has a different lifecycle from the web app, but both need the same rules
and settings.

**Rejected:** microservices. Nothing here needs to be deployed or scaled separately yet.

## 5. Shared tables with row-level security

**Decision:** all operators share one schema. Queries filter by tenant, and PostgreSQL enforces the
same filter for a role that doesn't own the tables.

**Why:** a forgotten filter then returns nothing instead of another operator's data.

**Rejected:** one schema or database per operator, which multiplies migrations with little benefit
at this size.

**Cost:** the tenant has to be set in every transaction, and tests must use the restricted role to
mean anything.

## 6. The operator is bound on the server

**Decision:** the browser sends a name from a fixed list. The server signs the matching ID into the
token, and the worker checks it again.

**Why:** neither the caller nor the model should be able to change whose data is used.

## 7. A plain web page instead of a frontend framework

**Decision:** static HTML, CSS and JavaScript served by FastAPI, with the LiveKit browser library
loaded from a CDN.

**Why:** the page has one picker, a few buttons and a transcript. A React or Next.js starter would add
a second toolchain, a second lockfile and another CI job.

**Cost:** more manual DOM code. Worth revisiting if the interface grows.

## 8. No live departures without a licence

**Decision:** the assistant says that departures are unavailable until a source has been authorised
for this use. Passenger websites aren't scraped, and timetable data is never presented as live.

**Why:** being able to read data doesn't mean being allowed to republish it. See
[data-sources.md](data-sources.md).

**Cost:** the most obvious feature is missing from the public demo.

## 9. Invented stops for the demo

**Decision:** each operator has the same six made-up stops, with IDs starting with `SYN:`. Two of
them, "Hauptbahnhof" and "Hauptbahnhof Süd", are deliberately easy to confuse.

**Why:** it exercises the clarification dialogue without needing licensed data, and nobody can
mistake the records for real ones.

## 10. Missing configuration fails loudly

**Decision:** incomplete or invalid settings stop the application. Without LiveKit credentials the
session endpoint returns 503. Tests without their configuration fail instead of being skipped.

**Why:** a silent fallback looks like success until somebody relies on it. Validation errors never
repeat the value that was supplied, because it may be a password.

## Still open

| Question | Current state |
|---|---|
| Text-to-speech provider | Gradium was chosen because LiveKit's documentation lists German voices for it; a comparison with Cartesia and AssemblyAI is planned |
| Embedding model for the knowledge search | Not chosen; vector dimensions are fixed only after that |
| Telephone access | Optional, after the browser version is complete |
