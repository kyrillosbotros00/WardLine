# WardLine: the API for the agents

The live chat and the support agents are two separate projects. They share no code and no database. They meet only in the two calls below, so whoever builds the agents needs only this file from the live chat.

**Status:** ready to build, 26 December 2026. Tried in a throwaway copy.

## 1. How it works

```
 WardLine (the live chat)                       the agents
 ------------------------                       ----------
 A person writes a message.
   1. POST /messages   ---------------------->  work out one reply
      shows the reply  <----------------------  answer, question,
                                                ticket or refusal
 The person rates an answer.
   2. POST /ratings    ---------------------->  note it
      shows the ticket <----------------------  a ticket, if the
                                                person wants one
```

WardLine calls, and the agents answer. The agents never call WardLine, so they don't need its address.

| | The live chat project | The agents' project |
|---|---|---|
| Builds | The side that calls, the API check for the other side (section 7), and a practice program that answers until the agents are ready (section 8) | The side that answers |
| Takes care of | Signing in, saving and showing the messages, showing a ticket's status | The reply, remembering the conversation, masking patient data, opening tickets in WardBook |

**To connect them,** WardLine needs two settings: `AGENTS_URL`, the agents' address, and `AGENTS_TOKEN`, a secret that both sides know.

- Both on one computer, without Docker: `http://localhost:8003`.
- Both in Docker: the agents join WardBook's network, where WardLine already is. The address is then the name of their service, for example `http://agents:8003`.
- On two computers: an address with HTTPS.

## 2. What every call carries

- **The secret,** in the header `Authorization: Bearer <secret>`. Without it, or with a wrong one, the reply is 401.
- **Form fields** in UTF-8: `multipart/form-data` with a screenshot, `application/x-www-form-urlencoded` without one. FastAPI reads both. Replies are JSON.
- **These seven fields.** They come every time, so the agents never have to store who the person is.

| Field | What it is | Example |
|---|---|---|
| `message_id` | The person's message | 32 characters, 0 to 9 and a to f |
| `chat_id` | The chat it belongs to | The same form |
| `product` | The one product this person works with | PACS, RIS or ERP |
| `version` | The version that the product reports. Can be empty | 5.0.3.1123 |
| `account_id` | The `Id` of the customer's profile in WardBook | 18 letters and digits |
| `name` | The person's name, up to 80 characters | Mona Adel |
| `email` | Their work email, up to 80 characters | mona.adel@nilecrest.example |

The country, the contract and WardBook's own version aren't sent. The agents read them in WardBook with the `account_id`.

## 3. Send a message: `POST /messages`

Two more fields. At least one of them is filled.

| Field | What it is |
|---|---|
| `text` | What the person wrote, up to 10,000 characters. Empty if they sent only a screenshot |
| `screenshot` | One PNG or JPEG file, up to 10 MB. Missing if there is none. It is always named `screenshot.png` or `screenshot.jpg`, because the original name can contain a patient's name |

**The reply** is 200 with these four parts, always all four, and `images` if there is something to show:

| Part | What it is |
|---|---|
| `kind` | `answer`, `question`, `ticket` or `refusal` |
| `text` | What the person reads. Plain text with line breaks, never empty. Markdown would show as typed |
| `sources` | For an answer, at least one manual page, each with `manual`, `section` and `page`. Otherwise an empty list |
| `ticket` | For a ticket, its number in WardBook, 8 digits. Otherwise `null` |
| `images` | Optional, with any kind. A list of up to 10 images in the order to show them. Each is one PNG or JPEG, up to 10 MB, as standard Base64 text without line breaks and without a `data:` prefix. Without images, leave the part out or send an empty list |

| Kind | When the agents send it | What the live chat does |
|---|---|---|
| `answer` | The manual has it | Shows the text, the sources and "Did this help?" |
| `question` | They need to know more | Shows it. The person's next message comes with the same `chat_id` |
| `ticket` | A real problem, or they are unsure | Shows the number and its status from WardBook, and ends the chat |
| `refusal` | The safety checks stopped the message | Shows the text |

An answer on its way back. This is the data itself, not program code:

```json
{
  "kind": "answer",
  "text": "Select the study, open Send, choose the destination and confirm.",
  "sources": [{"manual": "PACS manual", "section": "4.2 Sending studies", "page": 31}],
  "ticket": null
}
```

With images, one more part follows: `"images": ["iVBORw0KGgo...", "/9j/4AAQ..."]`. The chat shows them under the text and keeps them with the message, so they are still there after a reload. More than 10 images, or one that isn't a PNG or JPEG, is larger than 10 MB or isn't valid Base64, make the whole reply invalid, and the person sees "No reply".

## 4. Rate an answer: `POST /ratings`

Two more fields, `helped` and `ticket`, each "yes" or "no". The `message_id` is that of the message which was answered.

| The person chooses | `helped` | `ticket` | The agents reply |
|---|---|---|---|
| "Yes" | yes | no | 204, without any text |
| "No" | no | no | 204, without any text |
| "Open ticket", after "No" | no | yes | 200 and a reply of the kind `ticket`, with the four parts from section 3 |
| "No, thanks", after "No" | | | Nothing is sent |

"Open ticket" is a second call for the same message. It takes the place of the "No" before it, so the answer still counts as one that didn't help, and only once.

## 5. When no reply is possible

| The agents send | It means | The person sees |
|---|---|---|
| 429 with the header `Retry-After: 60` | Too many messages from this hospital | "Not sent. Your hospital has sent many messages. Try again in 60 seconds." |
| 503 with the header `Retry-After: 5` | Too busy right now | "Not sent. Support is busy. Try again in 5 seconds." |
| Anything else, or nothing within 120 seconds | Something is broken | "No reply. Support can't be reached right now." |

- The header gives the seconds to wait. The agents choose the number, and the person sees it. "Send again" works at once, so a message can come back too early. The agents then refuse it again.
- A call gets 422 if a field is missing or looks different from sections 2 to 4, or if there is neither text nor picture. Only spaces count as no text. WardLine has already looked at the picture's first bytes, so the agents don't have to check that it is a PNG or JPEG.
- WardLine never repeats a call by itself. The person presses "Send again", and the same call comes with the same `message_id`.
- If a "Yes" or "No" can't be delivered, the person sees "Not saved. Try again in a moment."

## 6. Seven rules for the agents

1. **One reply per message.** In `POST /messages`, the same `message_id` always gets the same reply. This also holds while the first call is still being worked on, and after the chat got a ticket. After 429 or 503 nothing has happened yet, so the next call starts fresh.
2. **One ticket per chat.** The `chat_id` is the ticket's `EscalationKey__c`, so WardBook itself refuses a second one. Once a chat has a ticket, every new message in it gets that ticket again. This happens when a reply was lost on the way.
3. **The agents remember the conversation.** WardLine sends only the new message, and one at a time for each chat. After 120 seconds without a reply the person can write again, so a new message can arrive while the old one is still being worked on.
4. **Whole, checked replies.** A reply comes complete, not word by word, after the safety checks and in the person's language. A ticket's text names the product team.
5. **Patient data.** Text and screenshot arrive as the person sent them. The agents mask them before anything goes to a cloud model, and drop the screenshot once it has been read. Images in a reply come from the manuals. They are never the person's own screenshot, also not a cropped or masked one, because WardLine saves the images that the agents send.
6. **Which version counts.** The one in the call, because that is what the person has on screen. If it is empty, WardBook's. If WardBook has none either, the agents ask. If the two differ, the ticket names both, so your staff can correct WardBook. To try this, stay signed in to the chat and change the version in WardBook.
7. **The version stays out of the chat.** Sources name the manual without it ("PACS manual"), and an answer mentions a version only when the person asks about one.

**One trap for the builder.** FastAPI treats an empty form field as missing. Give `text` and `version` an empty default value, or it refuses every screenshot without text and every hospital without a version.

## 7. The API check

The live chat project contains a test for any agents. It sends the calls below to an address and shows which one got a wrong reply. The practice program has to pass it, and so do your agents before you connect them.

| It sends | It expects |
|---|---|
| Both calls without the secret, then with a wrong one | 401 |
| A question, twice with the same message id | The same reply both times, with all four parts |
| The same message twice at the same moment | The same reply both times |
| A question in Arabic | A reply with Arabic letters |
| A picture without text | A reply with all four parts |
| Every call above and below | If the reply has images, there are at most 10, and each is a PNG or JPEG in Base64, up to 10 MB |
| A question without a version | A reply with all four parts |
| A rating with "yes" | 204, without any text |
| "Open ticket" twice for the same answer | A ticket with the same number both times. WardBook knows this number |
| One more message in that chat | The same ticket again |
| A message without a chat id, then one with neither text nor picture | 422 |

- **To run it,** set `AGENTS_URL` and `AGENTS_TOKEN` to the agents' address and secret, and `WARDBOOK_URL` and `WARDBOOK_TOKEN` to the WardBook that they use. Then start `uv run pytest tests/test_agents_api.py` in the live chat's folder.
- Your agents open real tickets during this test, so use WardBook's demo customers.
- It asks "How do I send a study to another PACS?". If your manuals don't answer that, change the question at the top of the file.
- It can't judge whether an answer is right. That is tested in the agents' project.
- Tried on 26 December 2026: a correct copy passed, and each of eight copies with one mistake was caught.

## 8. Until the agents are ready

A small practice program answers both calls with fixed replies. `wardline practice` starts it on port 8003.

Its page `http://localhost:8003/docs` lists both calls with every field, and you can send one by hand there. Press "Authorize" first and type the secret. Only this page needs the internet. The calls don't.
