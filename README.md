# Ops Assistant

An internal assistant for the people of an IT-services company. They write or talk to it, and it looks up clients,
creates and changes tasks, finds the answer in the company's own documents and starts internal workflows. It always
has the rights of the person who asks, and it asks for their OK before anything important happens.

![A conversation: the assistant asks before it creates a task](docs/images/chat.png)

| Talking to it | Who may let it do what |
|---|---|
| ![Voice](docs/images/voice.png) | ![Tools and permissions](docs/images/tools.png) |

All companies, people and documents in the pictures are invented.

## What it does

**Chat** — answers appear while they are written. Every step is visible: which tool was used, with what, how long it
took. Answers from documents name the document and open it at the right passage. When nothing in the documents fits, the
assistant is told so. Conversations can be searched, pinned, renamed and continued.

**Voice** — hold a key to talk, or have a conversation without hands. It notices by itself when you have finished,
stops when you interrupt it, and you can say "yes" or "no" when it needs an OK. What was said is in the history like
everything that was written. In the chat, a "yes" works as well as the key.

**Work** — tasks, clients with their contacts and everything that happened, documents that can be uploaded or written
here, workflows with their runs, and an activity log. The assistant is one way to use all this, not the only one. When
two people change the same thing, the second one is told before they replace anything.

**Three languages** — everything is there in English, Russian and Uzbek, also what the server writes: questions before an
action, notifications, the activity log. Everybody reads the same entry in their own language, whoever caused it. The
application begins in the language of the browser, and everybody can choose another one in the menu with their name. The
assistant answers in the language of the question, and writes new tasks and notes in it. Only the voice speaks nothing but
English for now.

**Start page** — for everybody who is not signed in: a recorded conversation in which visitors give the OK themselves,
pictures from the running application, and how it is built. Whoever is signed in gets straight to the chat.

**Administration** — what the assistant may do for each role and each person, its instructions and model with versions
to compare, try out and restore, all conversations, quality and costs per day, person and model, budgets, people and
teams, workflows, and an audit log that nobody can change.

### The tools of the assistant

| Tool | What for | At first |
|---|---|---|
| `get_client_info`, `search_clients` | Clients, contacts, service plan, unfinished tasks | on its own |
| `search_tasks`, `get_task` | Tasks | on its own |
| `create_task`, `update_task` | New tasks; closing, assigning, rescheduling, commenting | asks first |
| `search_knowledge_base` | Passages in documents, by meaning and by exact words | on its own |
| `summarize_recent_activity` | "What happened at Harbor this week?" | on its own |
| `log_activity` | Notes, for example about a phone call | asks first |
| `look_up_colleagues` | Who is responsible, who has time | on its own |
| `list_internal_workflows` | What can be started | on its own |
| `trigger_internal_workflow` | Starting one | asks first |

Everything that changes something asks first. Administrators choose *off*, *asks first* or *on its own* for each
tool and role, with exceptions for single people.
A few things always need an OK, for example cancelling a task, or a workflow that sends data to another system.

**The server enforces this, not the prompt.** A manipulated document can talk the model into *wanting* to close a task.
The call still waits until the person says yes, and the OK is only good for exactly what they were shown: if a name or
a workflow has changed in the meantime, nothing happens and they are asked again.

## Try it

You need Docker with Compose 2.24 or newer.

```bash
infra/create-env.sh                                       # writes .env with random passwords
docker compose --profile app up -d --build --wait         # the first time takes a few minutes
docker compose exec backend python -m app.cli seed-demo   # an invented company with 8 people
```

Open <http://localhost:8090> and choose *Sign in*. `seed-demo` prints who you can sign in as; the password of all of
them is `DEMO_PASSWORD` in `.env`.

**A real model.** Until there is a key, a script plays the assistant and says so. It only knows simple phrases. Put
`ANTHROPIC_API_KEY` into `.env` (or `OPENAI_API_KEY`, or the address of [your own model](#language-models)) and run the
second command again.

**A voice.** Without more setup, the browser listens and speaks. In Chrome that means Google hears it too. To keep it on
your own machine, add `--profile speech`: Whisper listens and Pocket TTS speaks, without a graphics card. It needs
about 2 GB of memory.

For real use, begin with an empty database and make yourself the administrator instead of `seed-demo`:

```bash
docker compose exec backend python -m app.cli create-admin \
  --email you@example.com --name "Your Name" --company "Your Company" --timezone America/New_York
```

Everybody else is invited under *Administration → People*. The application sends no e-mail: it shows you a link, and you pass it on.

## How it is built

| | |
|---|---|
| Frontend | Next.js 15 (App Router), React 19, TypeScript, Tailwind CSS 4, shadcn/ui style components on Radix UI, Framer Motion, TanStack Query |
| Backend | Python 3.12, FastAPI, SQLAlchemy (async), Alembic |
| Data | PostgreSQL 17 with pgvector, Redis |
| Models | Anthropic Messages API (default), OpenAI Responses API, or any server that speaks it |
| Voice | Silero VAD, then OpenAI, ElevenLabs, the self-hosted service in `speech/`, or the browser |
| Jobs | ARQ |
| Files | A folder, or S3 / Cloudflare R2 |
| Operation | Docker Compose, Nginx (gets its own certificate), JSON logs, health checks, Sentry (optional) |

```
 Browser ──HTTPS, SSE, WebSocket──▶ Nginx ──▶ Next.js   pages
                                      │
                                      └─────▶ FastAPI ──▶ Claude, GPT or your own model
                                               │  │  │
                          PostgreSQL ◀─────────┤  │  └──▶ speech: own server, OpenAI, ElevenLabs
                          + pgvector           │  └─────▶ files: folder or S3
                              ▲                ▼
                              └── Worker ◀── Redis   jobs, live updates, limits
                                    │
                                    └──▶ webhooks of other systems
```

```
backend/app/
  api/               the endpoints
  core/              settings, database sessions, tokens, limits, logging
  models/, schemas/  tables; what goes in and out
  services/          the business logic. agent_service.py is the assistant's loop, voice_service.py a spoken
                     conversation, rag_service.py finds passages, workflow_engine.py runs workflows,
                     llm/ and speech/ talk to the providers
  tools/             the assistant's tools: thin layers over the same services the pages use
  prompts/           its instructions, version 0
  worker.py          background jobs
backend/alembic/     migrations, including the row-level security policies
frontend/app/        pages
frontend/components/ chat/, voice/, admin/ and the rest; ui/ holds the building blocks
frontend/lib/        API client, session, live updates, the running answer, sound
speech/              the self-hosted speech service
infra/               Nginx, Postgres roles, backup and restore
docs/                SPEC.md: the original description. PLAN.md: decisions, progress, what was not tested
```

**An answer** begins with `POST /api/v1/chat` and arrives as server-sent events. The assistant's loop reads the rights of
the person, asks the model, runs lookups at the same time and changes one after the other, and stores every step. When
something needs an OK, the run ends there and waits in the database, for minutes or for days. The decision starts it
again. An answer goes on when the browser is closed.

**A spoken question** travels as 16 kHz audio over a WebSocket. The server decides when somebody has finished, sends
the recording to be written down, gives the text to the same assistant, and has every finished sentence spoken while
the next one is still being written. On an M1 Pro with the self-hosted voice, the first sound came 1.7 seconds after the
last word with the key, and after 2.2 with an open microphone, 0.7 of them the pause that tells it that you have
finished. That is without the time a real model needs to think: with DeepSeek Flash, it was 2.5 to 4.4 seconds.

**A question about documents** is searched by meaning (vectors) and by words (full text) at once, and the two rankings
are merged. In a test with 43 questions about the demo documents, the right passage was first in 74 %, among the first
five in 93 %, and always among the twelve that the assistant reads (`backend/tests/test_search_quality.py`).

**A workflow** is written in the admin area: create tasks, notify people, add notes, call another system. Each step is
stored before and after it runs, so a restart goes on where it stopped. How to receive its calls: [docs/WEBHOOKS.md](docs/WEBHOOKS.md).

## Who can do what

| | Support | Manager | Administrator |
|---|---|---|---|
| Clients, tasks, activity | of their teams ¹ | of their teams ¹ | all |
| Create and change tasks, write notes, contacts | ✓ | ✓ | ✓ |
| Contract values, add and change clients | | ✓ | ✓ |
| Documents and workflows | those for them ² | those for them ² | all |
| Add documents | | ✓ | ✓ |
| Assistant, permissions, people, costs, conversations of others, audit log | | | ✓ |

¹ And tasks that they created or that are assigned to them. People can also be marked to see all teams.
² Each has an audience: a team or everybody, and from which role on. Documents can belong to a client as well.

## Security

- **Two layers.** The services ask for what the person may see. PostgreSQL checks again with row-level security on every
  table, and the application signs in with an account that cannot switch it off. A test compares both for every kind of
  person and object. If a query forgets its condition, it still finds nothing it should not.
- **Sessions.** Access tokens last 15 minutes and stay in the memory of the page. Refresh tokens are in an HttpOnly
  cookie and work once; when an old one turns up again, that session ends. Signing out, a new password and deactivating
  somebody count at once, also for open pages and running voice sessions.
- **Passwords** have at least 10 characters and are none of those that everybody tries first. After 10 wrong ones in five
  minutes, that computer has to wait. Guessing from many computers at once is limited, too, and does not lock out the
  person: a browser in which they have signed in before (cookie `ops_device`) counts for itself.
- **The audit log** contains sign-ins, every change and every tool call with who, what, when, from where and in which
  conversation, and also when an administrator searches or reads the conversations of others. A database trigger refuses
  to change or delete entries.
- **What leaves the server.** The question, the conversation so far and what the tools found go to the provider of the
  language model; with a cloud voice, the recordings and the answers go there too. With your own model and the
  self-hosted voice, nothing does: the usage reports of ONNX Runtime and Next.js are switched off as well. Recordings
  are not stored. Error reports to Sentry contain no texts, headers or variables.
- **Workflows** cannot call private networks, their requests are signed, and the secrets are stored encrypted.
- **The databases** are in a Docker network of their own, which only the backend and the worker can reach. Redis wants
  a password as well.

## Run it on a server

On a Linux server with Docker, in the folder of the project (with Docker from the Snap store, somewhere under your home
folder, because it cannot read anything else):

```bash
infra/create-env.sh
```

Then add to `.env`:

```bash
COMPOSE_PROFILES=app,speech
COMPOSE_FILE=docker-compose.yml:docker-compose.prod.yml:docker-compose.https.yml
DOMAIN=assistant.example.com
ACME_EMAIL=you@example.com
ANTHROPIC_API_KEY=…
```

The domain has to point to the server, and ports 80 and 443 have to be open. Nginx gets the certificate from Let's Encrypt
and renews it; with that you accept [their terms](https://letsencrypt.org/repository/). Start it, and create the first
administrator:

```bash
docker compose up -d --build --wait
docker compose exec backend python -m app.cli create-admin --email … --name … --company …
```

**Behind a tunnel or another proxy** that takes care of HTTPS (Cloudflare Tunnel, Caddy, a load balancer), leave out
`docker-compose.https.yml` and `ACME_EMAIL`. The application then listens on `127.0.0.1:8090` and expects exactly one
proxy in front of it. With more, set `TRUSTED_PROXY_HOPS` to their number plus one: the limits for wrong passwords and
the audit log need the real address of the visitor. Whoever comes with `http://` is sent on to `https://`, as long as the
proxy says so in `X-Forwarded-Proto`.

**With a Cloudflare Tunnel of its own**, use `docker-compose.tunnel.yml` in place of `docker-compose.https.yml`. The tunnel
is one more container. The application then opens no port at all, and other tunnels on the same computer stay as they are.
The file says how to create the tunnel.

**On a computer that does other work as well**, add `docker-compose.shared.yml` at the end of `COMPOSE_FILE`. The
application then never takes more than a fixed share of the processors and the memory.

**Only for yourself, without a public address**, use `COMPOSE_FILE=docker-compose.yml:docker-compose.shared.yml`. The
application then only listens on `127.0.0.1` of the server. `ssh -N -L 8090:127.0.0.1:8090 your-server` brings it to
http://localhost:8090 on your own computer, for as long as the command runs. The microphone works there, too.

**HTTPS is not optional.** Browsers only open the microphone on `https://` addresses and on `localhost`, and in
production the sign-in cookie is only sent over HTTPS.

**Without a key, nothing answers.** In production the script that plays the assistant is only used when you ask for it with
`LLM_PROVIDER=demo`, so that nobody takes it for the real thing.

**Another model** — `infra/use-model.sh deepseek` (or `anthropic`, `openai`, `demo`) asks for the API key, writes it to
`.env` without showing it, and restarts what needs it.

**Update** — `git pull && docker compose up -d --build --wait`. Migrations run first.

**Backup** — `infra/backup.sh /path/to/backups` saves the database and the files. Run it every day with cron and copy the
result to another machine, with `SECRET_KEY` from `.env`. `infra/restore.sh <folder>` puts it back, also on a new server:
create `.env` with the old `SECRET_KEY`, then run it. It restores into a second database first, so a broken backup does
no harm.

**Watch it** — `/api/v1/health/live` says that the process runs, `/api/v1/health/ready` that database and Redis answer and
whether the worker does. `docker compose logs -f backend worker nginx` shows one JSON object per line, and `request_id`
connects them. When something unexpected fails, the message on the page ends with a reference: the beginning of that id.
Set `SENTRY_DSN` to collect errors.

**The frontend belongs next to the backend.** Voice and live updates use WebSockets under the same address as the pages.
On a host such as Vercel, chat and everything else would work through `BACKEND_URL`, but those two probably would not.

**A managed database** needs pgvector 0.8 or newer and the second account from `infra/postgres/init/01-app-role.sh`. The
backend refuses to start with an account that can get around row-level security. This variant is not tested.

## Settings

Everything is explained in [`.env.example`](.env.example). What administrators change while it runs, such as
instructions, model, permissions, budgets and how long conversations are kept, is in the admin area.

If nobody else should read what this is, `LANDING_PAGE=off` takes the start page away. The address then opens the sign-in
page.

### Language models

| | `.env` |
|---|---|
| Claude (default: Opus 5.6) | `ANTHROPIC_API_KEY`, `ANTHROPIC_MODEL` |
| OpenAI | `OPENAI_API_KEY`, `OPENAI_MODEL` |
| DeepSeek | `OPENAI_BASE_URL=https://api.deepseek.com`, `OPENAI_API_KEY` with the key from DeepSeek, `OPENAI_MODEL=deepseek-flash` |
| Your own, for example Ollama | `LLM_PROVIDER=openai`, `OPENAI_BASE_URL=http://host.docker.internal:11434/v1`, `OPENAI_MODEL=…` |

- Anthropic offers Claude Opus 5.6 only to accounts with 30 days of data retention. If the model declines a request for
  safety reasons, Anthropic passes it on to another Claude model (`fallbacks`).
- Ollama only answers programs on the same computer at first, and on Linux, containers do not count as that. Start it with
  `OLLAMA_HOST=172.17.0.1` there (Docker's own network, not the internet). The model needs to be good at calling tools.
  After five minutes without a question, Ollama removes it from memory, and loading it again can take minutes;
  `OLLAMA_KEEP_ALIVE=-1` keeps it there. An answer may take ten minutes in all (`ANSWER_TIMEOUT_SECONDS`).
- With DeepSeek, `deepseek-flash` is the better choice here. Both models passed the same twelve conversations, but
  `deepseek-v4-pro` took longer and cost three to four times as much. DeepSeek charges half outside of its busy hours
  (01:00 to 04:00 and 06:00 to 10:00 UTC, Monday to Friday), and the application calculates with that. The list of models
  shows the prices of the busy hours.
- Costs are calculated with the prices in `backend/app/services/pricing.py`, which are from December 2026. For other models,
  and for other services on the internet, set `MODEL_PRICES`; until then, the admin area says that a price is missing.
  Budgets, for a month and for each person within 24 hours, are in the admin area; both are off at first.
- Whichever service you choose gets the questions and everything that the assistant looks up for them. Only a model of your
  own keeps that in the house.

### Speech

| | Listening | Speaking |
|---|---|---|
| Self-hosted (`--profile speech`) | Whisper `small.en` | Pocket TTS |
| OpenAI (`OPENAI_API_KEY`) | `gpt-transcribe` | `gpt-realtime-2.1-mini` |
| ElevenLabs (`ELEVENLABS_API_KEY`, `ELEVENLABS_VOICE`) | | `eleven_v4_turbo` |
| The browser | Web Speech API | Web Speech API |

`auto` takes OpenAI if there is a key for it, else the self-hosted service if it runs, else the browser. With DeepSeek or
a model of your own, recordings are never sent to OpenAI unless you set `VOICE_STT=openai`.

Pocket TTS and the browser speak only English here, and the voice page says so to everybody who reads it in another
language. People can speak other languages if both sides know them: OpenAI or `WHISPER_MODEL=small` for listening, and a
voice from OpenAI or ElevenLabs. Even then, the question before an action is asked in English, and answered with "yes" or
"no". This has not been tried with real services.

## Develop

You need [uv](https://docs.astral.sh/uv/) and Node.js 22 as well.

```bash
infra/create-env.sh
docker compose up -d --wait                 # only Postgres and Redis

cd backend
uv venv --python 3.12 && . .venv/bin/activate
uv pip install -r requirements-dev.txt
alembic upgrade head
python -m app.cli seed-demo                 # or create-admin
uvicorn app.main:app --reload --port 8020   # http://localhost:8020/api/docs
arq app.worker.WorkerSettings               # in a second terminal: documents and workflows

cd frontend                                 # in a third one
npm ci
npm run dev                                 # http://localhost:3020
```

`docker compose --profile speech up -d` adds the voice. With another port for the backend, start the frontend with
`BACKEND_URL=http://localhost:… npm run dev`. After changing the API, update the types of the frontend:

```bash
cd backend && python -m app.cli openapi --output ../frontend/types/openapi.json
cd ../frontend && npm run api:types
```

### Texts and languages

The code says everything in English, and this English text is the key to its translations:

```tsx
t("Assigned to {name}", { name })                          // a page: frontend/lib/speak.ts
say("Closed task #{number}: {title}", number=7, title=…)   # the server: backend/app/core/language.py
```

They are in `frontend/lib/words` and `backend/app/words`, one file for each language. A new text needs a line in each of
them: TypeScript and the tests say which one is missing, or no longer used. Names, tasks, documents and everything else
that people have written stay as they are.

The assistant answers in the language of the question. The server recognizes these three itself
(`backend/app/core/written.py`), and leaves all others to the model.

### The start page

The texts are in `frontend/lib/landing/texts`, one file for each language. The sound is a recording of the real
application, and `frontend/lib/landing/recording.ts` says what happens in it and when. New pictures, after a change to
the pages of the application:

```bash
cd frontend && npm run pictures             # with a real model, the speech service and the demo company
npm run pictures -- chat-ru voice-uz        # only some
```

The answers in them come from the model and are different every time, so read them before you keep them.

### Tests

```bash
cd backend && pytest -n auto                # real Postgres and Redis, with throw-away databases
pytest -m live tests/test_real_model.py     # with a real model: needs a key and costs a little
cd frontend && npm test                     # logic
npm run test:e2e                            # the application on http://localhost:8090, with the demo company
E2E_VOICE=1 npm run test:e2e                # and people who talk to it; needs the speech service
```

The browser tests sign in with `DEMO_PASSWORD` and expect the scripted model (`LLM_PROVIDER=demo`) and
`MESSAGES_PER_MINUTE=300`. They cover the start page, chat, approvals, tasks, documents, workflows, the admin area, every
page in every language, the keyboard, a phone, the engines of Safari and Firefox, and the part of WCAG 2.2 AA that can be
checked automatically (`npx playwright install` gets the browsers). In the voice tests a spoken recording goes into the microphone of the
browser, and what comes out of the loudspeaker is written down again and compared.
`.github/workflows/ci.yml` runs everything except the tests with a real model, in a private repository the browser tests
only by hand (*Actions → CI → Run workflow*).

What was tested by hand, on which machines, and what was not, is in [docs/PLAN.md](docs/PLAN.md).

## Good to know

- **Memory.** The model that finds passages by meaning takes about 500 MB in every process that uses it: two of the
  backend in production, and the worker. Plan with 3 GB, and 2 GB more for the self-hosted voice. `WEB_CONCURRENCY=1` saves
  one process.
- **Documents.** PDF, Word, text, Markdown and CSV, up to 25 MB. Scanned pages without text cannot be read.
- **Languages.** The Russian and Uzbek texts have not been read yet by anybody whose language it is. For documents that are
  not in English, change `EMBEDDING_LOCAL_MODEL` before the first upload, or run `python -m app.cli reindex` afterwards.
- **The voice is made by a computer**, and people should know that when they hear it. The licence of Pocket TTS forbids
  using it to imitate somebody without their consent.

## Licences

The code is under the [MIT License](LICENSE). It comes with a list of common passwords from
[SecLists](https://github.com/danielmiessler/SecLists), [also MIT](backend/app/core/common_passwords.LICENSE.txt). The
images also contain models of others:

| | Licence |
|---|---|
| [Whisper](https://github.com/openai/whisper) through [faster-whisper](https://github.com/SYSTRAN/faster-whisper) | MIT |
| [Pocket TTS](https://github.com/kyutai-labs/pocket-tts) by Kyutai | code MIT, model CC BY 4.0 |
| [Its voices](https://huggingface.co/kyutai/tts-voices): *alba* by Alba MacKenna; *anna* (used here), *azelma*, *charles*, *eponine*, *eve*, *fantine*, *george*, *jane*, *mary*, *michael*, *paul* (the visitor on the start page) and *vera* from the VCTK corpus, University of Edinburgh | CC BY 4.0 |
| *bill_boerst*, *caro_davy*, *peter_yearsley*, *stuart_bell* from Voice-Zero; *javert*, *marius* from the Unmute Voice Donation Project | CC0 |
| [Silero VAD](https://github.com/snakers4/silero-vad) | MIT |
| [bge-small-en-v1.5](https://huggingface.co/BAAI/bge-small-en-v1.5) by BAAI | MIT |
| [Atkinson Hyperlegible Next and Mono](https://www.brailleinstitute.org/freefont/) by the Braille Institute | SIL OFL 1.1 |
| [Onest](https://github.com/simpals/onest) by the Onest Project Authors, for Russian letters | SIL OFL 1.1 |
