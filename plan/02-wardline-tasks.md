# WardLine: task list

One task at a time, in this order. Each task ends with something that works and is tested. Tick its boxes (`- [ ]`) when it is finished.

**Goal:** Build WardLine, the live chat that opens inside an empty PACS, RIS or ERP screen and brings people's questions to the support agents.

**Architecture:** One Python app with one SQLite file. The chat is a page of its own, shown in a frame. A small engine saves each message, asks the agents in the background and tells the open pages what has changed. WardBook and the agents each sit behind one small module. The agents are a separate project: this one only provides the API to talk with them, the API check, and a practice program that answers until they exist.

**Tech Stack:** Python 3.14, FastAPI, Jinja2, SQLAlchemy with SQLite, the official `mcp` library, httpx2, argon2-cffi, uv, pytest, Playwright, ruff.

**Spec:** [02-wardline-design.md](02-wardline-design.md), approved on 25 December 2026, with the look and the About window from 26 December. Read it first. The pages look like [02-wardline-mockup.html](02-wardline-mockup.html). The API for the agents is in [02-wardline-api.md](02-wardline-api.md). What is defined in those three files isn't repeated here.

**Status:** ready to build. This file has no code: tests are described in words, with exact values.

## The nine tasks

| # | Task | When it is done, you can |
|---|---|---|
| 1 | Project and accounts | Save a person's account and check the password |
| 2 | Link to WardBook | Check a customer, branch and product in the real WardBook |
| 3 | **The API for the agents** | Read the API, try it by hand on its page, and check any agents against it |
| 4 | The chat itself, still without pages | Send, wait, fail and send again without losing anything |
| 5 | Sign-up, sign-in, product screens and About | Create an account in the browser and see your empty PACS |
| 6 | Chat page with live replies | Ask a question and watch the reply arrive |
| 7 | Screenshots, "Did this help?" and tickets | Report a problem and follow its ticket |
| 8 | Container and README | Start everything with one command |
| 9 | Images from the agents | See images from the manual in a reply |

The order is the one you chose for WardBook: devops, then database and backend, then frontend. In the design's build order, tasks 1 and 2 are step 1, tasks 3 and 4 are step 2, tasks 5 to 7 are step 3, and task 8 is step 4. Task 9 was added on 28 December 2026, after the first eight were finished.

## Global Constraints

- The agents aren't built here: no AI model, no manuals, and no ticket is opened in WardBook. If something seems to need that, it belongs in the agents' project.
- WardBook is finished, so task 1 can start.
- WardLine has its own folder and its own git repository. Whatever it takes over from WardBook's code is copied and adapted, so the finished app doesn't need WardBook's code.
- Only `uv`: `uv add` for packages, `uv run` for everything else.
- FastAPI 0.168, `mcp` 2.4, httpx2 2.18, SQLAlchemy 2.1, Jinja2 3.1, argon2-cffi 25.1, and the three small helpers from WardBook: uvicorn, python-multipart and itsdangerous.
- Only for tests: pytest, ruff, Playwright 1.66 with the Chrome that is already installed, and WardBook itself, taken from [its public repository](https://github.com/kyrillosbotros00/WardBook). The tests start the real WardBook on a free port with its demo customers, and change its data with its own functions. No test depends on how WardBook's pages look.
- Every text that a person sees is in the design, in the mockup, in the API file or in this file. Use it word for word.
- The pages need JavaScript, but they load nothing from the internet.
- The names, logos and pictures of real companies and products stay out of the project.
- Short files and functions with a one-line docstring. Catch an error only where a person needs a clear message.
- Times are saved in UTC and shown in the browser's own time zone.
- A task is finished when `uv run pytest` and `uv run ruff check` both pass.

## Files

| File | Job | Task |
|---|---|---|
| `src/wardline/models.py` | The tables, and opening the database file | 1, 4 |
| `src/wardline/access.py` | Accounts and passwords | 1 |
| `src/wardline/wardbook_link.py` | The four reads from WardBook | 2 |
| `src/wardline/agents_link.py` | The two calls to the agents | 3 |
| `src/wardline/practice.py` | The practice program | 3 |
| `docs/agents-api.md` | The API, for whoever builds the agents | 3 |
| `tests/test_agents_api.py` | The API check, for the practice program and later for the real agents | 3 |
| `src/wardline/main.py` | The `wardline` command and its settings | 3, 5 |
| `src/wardline/chat.py` | Sending, waiting, failing, and what has changed | 4 |
| `src/wardline/web.py`, `templates/`, `static/` | The pages, one style sheet and three short scripts | 5 to 7 |
| `tests/conftest.py` | Starts WardBook, the practice program, WardLine and Chrome for the tests | 1, 2, 3, 5 |
| `Dockerfile`, `compose.yaml`, `README.md` | Starting it anywhere | 8 |
| `src/wardline/practice-1.png`, `practice-2.png` | The practice program's images | 9 |

## Review Focus

Five things that will happen in real use and that the design doesn't mention. Each has a test in the task shown.

1. **Two tabs with the same chat, both sending at the same moment.** One message is sent. The other tab keeps its text and is told to wait (tasks 4, 6).
2. **A name written differently in the product than in WardBook:** other capitals, double spaces, "École St. John's", Arabic letters. It is found, and no name can break the query (task 2).
3. **WardBook and WardLine open in the same browser.** Signing in to one doesn't sign the person out of the other (task 5).
4. **A sign-in that ends while the chat is open.** The whole window goes to the sign-in page, not only the small frame (task 6).
5. **A pasted log** with 200 lines, blank lines, indentation and HTML. It shows as it was, and nothing in it runs (tasks 4, 6).

## Already proven

Throwaway tests on this computer, 25 December 2026:

- The sign-up list, the check, a ticket and its status work against WardBook's real MCP server code. Names with other capitals, accents, an apostrophe and Arabic letters were found. A name made to trick the query found nothing.
- WardBook installs as a test-only package, and Chrome starts, also inside a worker's limits.
- A small copy of the chat worked in Chrome. Replies arrived by themselves, two tabs stayed the same, a reload lost nothing, and a half-written message survived closing. A picture of 9.9 MB arrived, and one of 12 MB was refused.
- With the cookie name that WardBook uses, signing in to one app signed the person out of both. With its own name, both stayed signed in.
- From a container, WardBook answers to the name `wardbook` and refuses a plain IP address.
- On 26 December 2026, a small copy of the API passed the whole API check, and each of eight copies with one mistake was caught. On the program's page in Chrome, every field and a file chooser showed, and a picture without text could be sent by hand.

---

## Task 1: Project and accounts

**Files:** create the project, `models.py`, `access.py`, `.github/workflows/checks.yml`, `tests/conftest.py` and `tests/test_accounts.py`.

**Later tasks use:**

| Name | Takes | Gives back |
|---|---|---|
| `open_database` | The database file | A way to open database sessions. It creates missing tables |
| `Person` table | | `id`, `name`, `email`, `password_hash`, `account_id` (the `Id` of the WardBook profile), `customer`, `branch`, `product`, `version` |
| `add_person` | Session, and these fields with the password instead of its hash | The new person |
| `check_password` | Session, email, password | The person, or nothing |
| `FieldError` | | An error with `field` and `message` |

**Decisions**

- The GitHub check runs the tests and the style check on every pull request, as in WardBook. GitHub's computers already have Chrome.
- Names and emails have at most 80 characters, because WardBook refuses a ticket with longer ones.
- An email needs one "@" with text on both sides and no spaces. A hidden column holds it without capitals, and the database itself refuses a second row with the same value.
- The version comes from WardBook, which has already checked it. It can be empty.
- An unknown email costs one password check as well, so the time doesn't show whether an account exists.
- Only the user who runs the app can open the database folder and file, as in WardBook.

**Tests**

| Do | Expect |
|---|---|
| Add Mona Adel, `mona.adel@nilecrest.example`, password "practice", Nile Crest Hospital, Cairo, PACS 5.0.3.1123 | Saved. The word "practice" is nowhere in the database file |
| Check her password, with the email in capitals | Mona |
| Check a wrong password, then an unknown email | Nothing both times, after one password check each |
| Add her email again, in capitals | "This email already has an account." |
| Add one new email twice at the same moment | One is saved, the other gets that message |
| No name, then one with 81 characters | "Enter your full name, up to 80 characters." |
| Emails "mona", "mona@", "a b@c.example", and one with 81 characters | "Enter a work email, up to 80 characters." |
| A password with 7 characters | "Use at least 8 characters." |
| Add somebody without a version | Saved, with no version |
| The name "منى عادل" | Comes back unchanged |
| Look at the rights of the database folder and file | Only their owner can open them |

- [x] Create the project with `uv init --package` on Python 3.14, add the packages and the GitHub check
- [x] Write the tests and see them fail
- [x] Build the table, `open_database` and the accounts
- [x] See the tests pass, then commit "feat: project and accounts"

## Task 2: Link to WardBook

**Files:** create `wardbook_link.py` and `tests/test_wardbook_link.py`, extend `tests/conftest.py`.

**Later tasks use:**

| Name | Takes | Gives back |
|---|---|---|
| `WardBook` | WardBook's address, a token, a time limit (5 seconds) | The link, with the four functions below |
| `places` | | Every customer with its branches and their products |
| `confirm` | Customer, branch, product | The check: the profile's `Id`, and the names and version as WardBook has them. Nothing if there is no such product |
| `current` | A profile's `Id` and a product | The customer name, branch name and version today. Nothing if the profile doesn't have this product any more |
| `ticket_status` | A ticket number | "Open", "In progress" or "Closed". Nothing if there is no such ticket |
| `WardBookDown` | | The error when WardBook can't be reached, is too slow or refuses the token |

**Decisions**

- WardBook's MCP address is its web address followed by `/platform/mcp/v1/platform/sobject-mutations`.
- `places`, `confirm` and `current` ask for `Asset`, which can also show `Account.Name` and `Account.Site`. One query each is enough. WardBook sends at most 2,000 records for one query, which is plenty for a demo.
- An error reply from WardBook also becomes `WardBookDown`.
- Spaces around a name are removed and double spaces become one, because WardBook saves names this way. Then the characters `\` and `'` are escaped.
- An `Id` has 18 letters and digits, a ticket number has 8 digits. Anything else isn't sent to WardBook.
- Every call opens its own connection, and nothing is kept in memory between calls.
- The library hides the reason for a failure inside a group of errors. The log gets only the kind of error.

**Tests**, with the real WardBook and its demo customers

| Do | Expect |
|---|---|
| `places` | Six customers. Nile Crest Hospital has Cairo and Dubai. Cairo has PACS and RIS, Main of Cedarfall General has all three |
| `confirm` Nile Crest Hospital, Cairo, PACS | The profile's `Id` and 5.0.3.1123 |
| The same as " nile  crest HOSPITAL" and "CAIRO" | The same `Id`, with the names as WardBook writes them |
| `confirm` Harborlight Clinic, Beirut, PACS | The profile's `Id`, and no version |
| `confirm` ERP in Cairo, then the customer "Nowhere" | Nothing |
| Save "École St. John's" and "مستشفى الأرز" in WardBook, then `confirm` "ÉCOLE ST. JOHN'S" and the Arabic name | Both are found |
| `confirm` the customer `x' OR Name != '` | Nothing, and no error |
| Rename Cairo to "New Cairo" in WardBook and set its PACS to 5.1.0.2, then `current` | "New Cairo" and 5.1.0.2 |
| Remove PACS from that profile in WardBook, then `current` | Nothing |
| `ticket_status` of 00001001, 00001002, 00001003 | "Open", "In progress", "Closed" |
| `ticket_status` of 00009999, then of "abc" | Nothing. WardBook is never asked about "abc" |
| A wrong token, a stopped WardBook, and a server that never replies, with a limit of 1 second | `WardBookDown` each time. The log has no token and no name |

- [x] Write the tests and see them fail
- [x] Build the link
- [x] See the tests pass, then commit "feat: link to WardBook"

## Task 3: The API for the agents

**Files:** create `docs/agents-api.md`, `agents_link.py`, `practice.py`, `main.py`, `tests/test_agents_api.py` and `tests/test_agents_link.py`, extend `tests/conftest.py`.

This task gives you everything that another project needs to talk with the live chat:

| Part | What it is for |
|---|---|
| `docs/agents-api.md` | The two calls, `POST /messages` and `POST /ratings`, with every field, reply and rule. It is a copy of [02-wardline-api.md](02-wardline-api.md) without its status line |
| `practice.py` | A program that answers both calls with fixed replies, and a page to try them by hand |
| `tests/test_agents_api.py` | The API check. It runs against the practice program, and later against your agents |
| `agents_link.py` | WardLine's own side: it sends the two calls |

**Later tasks use:**

| Name | Takes | Gives back |
|---|---|---|
| `Agents` | Address, secret, a time limit (120 seconds) | The link, with the two functions below |
| `ask` | Person, chat id, message id, text, screenshot | A `Reply` with `kind`, `text`, `sources` and `ticket` |
| `rate` | Person, chat id, message id, helped, ticket | A `Reply` if a ticket was asked for, otherwise nothing |
| `NotSent` | | An error with `reason` ("limit", "busy" or "unreachable") and `seconds` |
| `practice.create_app` | The secret, the seconds to wait before a reply | The practice program |

**Decisions on WardLine's side**

- 429 becomes "limit" and 503 becomes "busy". Everything else that isn't a complete and correct reply in time becomes "unreachable".
- An empty `text` and an empty `version` are sent as empty fields. The screenshot is left out if there is none.
- The screenshot is always sent as `screenshot.png` or `screenshot.jpg`. Its original name is dropped at once, because it can contain a patient's name.

**Decisions on the practice program**

- `wardline practice` starts it on port 8003. Its only setting is `AGENTS_TOKEN`, the shared secret. It listens on 127.0.0.1, so only this computer reaches it. The option `--host` changes that for the container in task 8.
- It doesn't know WardBook. A ticket always has the number 00001001, the open ticket in WardBook's demo data.
- It waits 1 second before each reply, so that "Support is typing" can be seen.
- The first word from the table in section 8 of the design that is in the message decides, from top to bottom and in any capitals.
- "limit" and "busy" refuse a message id only once, with 60 and 5 seconds. After that the message gets an answer.
- It keeps to rules 1, 2, 4 and 7 of the API. It remembers replies by message id, also while one is still being worked on, and which chats have a ticket. All of this only in memory. The other rules are the real agents' work, so it ignores the version and the picture.
- FastAPI makes the page `/docs` by itself. Give each field and each reply there a short description, taken from the API file. The page is open, and the two calls need the secret. The page's button "Authorize" asks for it, so the secret from the settings never shows.

| Reply | Its text |
|---|---|
| Answer | Three lines: "Practice reply. The real agents will answer from your manual.", "1. First step.", "2. Second step." |
| Answer in Arabic | The same three lines: "رد تجريبي. سيجيب المساعد الحقيقي من دليل الاستخدام.", "1. الخطوة الأولى.", "2. الخطوة الثانية." |
| Question | "Practice reply. What exactly do you want to do?" |
| Refusal | "Practice reply. I can only help with your PACS, RIS and ERP products." |
| Ticket | "Practice reply. This needs an engineer. I've opened a ticket for the PACS team. They'll write to mona.adel@nilecrest.example.", with the person's own product and email |

An answer has two sources: "PACS manual", "4.2 Practice section", page 31, and "PACS manual", "4.3 Practice section", page 34, with the person's own product.

**Decisions on the API check**

- It has one test for each row in section 7 of the API file. It sends plain HTTP and uses nothing from `agents_link.py`, so a mistake there can't hide one in the agents.
- It writes as Mona Adel from Nile Crest Hospital, Cairo, with PACS. The profile's `Id` comes from `confirm`, and `ticket_status` shows whether WardBook knows a ticket number.
- By itself it starts the practice program and WardBook. If `AGENTS_URL` is set, it uses that address with `AGENTS_TOKEN`, and the WardBook in `WARDBOOK_URL` with `WARDBOOK_TOKEN`.

**Tests for WardLine's side**, with the practice program, and with a small fake server that records what arrives and sends bad replies

| Do | Expect |
|---|---|
| Ask "How do I send a study?" as Mona, PACS 5.0.3.1123 | An answer with the text above and two sources from the "PACS manual" |
| Look at what arrived | The secret, and all fields of the API with her values |
| Send a PNG of 9 MB named "Ahmed Ali.png", without text, as somebody without a version | `text` and `version` arrive empty. The file is called `screenshot.png`, and every byte arrived |
| Ask again with the same message id | The same reply |
| Ask in Arabic | The Arabic answer |
| "It is UNCLEAR to me", then "How is the weather?" | A question, then a refusal |
| "We have a problem" | A ticket with the number 00001001 |
| "What is the limit?", twice with the same id | `NotSent` "limit" with 60 seconds, then an answer |
| "Is the archive busy?", twice with the same id | `NotSent` "busy" with 5 seconds, then an answer |
| Rate an answer "yes", another one "no", then the second one "no" with a ticket | Nothing, nothing, then the ticket |
| A wrong secret, a stopped server, no reply within 1 second, the kind "joke", a ticket without a number, 429 without seconds | `NotSent` "unreachable" each time |

- [x] Write the API check and the tests, and see them fail
- [x] Build WardLine's side, the practice program and `wardline practice`
- [x] See everything pass
- [x] Break one rule of the API at a time in the practice program, see the right test of the API check fail, and undo it
- [x] Open `http://localhost:8003/docs` in a browser and send one message and one rating by hand
- [x] Copy the API file to `docs/agents-api.md`, then commit "feat: API for the agents, API check and practice program"

## Task 4: The chat itself, still without pages

**Files:** extend `models.py`, create `chat.py` and `tests/test_chat.py`.

**The tables**

| Table | Fields |
|---|---|
| `Chat` | `id`, `person_id`, `started`, `ticket` |
| `Message` | `id`, `chat_id`, `number`, `kind`, `text`, `sources`, `screenshot`, `about`, `state`, `seconds`, `rating`, `created`, `change` |

- `number` is the order in which messages were written. `change` rises with every change in the whole database, so a page can ask what is new.
- `kind` is "message" or "request" for the person, and the reply's kind for support. A "request" is the button "Open ticket". Its text is "Open a ticket for an engineer."
- `about` is the person's message that a reply or a request belongs to.
- `state` is only for the person's messages: "waiting", "answered", "limit", "busy" or "unreachable".
- `rating` is only for answers: empty, "yes", "no", "declined" (No, thanks) or "ticket" (Open ticket). It becomes "ticket" as soon as the request is saved, and stays so if the request fails. The request has its own `state`, and "Send again" belongs to it.
- `screenshot` only says whether there was one.

**Later tasks use** `Chats`, made from the database and the `Agents` link. It starts and stops with the app and has these functions, each for one signed-in person:

| Name | Takes | Does |
|---|---|---|
| `latest` | | Gives the chat the person left, or a new one |
| `new` | | Gives an empty chat. If the latest one is still empty, that one |
| `read` | Chat id | Gives the chat, its messages in order and the highest change number |
| `send` | Chat id, message id, text, screenshot | Saves the message as waiting and asks the agents |
| `send_again` | Message id, screenshot | Asks the agents again with the same id |
| `rate` | The answer's id, "yes", "no" or "declined" | Tells the agents, then saves it |
| `request_ticket` | The answer's id, a new message id | Saves the request as waiting, under the new id, and asks the agents for a ticket. That call carries the id of the message which was answered, as the API says |
| `changes` | Chat id, a change number | Waits until something is newer than this number, then gives all of it |

The errors are `Refused`, with a `message` for the person, and `NotFound`.

**Decisions**

- `send` is done as soon as the message is saved. The call to the agents goes on in the background, so a closed page loses nothing. No database session stays open during the call.
- The database itself refuses a second waiting message in the same chat.
- Every save takes SQLite's write lock before it reads the highest change number. Without that, 26 of 320 saves in a test failed with "database is locked".
- `changes` gives every message that has changed, once and as it is now, in the order they were written. What it was in between is gone. A broken connection can then repeat a message, but never skip one.
- When WardLine starts, messages that were still waiting become "unreachable".
- A screenshot stays in memory only until the call ends. Its first bytes decide whether it is a PNG or a JPEG, not its name. 10 MB are 10,485,760 bytes.
- Browsers send each line end as two characters. It is saved as one, and the text is counted after that. Empty lines and spaces before and after the text are removed, those inside stay.
- Once a chat has a ticket, `send`, `send_again`, `rate` and `request_ticket` are refused in it.
- An answer is rated once. Only a "no" can still become "declined" or "ticket". Ratings are handled one after the other, so if two tabs choose differently at the same moment, the first one counts and the agents hear only that one.
- Chat ids and message ids have the form that the API asks for, and are made from random bytes. A message id in another form, and a chat or message of somebody else, are answered like one that doesn't exist.

| When | `Refused` says |
|---|---|
| No text and no screenshot | "Write a message or add a screenshot." |
| More than 10,000 characters | "Write at most 10,000 characters." |
| Not a PNG or JPEG | "Add a PNG or JPEG image." |
| More than 10 MB | "The screenshot is larger than 10 MB." |
| Another message in the chat is waiting | "Wait for the reply first." |
| The chat has a ticket | "This chat has a ticket. Start a new chat." |
| "Send again" for a message that had a screenshot, without one | "Add the screenshot again, then press Send again." |
| The agents can't take a rating | "Not saved. Try again in a moment." |

**Tests**, with the real database and a small fake whose replies the test decides

| Do | Expect |
|---|---|
| Open the chat twice | The same empty chat |
| Send "Hello" | It waits at once. After the reply it is answered, and the reply follows it |
| "New chat" twice | One new empty chat. The first chat keeps its messages |
| Send the same message id twice at the same moment | One message, and the agents are asked once |
| Send two messages at the same moment in one chat | One is saved, the other gets "Wait for the reply first." |
| Twenty people send at the same moment | Twenty replies, each in its own chat, and no change number twice |
| The agents answer "limit" with 60 seconds, "busy" with 5, or can't be reached | State and seconds are saved, and the text stays |
| Send each of them again | The agents get the same id, and the reply arrives |
| Stop WardLine while a message waits, then start it | It stops within 2 seconds. The message is "unreachable" and can be sent again |
| Use somebody else's chat id or message id in every function | `NotFound` each time |
| Send with the message id "abc" | `NotFound`, and nothing is saved |
| Send 10,000 characters, 10,001, and only spaces | Saved, refused, refused |
| Send a log with blank lines, indented lines, `<b>` and Arabic, with two-character line ends | The same text with simple line ends |
| Send a PNG without text | The agents get the same bytes. The data folder doesn't contain them |
| Send a GIF named `shot.png`, then a PNG that is one byte too large | Refused, each with its text |
| Send a failed screenshot message again without the picture | "Add the screenshot again, then press Send again." |
| Rate one answer "yes". Rate another "no", then "declined" | The agents get "yes" and "no" without a ticket. "declined" is only saved |
| Rate the first answer again, with "no" | "yes" stays |
| Rate one answer "yes" and "no" at the same moment | One of the two is saved, and the agents got only that one |
| Request a ticket for an answer that was rated "yes" | `NotFound`, and the agents aren't asked |
| Rate while the agents can't be reached | "Not saved. Try again in a moment.", and the answer can still be rated |
| Rate "no", then request a ticket | The request waits like a message. Then the chat has the number, and refuses the next message, rating and request |
| Let a request fail, then send it again | The agents are asked for the ticket again, for the same message id |
| Miss the changes of three messages, then ask for `changes` | The three messages at once, as they are now, in the order they were written |

- [x] Write the tests and see them fail
- [x] Build the two tables and `Chats`
- [x] See the tests pass, then commit "feat: chat engine"

## Task 5: Sign-up, sign-in, product screens and About

**Files:** create `web.py`, the templates, `static/style.css`, `static/signup.js` and `tests/test_account_pages.py`. Extend `main.py` and `tests/conftest.py`.

**Addresses:** `/sign-up`, `/sign-in`, `/sign-out`, and `/` for the product screen.

**Settings**

| Setting | What it is | If it is missing |
|---|---|---|
| `WARDLINE_DATA` | The folder for the database | `data` |
| `WARDBOOK_URL` | WardBook's address | `http://localhost:8001` |
| `WARDBOOK_TOKEN` | WardBook's token for `live-chat` | WardLine doesn't start and names the setting |
| `AGENTS_URL` | The address of the agents, or of the practice program | `http://localhost:8003` |
| `AGENTS_TOKEN` | The secret that WardLine and the agents share | WardLine doesn't start and names the setting |

**Later tasks use:** `create_app`, which takes the data folder, the two links and how long a sign-in lasts (12 hours), and gives back the whole app. Every page can read the signed-in person.

**Decisions**

- `wardline serve` starts WardLine on port 8002, as one process, with a stop limit of 1 second. Like the practice program, it listens on 127.0.0.1 unless `--host` says something else. If a chat is open when it stops, the log shows one line about a cancelled task. That is expected.
- These parts come from WardBook's finished code: sessions kept on the server, the check that a form comes from our own page, two password checks at a time, a limit of 64 KiB for forms, the browser rules, no caching, and a log without personal data. Every new address needs a signed-in person, except `/sign-up`, `/sign-in` and the static files.
- The cookie is called `wardline_session`. WardBook's is called `session`, and a browser shares cookies between two ports of one computer.
- FastAPI's own page `/docs` is switched off in WardLine, as in WardBook. Only the practice program has it.
- The mockup is the model for colours, sizes and words. Its dashed strip at the bottom isn't part of the product.
- The style sheet has the two looks from the design: dark for signing up, signing in and PACS, light for RIS and ERP. Each look is one list of colours and a font at the top of the file. The product only decides which look a page gets.
- The series, tools, menu entries and search fields are drawings. The keyboard can't reach them, and screen readers skip them.
- WardBook's lists are in the page as data, and `signup.js` fills the fields from them.
- The version shows only in the About window. It is part of the product screen, closes with "Close" and with Escape, and then the focus is back on the menu.
- Signing up and signing in bring the names and the version up to date from WardBook. If `current` gives nothing, the profile no longer has this product, and the person isn't signed in. If WardBook is down, the stored copy counts.
- A refused form shows its message at the field and keeps everything that was typed or chosen, except the password. If WardBook's lists can't be read at that moment, each list holds only the entry that was chosen.
- On a narrow screen the top bar leaves out the customer and the branch, as in the mockup. They are under About.
- Signing up also signs in. A signed-in person who opens `/sign-up` or `/sign-in` goes to `/`.

| When | The page says |
|---|---|
| WardBook can't be reached | "Signing up isn't possible right now. Try again later." |
| WardBook has no customer with a product | "WardBook has no customer with a product yet. Add one there first." |
| The check finds nothing | "WardBook doesn't have this product for this branch. Choose again." |
| Wrong email or password | "The email or password is wrong." |
| The right ones, but the profile no longer has this product | "WardBook no longer has this product for your branch." |

**Tests**, with the real WardBook, and in Chrome where the script matters

| Do | Expect |
|---|---|
| Open `/` without signing in | Sent to `/sign-in` |
| Choose Nile Crest Hospital, then Dubai, then RIS | The branches are Cairo and Dubai, the products PACS and RIS, never ERP. The page shows no version |
| Create Mona's account for Cairo and PACS | "PACS", "Nile Crest Hospital, Cairo" and "Mona Adel" on the PACS screen at 1280 pixels, and no version |
| Choose "About" | "About PACS", "Picture archiving and communication system", 5.0.3.1123, Nile Crest Hospital and Cairo |
| Create one for Harborlight Clinic and choose "About" | "Not known" as the version |
| Create one for Old Quay Radiology, whose contract has expired | It works |
| Choose Cedarfall General and RIS, type a password with 7 characters, and send | The password's message. All choices are still there, and the password is empty |
| Send the form by hand with ERP for Cairo | The check's message, and no account |
| Stop WardBook, open `/sign-up`, then sign in as Mona | The message, then her PACS screen as before |
| Stop WardBook between opening the form and sending it | The message, with the typed values still there |
| Sign in with a wrong password, then with an unknown email | The same message both times |
| Rename Cairo to "New Cairo" in WardBook and set its PACS to 5.1.0.2, then sign in again | "Nile Crest Hospital, New Cairo" in the top bar, and 5.1.0.2 under About |
| Remove PACS from Cairo in WardBook, then sign in as Mona | The message, and she isn't signed in |
| Sign in as a RIS person, then as an ERP person | The worklist, then the invoice list, both with the orange bar and the grey menu |
| Go through the PACS screen and the RIS screen with the Tab key | Only the menu under the name can be reached |
| Sign in to WardBook and WardLine in one browser, then reload both | Both are still signed in |
| Sign out, then reload another tab | Sent to `/sign-in` |
| Send a form from a page at another address | Refused, and nothing is saved |
| Add the customer `</script><b>École` in WardBook, then open `/sign-up` | The name is listed as text |
| Start WardLine without `AGENTS_TOKEN` | It stops with a message that names the setting |
| Read the log after all of this | No name, email, password or token |

- [x] Write the tests and see them fail
- [x] Build the app, the three pages, the style sheet, the script and `wardline serve`
- [x] See the tests pass
- [x] Compare each page with the mockup in a browser, at 390 and 1280 pixels, and fix what looks wrong
- [x] Commit "feat: sign-up, sign-in, product screens and about"

## Task 6: Chat page with live replies

**Files:** extend `web.py`, the templates and `static/style.css`. Create `static/screen.js`, `static/chat.js` and `tests/test_chat_page.py`.

| Address | What it does |
|---|---|
| `GET /chat` | The page in the frame, with the chat the person left |
| `POST /chat/new` | Starts a new chat, then shows `/chat` |
| `POST /chat/messages` | Sends `chat_id`, `message_id`, `text` and `screenshot` |
| `POST /chat/messages/` + message id + `/again` | Sends it again |
| `GET /chat/events` | The live connection for one chat, from one change number on |

**Decisions**

- The chat has the look of the person's product.
- The server draws every message with one template, for the page and for the live connection. `chat.js` only puts the finished piece in place: it replaces the message with the same id, or adds it at the end.
- One live event carries everything that was missed, and its id is the highest change number. After a break the browser reports this number by itself.
- "Live chat" loads the frame the first time it is chosen, because a browser allows only six live connections to one address. Closing only hides the frame, so a half-written message stays.
- After a reload, the product screen comes back without the chat. "Live chat" opens it again, with everything in it.
- When the chat is shown again, `screen.js` tells the chat page. The page puts the cursor into the box, and it loads itself again if the chat has a ticket, so that the status is current.
- The page makes the message id from random bytes with `crypto.getRandomValues`. The shorter `crypto.randomUUID` is missing on pages without HTTPS.
- The box is emptied only after the server has accepted the message. If the server refuses it, the reason stands under the box. "New chat" empties the box as well, both text and picture.
- While a reply is on its way, "Send" is off and Enter does nothing. Typing still works.
- The server ends the live connection when the person signs out or the sign-in runs out. The browser then connects again, gets 401 like at every address under `/chat/`, and the script sends the whole window to `/sign-in`. The script knows this case because the connection's `readyState` is then `CLOSED`. After a short break it is `CONNECTING`, and the browser tries again by itself. Every connection begins with a `retry` of 1000, so this takes one second.
- Check the sign-in before the live connection starts, in a dependency. In a test, a 401 from inside the connection never reached the browser, which then tried again without end.
- If the frame is opened without a sign-in, it shows "You have been signed out." and a "Sign in" link that opens in the whole window.
- Only WardLine's own pages can show `/chat` in a frame. Nothing can show the other pages in one.
- `/chat/messages` and `/again` accept 11 MB, every other address 64 KiB. Read what was sent before answering, also where it isn't needed. In a test, an address that didn't read it answered 500 instead of 413.
- "Did this help?", "Send again" and the ticket come in task 7.

**Tests**, in Chrome, with the real WardBook and the practice program

| Do | Expect |
|---|---|
| Choose "Live chat" at 1280 pixels, then at 390 | Beside the image area, then over the whole width. The first line says that an AI assistant answers |
| Open the chat as a PACS person, then as a RIS person | Dark with orange, then light with blue |
| Ask "How do I send a study?" | "Support is typing", then the answer with its two sources |
| Ask in Arabic | The Arabic answer, right to left |
| Write "This is unclear", then ask about the weather | A question and a refusal, both without sources |
| Reload while waiting, then open the chat again | The reply appears once |
| Write while waiting and press Enter | Nothing is sent. The text stays and can be sent after the reply |
| Send from two tabs at the same moment | One is sent. The other tab shows "Wait for the reply first." and keeps its text. Then both tabs show the same messages |
| Paste 200 lines with blank lines, indentation, a script tag and Arabic | They show as they were, and nothing runs |
| Press Shift and Enter | A new line, and nothing is sent |
| Write half a message, close the chat and open it | The text is still there |
| Write half a message, then choose "New chat" | An empty chat and an empty box |
| Open the live connection with somebody else's chat id | Not found |
| Sign out in another tab. In a second run, let the sign-in end after 2 seconds | The whole window shows the sign-in page within 5 seconds, both times |
| Open the chat's frame after the sign-in has ended | "You have been signed out." The link opens the sign-in page in the whole window |
| Show `/chat` in a page at another address | The browser refuses |
| Stop the server with a chat open and a message waiting, start it, sign in | It stops within 2 seconds, and the message is there |
| Send 65 KiB to `/chat/new`, then 12 MB to `/chat/messages` | 413 both times |

- [x] Write the tests and see them fail
- [x] Build the page, the live connection and the two scripts
- [x] See the tests pass
- [x] Compare the chat with the mockup in a browser, in PACS and RIS, at 390 and 1280 pixels
- [x] Commit "feat: chat page with live replies"

## Task 7: Screenshots, "Did this help?" and tickets

**Files:** extend `web.py`, the templates, `static/style.css` and `static/chat.js`. Create `tests/test_chat_tickets.py`.

| Address | What it does |
|---|---|
| `POST /chat/messages/` + answer id + `/rating` | Saves "yes", "no" or "declined" |
| `POST /chat/messages/` + answer id + `/ticket` | Saves the request "Open a ticket for an engineer." under a new id and asks for the ticket |

**Decisions**

- A screenshot can be pasted, dropped or chosen. It shows as a small picture with "Remove" until it is sent, and a second one takes its place. The page checks kind and size before sending, and the server checks again.
- Under a sent message with a picture stands "Screenshot sent, not saved". Without text, the message reads "Screenshot".
- "Send again" shows under a message that didn't get through, so its state is "limit", "busy" or "unreachable". Each has the design's text. A reply of the kind "refusal" is a normal reply. The seconds in it are the ones that the agents sent, and the button works at once. The tab keeps the picture in memory for it. After a reload, "Send again" takes the picture from the box.
- After "Yes", "No, thanks" and "Open ticket", the answer shows "Thanks. That's noted."
- "Open ticket" and "Send again" are off while another message is waiting.
- A ticket shows as the numbered stub from the mockup, with "Start a new chat" below it. The box goes away, and so do all buttons under older messages. "Did this help?" goes with them. A message that didn't get through keeps its text.
- A new ticket starts at "Open". When the page is loaded, WardBook gives the status. If WardBook is down, only the number shows.

**Tests**, in Chrome, with the real WardBook and the practice program

| Do | Expect |
|---|---|
| Paste a PNG, then drop one, then choose one | The small picture each time. "Remove" takes it away |
| Send a picture with text, then one without | Both get a reply. The data folder doesn't contain the picture |
| Choose a GIF, then a PNG of 12 MB | The text for each. Nothing is sent, and the written text stays |
| "What is the limit?", then "Send again" | "Not sent. Your hospital has sent many messages. Try again in 60 seconds.", then the answer |
| "Is the archive busy?", then "Send again" | "Not sent. Support is busy. Try again in 5 seconds.", then the answer |
| Stop the practice program and ask. Start it, then "Send again" | "No reply. Support can't be reached right now.", then the answer |
| Let a message with a picture fail and reload. "Send again", add the picture, "Send again" | First the request to add it, then the reply |
| Choose "Yes" and reload, with a second tab open | "Thanks. That's noted." in both tabs |
| Choose "No", then "No, thanks" | The same text, and no stub |
| Choose "No", then "Open ticket" | The stub with the number 00001001, at "Open" |
| Ask something, then write "We have a problem" | The same stub, no box, and no "Did this help?" under the first answer |
| Set the ticket to In progress in WardBook, close the chat and open it | "In progress" |
| Stop WardBook, close the chat and open it | The number without a status |
| "Start a new chat", then "We have a problem" | An empty chat, then the stub again |
| Do all of this with the keyboard only. Choosing the picture takes the place of dropping it | Every button can be reached, and the focus can be seen |
| Measure the contrast of every text, in both looks and in every state above | At least 4.5, except on buttons that are off |
| Look for a version in every chat of this test | None |
| Read the log after all of this | No name, email, message text or token |

- [x] Write the tests and see them fail
- [x] Build the screenshot, the rating, "Send again" and the stub
- [x] See the tests pass
- [x] Compare every state with the mockup in a browser, in PACS and RIS, at 390 and 1280 pixels
- [x] Commit "feat: screenshots, ratings and tickets"

## Task 8: Container and README

**Files:** create `Dockerfile`, `compose.yaml`, `.dockerignore` and `.env.example`. Write `README.md`.

**Decisions**

- The image is built like WardBook's: the official uv image for Python 3.14, the exact locked versions, no test packages, and a normal user instead of root.
- Two services come from this one image: `wardline` on port 8002, open only to this computer as in WardBook's `compose.yaml`, and `practice`, the practice program, which can be reached only from inside. Both start with `--host 0.0.0.0`, because a container is always called from outside. Neither is called `agents`. That name stays free for the real agents, which will join the same network.
- WardLine joins `wardbook_default`, the Docker network that WardBook's own `compose.yaml` creates. There WardBook has the name `wardbook`, the only one it answers to in a container, so its address is `http://wardbook:8001`. The setting `WARDBOOK_NETWORK` can name another network.
- The settings come from a file named `.env`, which is never committed: `WARDBOOK_TOKEN`, `AGENTS_TOKEN`, `AGENTS_URL` and `WARDBOOK_NETWORK`. Without the last two, WardLine asks the practice program and joins `wardbook_default`. `.env.example` lists them without values.
- The database sits on a named volume.
- The README fits on one page: what WardLine is, how to start it next to WardBook, the token to make there, the shared secret, the words the practice program knows, how to run the tests, and that real use needs HTTPS. A short part, "Connect your agents", has three steps: read `docs/agents-api.md`, run the API check, set `AGENTS_URL` and `AGENTS_TOKEN`.

**Checks.** Workers can't use Docker, so the supervisor runs these. They change tickets, so they need a WardBook of their own that holds only the demo. It runs as the Compose project `wardbook-test` on port 18001, and WardLine as `wardline-test` with `WARDBOOK_NETWORK` set to `wardbook-test_default`. The user's own WardBook stays as it is.

| Do | Expect |
|---|---|
| Start the test WardBook with its demo customers, then `docker compose up --build` | The sign-up page opens on port 8002 and lists the six customers |
| Create Mona's account, report a problem, set ticket 00001001 to In progress in WardBook | The chat shows each step |
| Start a second practice program as a container named `agents` in WardBook's network, with another secret. Set `AGENTS_URL` and `AGENTS_TOKEN`, start WardLine again and ask | The reply comes from `agents`, and `practice` gets no call |
| Stop WardLine with a chat open, then start it | It stops within 10 seconds. Account and messages are still there |
| Open port 8003 from the computer | Closed |
| Look into the image | No test packages, no WardBook code, no token, and the user isn't root |
| Copy the project to an empty folder and follow the README, with `WARDBOOK_NETWORK` set as above | It works without any other extra step |

- [x] Write the files
- [x] Run every check in the table
- [x] Commit "feat: container and README"

## Task 9: Images from the agents

Added on 28 December 2026. Until now a reply is only text, and a reply with images is refused as a whole.

**Goal:** the agents can send one or more images with a reply, and the person sees them in the chat, also after a reload.

**Approach:** the images travel inside the reply as Base64. The other way, a link that WardLine fetches, was dropped: it is one more call that can fail, and the agents would have to host the images.

**Files:** extend `models.py`, `agents_link.py`, `practice.py`, `chat.py`, `web.py`, `templates/messages.html`, `static/style.css`, `static/chat.js`, `tests/test_agents_api.py`, `.dockerignore` and `README.md`. Bring `docs/agents-api.md` up to date with `plan/02-wardline-api.md`. Create `src/wardline/practice-1.png`, `src/wardline/practice-2.png` and `tests/test_chat_images.py`.

| Address | What it does |
|---|---|
| `GET /chat/messages/` + message id + `/images/` + number | One image of this reply, counted from 1, for the person who owns the chat. For every other signed-in person, and for a number that doesn't exist, 404 |

**Decisions**

- `Reply` gets the optional part `images`. It is an empty list when it is missing, so agents that don't know it keep working unchanged. At most 10 images. The limit of 10 MB counts one image itself, not its Base64 text. Kind and size are checked as for a screenshot: by the first bytes, not by a name. One wrong image makes the whole reply invalid, so nobody reads half of an explanation.
- The images have a table of their own with the message's id, the number and the bytes. WardLine creates missing tables when it starts, so a database from before this task keeps its people and chats. The reply and its images are saved in one transaction. The bytes aren't read when only messages are listed.
- Images can also come with the ticket that "Open ticket" brings.
- The page gets each image from its address, never inside the live update. `img-src` in the page's rules also allows WardLine itself, and nothing else.
- The images stand one below the other in the agents' order, under the text and above the sources. Each is at most as wide as the message and 20rem high, in its own proportions, and is a link that opens the full size in a new tab. Its description is "Image 1 of 2 from support, opens in a new tab", with its own numbers.
- The chat stays at its newest message when an image finishes loading. If the person has scrolled up meanwhile, it doesn't move.
- `practice-1.png` and `practice-2.png` are two small invented screens, about 800 by 500 pixels, with the words "Practice image 1" and "Practice image 2". They name no real product. `.dockerignore` lets them into the container's image.
- The practice program sends both with its usual answer when the message contains "picture". The other words come first, in the order of the design's table.
- The README names the word "picture" next to the others.

**Tests.** The pages in Chrome, with the real WardBook and the practice program. Replies that the practice program never sends come from a small test server

| Do | Expect |
|---|---|
| Ask "Show me a picture" | The practice text, image 1, image 2, then the sources and "Did this help?" |
| Reload, then close the chat and open it, then restart WardLine | Both images each time, in the same order |
| Have a second tab open while the reply arrives | Both images in both tabs |
| Click the second image | A new tab with that image in full size. The chat stays open |
| Send replies of the kinds question, refusal and ticket with images, and "Open ticket" with an image | The images under each text |
| Send one image, then 10, then 11 | One, ten, then "No reply. Support can't be reached right now." |
| Send a JPEG, a very wide, a very tall and a 1 pixel image in one reply, at 390 and 1280 pixels, in PACS and RIS | Nothing is cut off or stretched, and the page never scrolls sideways |
| Send a reply without `images`, then one with an empty list | Both show as before, without an empty frame |
| Send a good image together with a GIF, an SVG, an empty text, broken Base64, a `data:` address, and a PNG of 10 MB and one byte, one after the other | "No reply. Support can't be reached right now." and nothing saved. "Send again" works |
| Send a PNG of exactly 10 MB | It shows |
| Open an image's address as another person, signed out, and with an unknown id | 404, the sign-in page, 404 |
| Open the numbers 0, 3 and "x" of a reply with two images, and number 1 of a message without images | 404 |
| Look at the headers of an image | The right type, `nosniff`, `no-store` |
| Start with a database file made before this task | Its people, chats and messages are there, and new images are saved |
| Send a screenshot with the text "picture" | The practice images show. The data folder doesn't contain the screenshot |
| Let the images load slowly, once at the newest message and once scrolled up | It stays at the newest message. Scrolled up, it doesn't move |
| Choose "Yes" under an answer with images | "Thanks. That's noted.", and the images stay |
| Reach and open each image with the keyboard only | It works, and the focus can be seen |
| Send the same message id twice to the practice program | The same reply with the same images |
| Run the API check against the practice program, then against agents that never send `images` | Both pass. A copy that sends a GIF is caught |
| Read the log after all of this | No name, email, message text, token or image |

**Check with Docker.** Workers can't use Docker, so the supervisor runs this one as in task 8

| Do | Expect |
|---|---|
| Start the version before this task, sign up and ask. Then start this version on the same volume and ask "Show me a picture" | The person and the old chat are still there, and both images show |

- [ ] Write the tests and see them fail
- [ ] Build the reply's images, their table, their address and the practice images
- [ ] Show them in the chat
- [ ] See the tests pass
- [ ] Look at them in a browser, in PACS and RIS, at 390 and 1280 pixels
- [ ] Run the check with Docker
- [ ] Commit "feat: images from the agents"

---

## Finished when

WardLine starts with one command next to WardBook, and these four work from start to end:

1. A person signs up for Nile Crest Hospital, Cairo, with PACS. WardBook confirms them, and About shows the version.
2. They ask one question in English and one in Arabic, and each reply arrives by itself, also after a reload.
3. They report a problem and get a ticket number. A staff member moves that ticket to In progress in WardBook, and the chat shows it.
4. The practice program passes the API check. Any agents that pass it too can take its place.
