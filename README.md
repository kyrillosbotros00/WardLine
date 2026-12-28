# WardLine

WardLine brings live support chat to simulated PACS, RIS and ERP screens. It reads customers and ticket status from WardBook. Use demo data only. **Real use requires HTTPS.**

## Start the demo

Start in an empty folder with Docker Compose, Git and uv installed. Choose a demo password when prompted. If WardBook already runs with demo data, open its folder and reuse your `live-chat` token or run just the last command. It revokes the previous token and prints the new one once.

```sh
git clone https://github.com/kyrillosbotros00/WardBook.git
cd WardBook
docker compose up --build -d
docker compose exec wardbook wardbook demo
docker compose exec wardbook wardbook new-token live-chat
```

Save the token privately. From the WardBook folder, install WardLine alongside it. If you already have WardLine, open its folder and run only the copy command.

```sh
cd ..
git clone https://github.com/kyrillosbotros00/WardLine.git
cd WardLine
cp .env.example .env
```

In `.env`, paste the token after `WARDBOOK_TOKEN=` and enter a new random secret after `AGENTS_TOKEN=`. WardLine and practice share this secret. Leave `AGENTS_URL` blank for practice. Leave `WARDBOOK_NETWORK` blank for `wardbook_default` or enter WardBook’s network name.

Run `docker compose up --build -d`. [Sign up](http://localhost:8002/sign-up) for Nile Crest Hospital, Cairo, PACS. Open **Live chat** under your name.

Try `picture` for two images, `unclear` for a question, `weather` for a refusal, `limit` or `busy` for a retry, or `problem` for demo ticket **00001001**. Other messages get a practice answer.

## Tests

Run `uv run pytest` in WardLine. Browser tests need Chrome installed. Run `uv run ruff check` for style.

## Connect your agents

1. Read [docs/agents-api.md](docs/agents-api.md).
2. Export `AGENTS_URL`, `AGENTS_TOKEN`, `WARDBOOK_URL` and `WARDBOOK_TOKEN` in a separate shell using addresses reachable from this computer. Run `uv run pytest tests/test_agents_api.py`. Use a demo WardBook because this check opens tickets.
3. Join your agents to WardBook’s network. In WardLine’s `.env`, set `AGENTS_URL` to their address on that network and `AGENTS_TOKEN` to their shared secret. Run `docker compose up -d` in the original shell.
