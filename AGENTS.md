\# Project: Cold-mailing tool for India startups (Proofr assignment)



\## Goal

A user uploads a CV. The tool extracts their profile, ranks Indian startup

founders by what they have in common with the user, drafts a personalised

cold email for each, lets the user edit and test-send it to themselves,

and tracks outreach status. Deadline: Mon 7 Dec 2026, 6 PM IST.



\## Hard rules

\- NO paid APIs and NO API keys. Open-source or free only.

\- LLM: Ollama at http://localhost:11434, model from env OLLAMA\_MODEL

&#x20; (default qwen2.5:3b). Embeddings: Ollama model nomic-embed-text via /api/embeddings.

\- NEVER commit secrets. Use .env (gitignored) and commit .env.example.

\- NEVER send email to real founders. Sending goes only to the user's own

&#x20; address (SMTP via env vars). Real founder sends are disabled in code.

\- Respect robots.txt and site terms for any data collection. No scraping

&#x20; of LinkedIn or any site that forbids it.

\- Every fact in a generated email must come from the user's profile or the

&#x20; founder's record. Do not invent facts. If no shared fact exists, say so

&#x20; and write a short honest email without fake common ground.



\## Stack

\- Backend: Python, FastAPI, SQLite (SQLAlchemy), pydantic. In /backend

\- Frontend: React + Vite + Tailwind. In /frontend

\- Data scripts and the seed database: /data

\- Methodology notes: /docs



\## Working style

\- Build in small steps. After each step: run it, show me the result, stop.

\- Keep it simple and frugal. No new dependencies without telling me why.

\- Small files, clear names, short comments explaining WHY.

\- Every endpoint returns typed JSON. Handle LLM failures with a fallback,

&#x20; never crash.

\- Do not rewrite files I did not ask about.



\## Screens (mirror the reference tool, simplified)

Onboarding (CV upload) -> Dashboard -> Startups/Founders (ranked table +

founder detail with "why they match") -> Drafts (editable email beside the

founder profile) -> Tracker (Contacted / Replied / Meeting set / Completed).

Skip: auth, meetings calendar.

