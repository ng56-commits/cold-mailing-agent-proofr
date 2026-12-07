# Coldstart: cold emails to Indian startup founders

A small tool that helps a student reach founders of Indian startups. Upload your CV, get a ranked list of startups and founders with reasons, review a personalised email, send a test to yourself, and track outreach.

Everything runs locally with free and open-source tools. No API keys are needed.

**The tool never emails founders.** The only send is a test email to your own address. You send real emails yourself from your own inbox, then mark them as sent here.

## Screenshots

| People: ranked startups with reasons | Messages: editable draft and the facts it may use |
| --- | --- |
| ![People](docs/screenshots/people.png) | ![Messages](docs/screenshots/messages.png) |

![Profile](docs/screenshots/profile.png)

## What it does

1. **Profile:** upload a CV (PDF). A local LLM extracts skills, interests, projects and past companies. You can edit them.
2. **People:** startups ranked for you, each with reasons built only from real overlaps (shared interests, tech terms, founder college or company, hiring status).
3. **Founder view:** the founder's role, background and the public source of that bio.
4. **Messages:** a drafted email you can edit. A panel shows the facts the email is allowed to use, and any name or number not in that list is blocked.
5. **Test send:** sends the draft to `TEST_SEND_TO` only.
6. **Pipeline:** draft, contacted, replied, meeting set, completed.

## Stack

- Backend: FastAPI, SQLite, pypdf
- Frontend: React 18 and Vite
- LLM: Ollama with `qwen2.5:3b`
- Embeddings: Ollama with `nomic-embed-text`
- Data: yc-oss public API, a hand-curated CSV, and public founder bios (no LinkedIn)

## Setup

Requirements: Python 3.11+, Node 18+, and [Ollama](https://ollama.com) installed and running **before** you start the app. Allow about 4 GB of free RAM for the models.

```bash
# 1. Models
ollama pull qwen2.5:3b
ollama pull nomic-embed-text

# 2. Backend
pip install -r backend/requirements.txt
cp .env.example .env          # Windows: copy .env.example .env

# 3. Database (run from the project root, in this order)
python data/build_db.py
python data/extract_founders.py   # rerun after every build_db.py

# 4. Run the backend
uvicorn backend.main:app --reload

# 5. Run the frontend (second terminal)
cd frontend
npm install
npm run dev
```

Open http://localhost:5173. Keep Ollama running. The first CV upload and the first ranking can take a couple of minutes on CPU.

## Test send (optional)

Add SMTP details to `.env`. For Gmail, create an app password.

```
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_USER=you@gmail.com
SMTP_PASS=your-app-password
TEST_SEND_TO=you@gmail.com
```

`.env` is gitignored. Never commit it.

## Rebuilding the data (optional)

```bash
python data/fetch_yc.py        # downloads yc-oss, keeps India
python data/tag_startups.py    # keyword prefilter, then LLM classification
python data/build_db.py
python data/extract_founders.py
```

## Founder emails

`data/find_emails.py` finds and checks founder addresses using public pages, pattern guesses, MX lookups and an SMTP RCPT-TO probe. It never sends a message. Results are written to `data/private/` (gitignored) and only masked addresses are printed. The committed database contains no email addresses.

```bash
python data/find_emails.py --limit 5
python data/find_emails.py --no-smtp   # skip the SMTP probe
```

## Limitations

- 121 startups, but only 12 have founder profiles. Other drafts are addressed to the team.
- A 3B local model can make mistakes. Every email is checked against a fact list, but the checker cannot catch every exaggeration, so read each draft before sending.
- Email "verified" means the mail server accepted the address (SMTP), not that it is deliverable. Port 25 is often blocked on home networks.
- Single user, runs locally, no login and no hosted demo.

## Methodology

Approach, data sourcing, email-finding, costs and trade-offs: https://docs.google.com/document/d/1c-KaG-F8IpElYGbZVS-iKv8k-BE3NUraaHbRCaJtu6s/edit?usp=sharing

## Privacy and rules

- No API keys in the repo.
- CVs and `data/private/` are gitignored.
- Only public sources are used, and `robots.txt` is respected.
- No real founders are emailed by this tool.

See the Methodology Doc for approach, costs and limitations.
