# WardLine: design

Product 2 of 3. A live chat that opens inside the hospital's PACS, RIS or ERP. It exists only to bring people's questions to the support agents and the replies back.

**Status:** approved on 25 December 2026, with one addition from you: in the real app the product itself reports the customer, the product and its version, and WardBook confirms them. On 26 December you approved the look of the screens, with the version only under "About" (section 3). You also decided that the agents are a separate project, and that this one only provides the API to talk with them (section 7). The tasks are in [02-wardline-tasks.md](02-wardline-tasks.md).

**See it:** open [02-wardline-mockup.html](02-wardline-mockup.html) in a browser. It is a picture you can click, not the product. Nothing is saved or sent.

## 1. What it does

1. A person **signs up** with their customer name, branch name and the one product they work with. WardLine checks them in WardBook.
2. After **signing in**, they see an empty screen that stands in for their PACS, RIS or ERP. The menu under their name contains **Live chat**.
3. They **chat**. They write in any language or paste a screenshot, and get an answer, a question back, or a ticket number.

If a feature doesn't serve one of these three, it is not in WardLine.

**The name.** WardBook keeps the ward's records. WardLine is the line people call on. Hospital staff never see the name, because their menu just says "Live chat". Other options: Handset, Bellcord.

## 2. How it fits

```
 the person's browser
 +-- empty PACS, RIS or ERP screen ------------------+
 |  menu: Live chat, About,        +-- live chat --+ |
 |  Sign out                       | a page of its | |
 |  (nothing else works)           | own, shown in | |
 |                                 | a frame       | |
 |                                 +---------------+ |
 +---------------------------------------------------+
                        |  pages, messages, live replies
                        v
 +-- WardLine (one small app, one database file) ----+
 |  people, chats, messages                          |
 +---------------------------------------------------+
        | MCP: the check,              | the API: each message and
        |      ticket status           |          each "Did this help?"
        v                              v
    WardBook                     the support agents
                                 (a separate project)
```

**Why the chat is a page of its own.** A real PACS, RIS or ERP can show a web page inside itself, in a frame or a web view, also when it is a desktop program. So the chat can move into a real product later without being rebuilt. Our empty screen shows it in the same way.

**Where the customer details come from.** The real product already knows them and reports them through its API. Our empty screens have no API, so the sign-up page stands in for it. The check in WardBook is the same in both.

| | Now, in the simulation | Later, in the real app |
|---|---|---|
| Who the person is | Sign-up and sign-in | The product reports it |
| Customer, branch and product | Chosen on the sign-up page | The product's API reports them |
| The product's version | Taken from WardBook at each sign-in | The product's API reports it |
| The check | One query in WardBook | The same query |

## 3. The pages

| Page | What it has |
|---|---|
| Sign up | **You:** full name, work email, password. **Your product:** customer name, branch name, product |
| Sign in | Email and password |
| Product screen | The product's name, the customer and branch, and a menu under the person's name: **Live chat**, **About**, **Sign out**. The rest is an empty drawing in the look of the real product: a viewer without a study for PACS, a worklist without exams for RIS, an invoice list without invoices for ERP |
| About | A small window with the product's full name, its version, the customer and the branch |
| Live chat | The messages, a box to write in, "New chat" |

**Sign up**

- "Your product" stands in for what the real product reports by itself, and the page says so.
- Customer, branch and product are chosen from WardBook's lists. The branch list follows the customer, and the product list shows only what that branch has. The server then runs the check (section 6), so nobody can sign up with something that isn't in WardBook.
- The version isn't asked for. WardLine takes it from WardBook.
- One product per person. It can't be changed later.
- One account per email address. The password has at least 8 characters.
- An expired contract stops nobody from signing up or chatting. What happens then is up to the agents.

In real use the hospital's own IT creates the accounts, and the product says who is signed in. Then this page isn't needed (section 14).

**The product screen**

```
 PACS, dark
 PACS  [Nile Crest Hospital, Cairo]                       Mona Adel v
 +----------+------------------------------------------+-------------
 | series   |                                          | Live chat
 |          |              No study open               | About
 |          |                                          | Sign out
 |          |  (=) ( tools                          )  +-------------
 +----------+------------------------------------------+

 RIS and ERP, light, with an orange bar
 | RIS \  Nile Crest Hospital, Cairo                      Mona Adel v
 +--------------+--------------------------------------+-------------
 | Appointments |  search fields              [Search] | Live chat
 | Worklist    <|  Patient ID   Status   Patient name  | About
 | Finance      |  No records to view.                 | Sign out
 +--------------+--------------------------------------+-------------
```

**About.** The version shows only here: not in the top bar, not at sign-up and not in the chat.

```
 About PACS
 Picture archiving and communication system

 Version    5.0.3.1123
 Customer   Nile Crest Hospital
 Branch     Cairo

 [Close]
```

- If WardBook has no version, it says "Not known". Harborlight Clinic is an example.
- A real product has its own About window. Ours belongs to the empty screen, not to the chat.

The chat opens beside the content and never covers it, because nothing should hide a medical image. Only on a narrow screen, such as a phone, does it take the whole width. It has the look of the product around it: dark with orange in PACS, light with blue in RIS and ERP.

**The look.** There are two. PACS has the dark look of a modern viewer. RIS has the light look of a hospital system with an orange bar, and ERP takes it over.

| | Dark look | Light look |
|---|---|---|
| Used for | PACS, signing up and signing in | RIS and ERP |
| Background | Nearly black `#141417`, panels `#202022` | Light grey `#f4f4f4`, panels white |
| Top bar | As dark as the background | Orange `#f6921e`, the product's name in a white tab |
| Selected and highlighted | Orange `#f6921e` | Blue `#2e6da4` |
| Buttons, and the person's messages | Deep orange `#b85c00`, white text | Blue `#2e6da4`, white text |
| Support's messages | Dark grey `#2c2b31` | Light grey `#ececec` |
| Typical parts | Series on the left, a black image area, a round tool bar | A grey menu on the left, search fields, a striped list |
| Font | Segoe UI | Helvetica or Arial |

- **The ticket** is orange with dark text in both.
- **Where it comes from:** the colours and the arrangement follow real products that you chose. No name, logo or picture of them is used. The screens just say PACS, RIS and ERP.
- **Easier to read.** White text on the bright orange has a contrast of only 2.3, and the usual minimum is 4.5. So the orange under white text is deeper, and the text on the orange bar is dark.
- **Only drawings.** The series, tools, menu entries and search fields can't be clicked.

## 4. The chat

```
 Live chat                                   [New chat]  [x]
 -----------------------------------------------------------
 You're chatting with an AI assistant for PACS. If it can't
 help, it opens a ticket for an engineer.

                      How do I send a study to another PACS?
 Select the study, open Send, choose the destination and
 confirm.
 Source: PACS manual, 4.2 Sending studies, page 31
 Did this help?  [Yes]  [No]
 -----------------------------------------------------------
 [ Write a message                             ] [+] [Send]
 You can paste a screenshot. It isn't saved. Please leave
 out patient names.
```

**Writing**

- Up to 10,000 characters, because people paste logs. Enter sends. Shift and Enter start a new line.
- One screenshot per message: pasted, dropped or chosen. PNG or JPEG, up to 10 MB. A screenshot without text is fine.
- One message at a time. The next one can be typed but not sent until the reply is there, because the agents work in turns.

**The four replies**

| Reply | What the person sees | When the agents send it |
|---|---|---|
| **Answer** | The text, the manual pages it comes from, and "Did this help?" | The normal case |
| **Question** | The question. The person answers in the chat | The manual has no good match, it is unclear which product has the problem, a screenshot can't be read, or nobody knows the version |
| **Ticket** | The number, the product team and the status. The chat ends here | A real problem, an unsure case, or "Open ticket" after an answer that didn't help |
| **Refusal** | A short, polite text | The safety checks |

- **Whole answers.** An answer appears complete, not word by word. It has to pass the agents' checks first, and showing it earlier would show unchecked text. Until then the chat shows "Support is typing".
- **Images in a reply.** Any reply can bring up to 10 images, for example the steps from the manual. They stand one below the other, under the text and above the sources, never wider than the message. A click opens one in full size in a new tab. The agents take them from the manuals and never send back a person's own screenshot.
- **"Did this help?"** Both answers are recorded. After No, the chat asks "Open a ticket for an engineer?", with "Open ticket" and "No, thanks".
- **A ticket ends the chat.** So a chat never makes two tickets, and the engineer gets the whole conversation. The person can start a new chat.
- **Ticket status.** Open, In progress or Closed, read from WardBook each time the chat is opened.
- **Coming back.** The chat opens where the person left it. "New chat" starts an empty one. Older chats stay stored but aren't listed.

**When something fails**

| What happens | What the person sees |
|---|---|
| Too many messages from the hospital | "Not sent. Your hospital has sent many messages. Try again in 60 seconds." |
| The agents are too busy | "Not sent. Support is busy. Try again in 5 seconds." |
| The agents can't be reached, or don't reply within 2 minutes | "No reply. Support can't be reached right now." |
| The page is reloaded or the connection drops while waiting | Nothing is lost. The reply is there when the chat is open again |
| WardLine restarts while waiting | "No reply", as above |
| WardBook is down | Signing up isn't possible. Signing in and chatting still work. A ticket shows its number without the status |

The first three and the restart also show **Send again**. It works at once and uses the same message id, so the agents never answer twice. The seconds are the ones that the agents sent. After a reload, a screenshot has to be attached again, because it was never saved.

## 5. What is stored

| Thing | Fields |
|---|---|
| Person | Name, email, password as a hash, the WardBook profile's `Id`, customer and branch name, product, version |
| Chat | Id, person, start time, ticket number if there is one |
| Message | Id, chat, who wrote it, kind, text, sources, time, whether it had a screenshot, state, "Did this help?" |

- The customer name, the branch name and the version are copies, refreshed at each sign-in. The `Id` is what counts, so correcting a name in WardBook breaks nobody's account.
- The version stands in for what a real product reports. The real one will report it each time the chat opens, so there it is always current.
- **Images from the agents:** kept with their message, so they are still there after a reload.
- **Not stored:** the person's screenshot. Country, zone and contract stay in WardBook, where the agents read them.

## 6. The link to WardBook

WardLine uses its own token, `live-chat`, and only reads.

| Moment | What it reads | If WardBook is down |
|---|---|---|
| The sign-up page opens | Every customer and branch, with its products | "Signing up isn't possible right now. Try again later." |
| The sign-up form is sent | **The check:** does this customer and branch have this product? The reply gives the profile's `Id` and the version | The same message |
| Someone signs in | The current customer name, branch name and version. If the profile no longer has this product, the person can't sign in | The stored copy is used |
| A chat with a ticket opens | The ticket's status | Only the number shows |

- The queries are fixed. Only names, ids and ticket numbers go into them. Names are escaped first, so no name can change what a query does.
- Capitals and extra spaces don't matter, also in accented and Arabic names. Every other difference does: "Nile Crest Hosp." isn't found.
- **A different version stops nobody.** A hospital may have upgraded before anyone changed WardBook, and its people still need help. Rule 6 of the API says which version counts and how your staff hear about the difference.

## 7. The API for the agents

The support agents are a project of their own, and no part of them is built here. This project gives them one thing: the API to talk with the live chat. It has its own file, [02-wardline-api.md](02-wardline-api.md), and whoever builds the agents needs only that file.

| Call | When WardLine sends it | What the agents send back |
|---|---|---|
| **Send a message** | The person sends text, a screenshot or both | One reply: an answer, a question, a ticket or a refusal |
| **Rate an answer** | The person chooses "Yes", "No" or "Open ticket" | Nothing, or the ticket |

- WardLine's server calls, and the agents answer. The browser never talks to the agents.
- Every call carries the product, the version, the WardBook profile's `Id`, and the person's name and email. So the agents don't have to store who the person is.
- The file also has seven rules for the agents, for example one reply per message and one ticket per chat.
- **The API check** sends real calls to any address and shows whether the agents behind it keep to the API. Connecting them then means setting one address and one secret.

## 8. The practice program

Until your agents are ready, a small practice program answers the two calls, so the live chat can be used and tested on its own. It has no AI, no link to WardBook and nothing of the agents' work. Its replies are fixed, and each one says that it is a practice reply.

| The message contains | It replies with |
|---|---|
| "unclear" | A question |
| "problem" | A ticket, always with the number 00001001 |
| "weather" | A refusal |
| "limit" or "busy" | The two "Not sent" cases |
| "picture" | The practice answer with two practice images |
| Anything else | An answer with two sources, in Arabic if the message is in Arabic |

- **Tickets.** 00001001 is an open ticket in WardBook's demo data, so the chat can show its real status. "Open ticket" after an answer gives the same number. Real tickets come with your agents, because opening them is their work.
- **Trying the API by hand.** The program has a page that lists both calls with every field and sends one when you press a button.

## 9. Safety

- **Sign-in** starts from WardBook's finished code, copied and adapted. It already has sessions kept on the server, forms accepted only from our own pages, the same message for a wrong email and a wrong password, and size limits.
- **Own chats only.** Nobody can open another person's chat, even with its address.
- **Screenshots** are passed on and forgotten. They are never saved or logged. Their file names are dropped too, because they can contain a patient's name.
- **Images from the agents** are saved, and only the person who owns the chat can open them. WardLine takes only PNG and JPEG, so an image can't run anything.
- **Typed text** can contain patient data. It stays in WardLine's own database and never appears in logs. The chat asks people to leave out patient names, and the agents mask what gets through.
- **Text is shown as text.** Nothing that a person or the agents write can run.
- **Tokens** for WardBook and the agents stay on the server.
- **The frame.** Only our own product screen can show the chat.
- **AI is named.** The first line of every chat says that an AI assistant answers.

## 10. How it is built

One small Python app, one container, one database file. The same tools as WardBook, so nothing new has to be learned.

| Part | Choice | Why |
|---|---|---|
| App and pages | Python 3.14, FastAPI 0.168, Jinja2 3.1 | As in WardBook |
| Live replies | Server-sent events, built into FastAPI | Only the server has to push something. The browser reconnects by itself |
| In the browser | Three short scripts of our own | For the sign-up lists, for opening the chat, and for the chat itself. No framework |
| Link to WardBook | Official `mcp` library 2.4 | WardBook's server uses the same one |
| The API to the agents | httpx2 2.18 | Already comes with `mcp` |
| Database | SQLite with SQLAlchemy 2.1 | As in WardBook |
| Passwords | argon2-cffi 25.1 | As in WardBook |
| Tools | uv, pytest, ruff | As in WardBook |

It listens on port 8002, and the practice program on 8003. WardBook has 8001.

```
wardline/
  README.md
  Dockerfile, compose.yaml
  docs/agents-api.md   the API, for whoever builds the agents
  src/wardline/
    models         people, chats and messages
    access         accounts and passwords
    wardbook_link  the four reads from WardBook
    agents_link    the two calls to the agents
    chat           sending, waiting and live replies
    web            the four pages
    practice       the practice program
    main           the commands that start WardLine and the practice program
    templates/, static/
  tests/
```

**Notes for the builder.** The first five come from throwaway tests on 25 December 2026. Those about WardBook used its real code.

- While a chat is open, the server doesn't stop, because the live connection never ends. It was still running after 8 seconds. With a stop limit of 1 second it stopped in 1.2.
- A reload while waiting loses nothing if the page tells the live connection which message it showed last.
- Ctrl+V hands the screenshot to the page as a file. No extra library is needed.
- The check took about 10 ms with a new connection each time, so nothing has to be cached.
- When WardBook is down, the `mcp` client raises a group of errors with the connection error inside it.
- Open the live connection only when the chat is opened. A browser allows only six at once to the same address.
- Live replies are passed on in memory, so WardLine runs as a single process.
- WardBook answers only to the host names `localhost`, `127.0.0.1` and `wardbook`. From its container, WardLine has to use `wardbook`.

## 11. Build order

WardBook had to come first, because the sign-up asks it through MCP. It works now. The order is the one you chose for WardBook: project setup, then database and backend, then the pages.

| Step | We build | Done when |
|---|---|---|
| 1 | The project, the accounts and the link to WardBook (tasks 1 and 2) | WardBook confirms PACS for Nile Crest Hospital, Cairo, and refuses ERP there |
| 2 | The API, the API check and the practice program, then the chat itself, still without pages (tasks 3 and 4) | The practice program passes the API check. A question in English and one in Arabic get their replies. A message that was waiting during a restart can be sent again |
| 3 | The pages: sign-up, sign-in, product screens, the chat, screenshots and tickets (tasks 5 to 7) | You report a problem in the browser and get a ticket number. You set that ticket to In progress in WardBook, and the chat shows it |
| 4 | Container and README (task 8) | It starts with one command next to WardBook, and step 3 works there too |

## 12. Choices I made for you

| Choice | Instead of | Why |
|---|---|---|
| People get help from an engineer through a ticket | An engineer joining the chat live | Your files describe tickets only. Joining live needs a screen for engineers, who is online, and working hours in three zones |
| A ticket ends the chat | Chatting on after a ticket | One chat never makes two tickets |
| After No, the chat asks before it opens a ticket | Opening one at once, as your files say | One wrong click would send work to an engineer and end the chat. The No still counts for the test set |
| The ticket's status shows in the chat | Only its number | The person sees that someone is working on it, and it takes one read from WardBook |
| If the product and WardBook report different versions, the product's counts | WardBook's version | It is what is on the person's screen, and WardBook can be behind after an upgrade. The ticket names both |
| The version comes from WardBook at each sign-in | A field on the sign-up page | You want the version only under About. The real product reports it by itself |
| WardLine calls the agents and waits for the reply | The agents calling WardLine back later | The agents only have to answer two calls, and don't need WardLine's address |
| The practice program always names the same demo ticket | Opening real tickets in WardBook | That is the agents' work, and it would be thrown away once they exist |
| The chat is its own page in a frame | A script that draws the chat into the product's page, or a chat built into our empty screen | A script works only in web pages. A built-in chat would have to be rebuilt for a real product |
| A small chat of our own | Chatwoot or Chainlit | Chainlit comes closest, but its own storage for chats is made for PostgreSQL, and it doesn't support Python 3.14 yet. Chatwoot needs PostgreSQL, Redis and a worker process. With either we would still have to build the sign-up, the product screens and the link to WardBook |
| Server-sent events | WebSocket | Replies go one way, from the server to the browser |
| Plain text | Formatted text | Numbered steps read well in plain text, and nothing in it can run |
| Signing up and signing in have the dark look | The light look | They come before the product screen, and the dark look is the more modern of the two |
| Buttons and labels in English | Translated screens | As in WardBook. Messages can be in any language |

## 13. Left out on purpose

Add these only when they are needed: an engineer joining live, a list of older chats, changing the product, forgotten passwords, checking the email address, sounds and notifications, several screenshots in one message, other kinds of files, voice, quick-answer buttons, translated screens.

## 14. Before real use

Fine for a simulation, but not for a real hospital:

1. **The product's API replaces sign-up and sign-in.** It reports the person, customer, branch, product and version, and the check in section 6 confirms them. Until then, anyone who can open the sign-up page sees all customer names. Three things to settle with the people who build the product:
   - The report has to come from the product's server, with a secret key. Whatever passes through the person's browser can be changed there.
   - It has to include the branch, because WardBook keeps one profile per branch.
   - Both systems have to write the names the same way. A customer number would be safer than a name.
2. **The chat's address.** If the product is a web page, the chat has to run under the same domain. Otherwise the browser doesn't send our sign-in to the frame.
3. **The chat's place in the product.** If the real viewer already has a panel for assistants with a tab for live chat, the chat belongs there, and the menu entry isn't needed.
4. **HTTPS**, and a rule for when old chats are deleted.
5. **Your agents** take the place of the practice program, once they pass the API check.

## Sources

- [FastAPI: server-sent events](https://fastapi.tiangolo.com/tutorial/server-sent-events/)
- [Limit of six live connections per browser](https://developer.mozilla.org/en-US/docs/Web/API/Server-sent_events/Using_server-sent_events)
- [Chatwoot: what it needs to run](https://developers.chatwoot.com/self-hosted/deployment/requirements)
- Chainlit: [where it stores chats](https://docs.chainlit.io/data-layers/overview), [supported Python versions](https://pypi.org/project/chainlit/)
