# Build plan and log

The specification is [SPEC.md](SPEC.md) (unchanged copy). This file is the only tracker:
what is being built, what was decided and why, what is done, what was not tested.

## Phases

- [x] 1. Foundation: settings, database with row-level security, auth, teams, people
- [x] 2. Domain: clients, tasks, knowledge base (hybrid RAG), activity and audit log, notifications
- [x] 3. Workflows: definitions, worker execution, live runs
- [x] 4. Assistant: LLM providers, tools, permission engine, approvals, cost tracking, versioned configuration
- [x] 5. Voice: speech-to-text, text-to-speech, voice activity detection, WebSocket session, self-hosted speech service
- [x] 6. Frontend: design system, chat, voice, history, tasks, clients, knowledge, workflows, admin
- [x] 7. Operations: Compose, Nginx, HTTPS, CI, backups
- [x] 8. Verification: test suites, browser tests, spoken round trip, real local model, independent reviews
- [x] 9. README, screenshots, final state
- [x] 10. Start page in English, Russian and Uzbek
- [x] 11. The whole application in English, Russian and Uzbek
- [x] 12. On a computer that does other work as well
- [x] 13. On the internet, through a tunnel of its own

## Decisions

**One company, several teams.** The specification describes an internal tool ("organization/team scoping"), so
this is not a multi-tenant SaaS. Clients belong to a team; people belong to one or more teams. Admins, and
people marked "all teams", see everything. Scoping is enforced twice: in the services, and by Postgres
row-level security under a database role that cannot bypass it.

**Roles**: support < manager < admin. Contract values are visible from manager upwards, in the interface and
to the assistant alike.

**Tool permissions** are a matrix: for each role and tool `off`, `ask` or `auto`, plus exceptions per person.
`off` tools cannot be called; the model is only told that they are switched off, so that it can say so. `ask` ends
the run until the person confirms, in the server, not in the prompt. A tool can raise `auto` to `ask` for a
particular call, never the reverse. The assistant never has more rights than the person it works for: tools call
the same services as the interface.

**An OK is only good for what the card showed.** Before an approved call runs, the server works out once more what it
would do. If that is no longer what the person saw (a workflow was edited, a name now means somebody else), nothing
happens and they are asked again. The rights are read again before every step as well, because a model can think for
minutes.

**An answer does not need its listener.** It goes on when the page is closed, and the page shows it when it comes back.
Only "Stop" ends it. A spoken answer is different: when the tab is closed, nobody hears it, so it ends, and what was
said so far stays in the history.

**Everybody's own rights, with few and named exceptions.** A database session either belongs to a person, and then
row-level security applies, or to the system, with a reason that is written next to it. For single statements that
have to look further than the person may (handing a task over to another team), `policies_lifted()` steps aside after
the check in the code.

**Yes means yes to this.** "Always confirm important actions" (specification) is taken to include notes: everything that
changes something asks first, until an administrator decides otherwise. A yes can also be typed or spoken. It only counts
if one single action is waiting, if the sentence is a plain yes, and in a conversation by voice only after the question
has been read out. Anything else is a new message.

**Agent loop on the Messages API**, not a framework or a hosted agent: approvals must pause and resume,
every step has to be stored and audited, and the specification puts the loop in `agent_service.py`.

**Providers** behind one interface: Anthropic (default `claude-opus-5-6`), OpenAI Responses API (also any
compatible server, for example Ollama), and a scripted demo provider for running without a key.

**Language models in production are chosen, never assumed.** Without a key, the scripted model answers during
development. In production nothing answers, unless `LLM_PROVIDER=demo` says so: nobody at work may take scripted
answers for real ones.

**The assistant's configuration has versions**: instructions, model, effort, steps, the way it speaks. Version 0 is part
of the code. A draft can be tried without publishing it; in a trial, tools read for real and only pretend to write.
Every answer and every cost remembers its version.

**Voice.** Browser microphone → WebSocket (PCM16, 16 kHz) → voice activity detection on the server (Silero)
→ speech-to-text → the same agent as chat → text-to-speech sentence by sentence → playback, with barge-in.
Speech providers: OpenAI, ElevenLabs (speech output), self-hosted, or the browser's Web Speech API.

**OpenAI speech output uses the Realtime API.** `tts-1`, `tts-1-hd` and `gpt-4o-mini-tts` stop on 2027-01-06,
`whisper-1` and `gpt-4o-transcribe` on 2027-02-26 (developers.openai.com/api/docs/deprecations, read
2026-12-23). Hence `gpt-realtime-2.1-mini` for speech and `gpt-transcribe` for transcription.

**Self-hosted speech** is its own container with OpenAI-compatible endpoints: faster-whisper (MIT) and Kyutai
Pocket TTS (MIT). Kokoro was passed over because its phonemizer needs espeak-ng (GPL-3.0); Supertonic's
repository is archived.

**WebSockets open with a ticket** that works once, for 30 seconds. Browsers cannot send a token in a header there, and a
token in the address would end up in logs.

**Administrators can read every conversation**, as the specification asks for. Each time they open or search the
conversations of others, the audit log says so.

**Guessing passwords** is limited for each address, and for each account across all addresses. So that nobody can lock
out a colleague that way, a browser in which somebody has signed in before counts for itself (cookie `ops_device`).
New passwords are compared with the most common ones from leaks, and with names that everybody in the company knows.

**Budgets count the last 24 hours**, not the calendar day: a day depends on the time zone, and people can choose theirs.

**Names of clients are unique within a team.** Across teams they are not, and nobody is told, because the message would
give away the clients of another team.

**Files are read in a process of their own**, with limits for time, memory and size: a small Word file can unpack to
gigabytes. Who is sending a file is checked before the file is accepted.

**Redis has a password, and its jobs are JSON.** ARQ's own format would let anybody who can write to Redis run code in the
worker. Both databases are in a Docker network that Nginx, the frontend and the speech service cannot reach.

**Nobody is told how it is used.** ONNX Runtime 1.32 reports to Microsoft unless `ORT_DISABLE_TELEMETRY` is set before it is
loaded; that happens first of all in `app/__init__.py` and `speech/__init__.py`.

**The frontend runs in Docker next to the backend.** The specification says "Vercel or Docker". Voice and live updates
need WebSockets under the same address as the pages, and Vercel's documentation does not say whether its rewrites pass
them on to another server (vercel.com/docs/routing/rewrites, read 2026-12-23).

**HTTPS without another program.** The official Nginx image has a module that gets and renews certificates
(`ngx_http_acme_module`), so there is neither certbot nor a cron job.

**Nobody replaces what they have not seen.** Two people can have the same thing open. Forms for tasks, clients and the
readers of a document send only the fields that were changed. Articles, workflows and the assistant's configuration are
saved as a whole, so they come with a fingerprint of their content (`core/basis.py`), which goes back with the change. If
somebody else has saved meanwhile, the server refuses, the page says so, and the next click replaces it knowingly.

**What somebody has begun to write is kept** until it is sent or thrown away, also when they look at another page or the
session ends. A comment or a note makes room for the next one at once, and comes back if it could not be sent.

**Finding documents** merges two rankings, by meaning and by words. Equally good passages share a place, so that the
result does not depend on chance. If no passage is close enough to the question, the search says so, to people and to the
assistant, and still shows the closest ones. Measured with 43 questions that the demo documents answer and 40 that they do
not, in `backend/tests/test_search_quality.py`: the note was wrong for 4 of the 43, and missing for 4 of the 40.

**Error reports** contain nothing that people wrote or said, and no measurements unless asked for
(`SENTRY_TRACES_SAMPLE_RATE`).

**Costs** are stored per model call in millionths of a US dollar, from a price table with source and date.

**The start page promises only what was seen.** The conversation on it is a recording of the application with DeepSeek, one
with a yes and one with a no; the times in "What happens in the pause" are from the same recording. Its pictures are taken by
a script from the running application, with the invented company, in the language of the page. It says that voice only works
in English, and that only DeepSeek was tested. There is no account to try things out: every question of a visitor would be paid by whoever runs it.

**Three languages without a library.** One page, one file of texts each, and TypeScript complains when one is missing. The
middleware chooses by what the browser asks for; `/en`, `/ru` and `/uz` are addresses of their own, for links and search
engines.

**The whole application in three languages** (phase 11). The English sentence in the code is the key: `say("Closed task
#{number}: {title}", …)` on the server, `t("New task")` in the pages. So the code stays readable, and English needs no file of
its own. Each side has one file per language, and tests find what is missing or no longer used.
What the server writes down for people to read later (log, notifications, approval cards, results of workflows, problems with
documents) keeps its pattern and its values. Everybody reads it in their own language, whoever caused it.
The language comes from the person's profile, before that from the last choice on this device, else from the browser. The
model is told everything in English and answers in the language of the question. Which one that is, the server finds out for
these three (`backend/app/core/written.py`), because a small model follows the language around the question now and then;
for all others, the model decides. What people have written is never translated: names, tasks, documents, workflows. **Voice
stays English**, because the self-hosted speech recognition and voice know nothing else, and the browser is asked for
English too. The voice page says so to everybody who reads it in another language, suggests only what it can understand, and
the model is told to answer in English. The instructions for the model stay English as well, also those that administrators
see and change.

**Onest for Russian letters.** Atkinson Hyperlegible Next has none, so the computer's Arial took their place, without a bold
version. Onest is the closest in weight and height of the six that were compared, and adds 16 KB, only where there are such
letters.

**On a computer that does other work as well** (phase 12), nothing else there may have to be changed, stopped or restarted
for the assistant, and it must not be able to take over the machine. So `docker-compose.shared.yml` limits every service, and
tells the models for search and speech how many processors they may use, because they take all that they find. With
`docker-compose.tunnel.yml` it has a Cloudflare Tunnel of its own, as one more container and without an open port. The key of
the model is entered on the server itself and stays invisible (`infra/use-model.sh`).

**Behind a tunnel or proxy** (phase 13), Nginx itself sends visitors from `http://` to `https://`. Cloudflare can do that, too,
but only for a whole domain, and other projects may be on the same one. `no-transform` keeps it from changing the pages: it can
put scripts of its own into them, which their rules would block. The tunnel only logs what stops it, because when a visitor
leaves early, it writes down the whole address, with the secret part of an invitation or what somebody searched for.

**Ports** on the development machine: web 8090, Postgres 5434, Redis 6381, API 8020, frontend 3020 (the
usual ones are taken by other projects).

## From the specification to the code

| Specification | Where | Tested in |
|---|---|---|
| Chat with streaming, full history | `api/chat.py`, `components/chat-interface.tsx`, `lib/assistant.tsx` | `test_agent.py`, `e2e/chat.spec.ts` |
| Tool calls are visible | `components/tool-call-card.tsx` | `e2e/chat.spec.ts` |
| Speech to text and back, hold to talk or open microphone | `services/voice_service.py`, `services/speech/`, `speech/`, `lib/voice.ts` | `test_voice.py`, `test_speech.py`, `e2e/voice.spec.ts` |
| Look up clients, create and update tasks, summarize activity, search documents, start workflows | `app/tools/` (12 tools, all seven names of the specification) | `test_tools.py`, `test_real_model.py` |
| Role-based permissions for tools | `services/permission_service.py`, `/admin/tools` | `test_access.py`, `test_agent.py`, `e2e/admin.spec.ts` |
| Conversations across people, performance and costs | `/admin`, `/admin/conversations`, `services/stats_service.py` | `test_usage.py`, `e2e/admin.spec.ts` |
| Configuration of prompt and tools | `/admin/assistant` with versions, drafts and trials | `test_assistant.py`, `e2e/admin.spec.ts`, `e2e/company.spec.ts` |
| Audit log of every action | `activity_service.audit()`, `/admin/audit`, a trigger against changes | `test_activity.py`, `test_access.py` |
| Scoping by organization and team | `services/access.py`, row-level security in the migration | `test_access.py` |
| JWT, access and refresh | `core/security.py`, `services/auth_service.py` | `test_auth.py`, `e2e/auth.spec.ts` |
| pgvector for the knowledge base | `services/rag_service.py` | `test_documents.py`, `test_search_quality.py` |
| Background jobs with ARQ and Redis | `worker.py`, `services/workflow_engine.py` | `test_workflows.py`, `test_races.py` |
| Docker Compose, Nginx, Let's Encrypt | `docker-compose*.yml`, `infra/` | by hand, see below |
| JSON logs, health endpoints, cost tracking | `core/logging.py`, `api/health.py`, `services/usage_service.py` | `test_core.py`, `test_usage.py` |

## Log

- 2026-12-23: project started. Infrastructure code adapted from an earlier project of the author
  (sessions with row-level security, SSE, refresh-token rotation, chunking, Nginx); the domain, permission
  engine, workflows, voice, configuration and interface are new.
- 2026-12-23: all parts built. Three independent reviews, two of security and correctness and one of usability, made
  58 findings (a few of them twice), most of them reproduced with a test. All are fixed. The most instructive ones: an
  "okay" while the question was still being read out approved it; jobs in Redis could have run any code; a colleague could be
  impersonated by taking their name; the invitations of a removed administrator still worked; the audit log showed refused
  actions like executed ones.
- 2026-12-23: a fourth review, of what had changed since then, made 23 more, all reproduced and all fixed, each with a
  test. The most instructive ones: "Approved?" counted as a yes; a form that had been open for a while made a document
  public again that a manager had just hidden; a date was saved while somebody was still typing it. While checking the
  corrections, one more came up: after interrupting the assistant with the key, the next answer could not be heard.
- 2026-12-23: the last round with a real local model showed that a model that is still being loaded from a slow disk
  never got the time for it: after two minutes the question was sent again, and the loading began anew. Models on a server
  of one's own now have as long as the whole answer may take (`ANSWER_TIMEOUT_SECONDS`).
- 2026-12-25: the first paid model, DeepSeek, through its Responses API. What came up, all fixed:
  - With a key for another service than OpenAI, `auto` would have sent that key and the recordings to OpenAI's speech service.
  - Every service other than OpenAI counted as free, so budgets had no effect.
  - An action prepared by one model could not be approved after changing to DeepSeek, which refuses calls without the
    thoughts behind them. The same error also turned the setting for thoroughness off, for everybody.
  - "Yes, please do that" did not count as a yes. The task was prepared again instead of being created. Only fixed
    sentences had counted; now it is a small grammar (`services/speech/text.py`), still without names, dates or a "but".
  - In a trial in the admin area, the model was told to pretend that an action had worked. It became suspicious, or
    thought aloud. Now it gets a result that looks like a real one.
  - Whisper listened to 30 seconds even when somebody had said one word. With 15, a sentence takes 1.0 instead of 2.7
    seconds on the Mac, with as few mistakes (56 recordings: normal, noisy, quiet, fast). With 10, it heard words in silence.
  - The log did not say why a service had refused a request.
  - Two tests depended on chance: on the time zone of the computer after midnight, and on which conversation was on top.
- 2026-12-25: the start page, in English, Russian and Uzbek. While taking its pictures, three more things came up, all fixed:
  - The README promised that answers from documents open them at the right passage. The model named the document every time,
    but linked it in only 25 of 48 answers. The instructions now ask for the link, and it was there in 24 of 24, each time to a
    passage that exists (8 questions in 3 languages, DeepSeek Flash). Spoken answers still contain no links.
  - On a phone, a long name of a task pushed the voice page over the edge.
  - The wave of a voice turned around for a moment when the voice stopped.
- 2026-12-25: what only the finished images showed, or only Linux, also fixed:
  - If the sound output of the computer stalls, the recording on the start page stood still for good, because the words follow
    the sound. Now they go on alone after three seconds.
  - An unknown address such as `/fr` was an error 500 instead of a 404 for people who are signed in.
  - In Linux, Safari's engine logs a harmless notice about a setting that it does not know. The browser tests count everything
    of that kind as an error, so all of them would have failed on GitHub.
- 2026-12-25: everything behind the sign-in in English, Russian and Uzbek: 964 texts of the pages and 444 of the server. Longer
  words and a reader in another language than the writer brought up a few older mistakes, all fixed:
  - On a phone, some buttons, menus and names were wider than their place: in the voice page, the list of clients, the
    permissions and the workflows. The browser tests had only looked at the page as a whole. Now they look at every part of it.
  - The question before an action was a heading of the third level right below one of the first.
  - Where only the browser listens and speaks, nothing said that it does so in English only.
  - If a setting was wrong, the message at the start contained it, and could contain the password of the database next to it.
    Now it only names the setting.
- 2026-12-25: questions to DeepSeek Flash in three languages, on screens in three languages. What came up, and is fixed:
  - **The language of the answer.** In 2 of 48 answers it was not the one of the question, and 15 of 48 contained codes, such
    as "статус in_progress". Better instructions alone were not enough: with the best of them, 5 of 336 answers were still in
    the wrong language, one of them in Russian for somebody who had everything in English. Now the server recognizes English,
    Russian and Uzbek itself where a few words make it plain, and tells the model in which one to answer and what a status is
    called there. After that, all of 560 were in the right language, and 2 contained codes. For other languages, and for a
    name or a number alone, the model still decides. None of the 4,346 texts of the application in these three languages is
    taken for one in another.
  - It wrote new tasks in English although somebody had asked in Russian, who then had to approve them.
  - 160 of 336 answers contained dates like 2026-12-25. One more line in the instructions, and it was 0 of 224.
  - Once, it took last January for the next one and said that an overdue task was not due yet: in 4 of 12 answers about a task
    that was due before it had been created, and in none of 12 about an ordinary one. Tools now give the distance as well,
    `2026-01-15 (344 days ago)`, and it was right in 48 of 48.
  - The tools gave it times in Greenwich. For somebody in Tashkent, what happened at two in the morning was yesterday.
- 2026-12-25: a line of an answer could end between a "(" and the link after it, or between the small picture of a link and its
  text. The first repair would have put empty lines into what people copy in Firefox. A test in all three engines looks at
  that now.
- 2026-12-25: in the last round of tests, one spoken sentence was stuck in the recognition for more than ten seconds. Whisper
  gets the names of clients and colleagues, so that it spells them right. That list was cut after 600 characters, in the
  middle of a name, and the tests had filled it with dozens of people called "Nilufar Karimova" and a number. So the model
  went on with the list instead of listening. Its library let it guess five more times, which took 34 s and ended in
  nonsense, and everybody else who spoke would have had to wait.
  - Now every word is in the list only once, and no name only in part. All 14 recordings are understood with the same names,
    in 1.1 s each. Ordinary names had done no harm, but the new list helps there, too: with 30 sentences in strong noise and 7
    sounds without speech, there were 34 wrong words instead of 58.
  - The service no longer guesses. If the result looks wrong, it listens once more without the names.
  - Names in Russian letters are left out for a model that only knows English. One of them had made it write "Камани Таскс"
    for "How many tasks".
- 2026-12-25: installed on the PC next to other projects, in a container of its own (LXD, with Docker inside). The limits, the
  tunnel and the script for the key come from that. The script had passed its first test and still did nothing in the real
  installation, without a word: a key from a file has no line break at its end, and the shell takes that for a failure.
- 2026-12-26: the installation on the PC got a public address. All browser tests ran against it from another computer, through
  the internet. They passed, and the logs showed two things that no test had asked for: whole addresses in the log of the
  tunnel, and a question in the last moment before a spoken conversation broke off. That one began another turn although
  nobody was there anymore, and the model would have been paid for it.

## Checked, and where

On 2026-12-23, unless it says otherwise. "PC": a Linux machine with two Xeon E5-2686 v4 (72 threads), Docker 29.10, the
production images behind HTTPS. "Mac": an M1 Pro.

| What | Where | Result |
|---|---|---|
| 819 backend tests, with a real PostgreSQL and Redis | Mac on 2026-12-26; the 635 of 2026-12-23 also on the PC | all pass; they reached 91 % of the lines on 2026-12-23 |
| 352 unit tests of the pages | Mac on 2026-12-25; the 286 from before the start page also on the PC | all pass |
| 273 browser tests: desktop, the layout for phones, the engines of Safari and Firefox, settings for the whole company, and people who speak | Mac and PC on 2026-12-25 | all pass, also with the limits of `docker-compose.shared.yml` |
| Every page in Russian and Uzbek, 95 screens as on a computer and 19 as on a phone: is anything still in English, or wider than its place? | Mac, 2026-12-25 | nothing is |
| The start page on a simulated phone: 1.6 Mbit/s, 150 ms, a processor four times slower | Mac, 2026-12-25 | the main content is there after 0.8 s, everything after 2.4 s; 390 KB, and 165 KB more of pictures further down |
| 12 conversations each with `deepseek-flash` and `deepseek-v4-pro`, `test_real_model.py`, twice | Mac, 2026-12-25 | all pass. Twelve at a time, in four groups, took 19 to 22 s with Flash and 29 to 35 s with Pro. For the second round and one spoken conversation, the account was charged 3 cents; the application had calculated 2.8 for the round alone |
| 18 conversations with `deepseek-flash`, `test_real_model.py`, the 12 from above and 6 in Russian and Uzbek, three times | Mac, 2026-12-25 | all pass, in about 27 s each time |
| DeepSeek Flash in the finished installation: look-ups, answers from documents, tasks with and without the OK, stopping an answer, going on with conversations of another model, speaking with an interruption and a spoken yes, trials in the admin area | Mac, 2026-12-25 | works; in the chat, the first word after 0.8 to 2.1 s and the whole answer after 2.1 to 3.0 s |
| 12 conversations with a real language model (`qwen3.5:35b-a3b` in Ollama, without a graphics card), `test_real_model.py` | PC | all pass |
| The same model behind the finished images: a question answered from an article, a task after the OK | PC | works; an answer takes one to three minutes on processors only, the first one five because the model has to be loaded |
| From an empty database to the first task through the assistant, only through the pages | PC | 9 seconds for a script, no dead end |
| 40 conversations at the same time with two backend processes and the scripted model | PC | no errors; first sign of an answer after 0.3 s (half of them) and 0.8 s (95 %), other requests 0.06 s and 0.2 s |
| Speech with the self-hosted service | Mac, 2026-12-25 | first sound after the last word: 1.7 s with the key and 2.2 s with an open microphone, 0.7 s of them the pause that ends a sentence; with DeepSeek Flash and an open microphone 2.5 to 4.4 s |
| The self-hosted speech service with four threads for each model, 12 sentences | PC, 2026-12-25 | first sound after 0.11 s, 2.6 times as fast as it is heard; a sentence is understood in 1.05 s |
| Next to other projects, while 5 browsers test it: how long does another website on the same computer take? | PC, 2026-12-25 | 11 ms, the slowest of 25 requests 17 ms |
| The same installation when nobody uses it | PC, 2026-12-25 | a sixth of one processor thread, 1.6 GB of memory |
| The 273 browser tests through the public address, from another computer over the internet | PC, 2026-12-26 | all pass; one sign-in was lost on the way and passed 12 times when repeated |
| The public address: `http://`, cookies, a forged sender, guessed passwords, other websites, documents in the storage of Cloudflare, TLS | PC, 2026-12-26 | leads to `https://`; only over HTTPS; the real address is recorded; over after 10 guesses for an account and 50 from an address, also with forged senders; cannot read anything; none are stored; 1.3 |
| DeepSeek Flash through the public address: a question in each language, an answer from a document, a task after the OK, four spoken questions | PC, 2026-12-26 | works; the first word after 2.2 to 3.8 s; the voice began 2.2 to 3.4 s after the question was on the screen, and once only after 12 s |
| Its container switched off without a warning | PC, 2026-12-25 and 2026-12-26 | everything is back by itself, nothing is lost; after 47 s, and with the public address after 98 s while other programs kept the disk busy |
| `infra/use-model.sh`: typed, from a file, stopped with Ctrl+C, without input; with an invalid key for DeepSeek | Mac and PC, 2026-12-25 | the key is neither on the screen nor in a log; the page says that the key has to be checked |
| Backend and worker killed in the middle of answers and workflows, twice on different versions | PC | nothing lost, nothing done twice |
| Certificate from a test copy of Let's Encrypt (Pebble), renewal, redirect, TLS versions | PC | works |
| Backup, a broken backup, restore | PC | a broken one changes nothing; a good one brings everything back |
| Whether a container talks to an address outside | PC | none does, with the scripted model and the self-hosted voice |

## Not tested

- **Claude and OpenAI themselves.** There was no key for this project. Their official libraries are tested against an imitation of
  the servers, which follows the documentation. DeepSeek uses the same library as OpenAI. After the first real conversations,
  *Administration → Overview* is worth a look: do the tokens and costs agree with the provider's own page?
- **DeepSeek during its busy hours**: the price for them comes from its price list. All tests were in the quiet hours.
- **Speech from OpenAI and ElevenLabs**: also only against an imitation.
- **The Russian and Uzbek texts**, of the start page and of the application, have not been read by anybody whose language it
  is.
- **Speaking another language than English** with speech from OpenAI or ElevenLabs. The README says what should work.
- **The recording on the start page** was only checked by a program that writes down what it hears, not by ear.
- **A real phone, a real Safari, a screen reader.** The browser tests use the engines of Playwright; names, roles, contrast and
  the keyboard are checked automatically.
- **Amazon S3 and Cloudflare R2**, only an imitation. **A managed PostgreSQL**, not at all.
- **The browser tests on GitHub.** The other checks run there with every push. The browser tests need more space than GitHub
  promises for a private repository, so there they only run by hand. Their steps ran on a clean copy of the project on the PC.
- **Let's Encrypt itself.** The installation on the internet uses a tunnel, and that brings its own certificate.

## Known, and left like this

- Cloudflare also accepts the outdated TLS 1.0 and 1.1. That is one setting for a whole domain (*Minimum TLS Version*), so it
  is up to whoever owns the domain. Browsers of today use 1.3.
- On Chinese holidays, DeepSeek costs half all day. The application does not know them and shows the price of a normal day.
- The activity entry of a document that belongs to no team is only visible to its author and to administrators.
- Whether "nothing fits" is right is a guess, see above. That is why the passages are always shown.
- A typed "yes" counts for the one action that is open in the conversation. Where live updates are blocked, a second window
  of the same person could still show an older one.
- For single fields of tasks and clients, the page tells somebody that a colleague has changed the same field meanwhile.
  It learns of that through live updates; the server does not refuse there. The activity log says who changed what.
- Pillow 13.0.0 has an open security report without a fixed version (GHSA-rr9w-vmjp-9cg9, moderate). It comes with
  fastembed, and the part in question is not used here: the application does not open pictures.

## Tried, and removed

Everything here was only needed for tests, on 2026-12-23 unless it says otherwise.

- **`qwen3.5:35b-a3b` in Ollama** (22 GB, on the PC). It passed all 12 conversations and is a good choice for a model of
  one's own, but without a graphics card it is too slow for daily work. `ollama pull qwen3.5:35b-a3b` brings it back.
- **The test installations on the PC**: images, databases, Playwright's Firefox, and Pebble, the test copy of Let's Encrypt.
  Firefox was also on the Mac for a day; `npx playwright install firefox` gets it back.
- **Five fonts for Russian letters** (2026-12-25): Commissioner, Geologica, Golos Text, Noto Sans and Wix Madefor Text. All are
  free to use, but in weight or height they fitted the Latin letters less well than Onest.
- **The speech service outside of Docker** on the Mac, with its own copy of the models (1.7 GB). The container has them too.
