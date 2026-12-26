# Krishna Saarthi

A website where anyone can ask a life question and get an answer grounded in the Bhagavad Gita, with related teachings from the Ramayana, Mahabharata, Upanishads, Vedas and India's teachers. FastAPI, Jinja and Tailwind, connected to your Chat Platform API.

## Run it

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

Open `.env` and set `CHAT_API_BASE_URL` and `CHAT_API_TOKEN`. Then:

```bash
python -m app.check                # tests your API with one real question
uvicorn app.main:app --reload --port 8080
```

Open http://127.0.0.1:8080.

### Run in the background on Ubuntu

First-time setup, from the project folder:

```bash
sudo apt update && sudo apt install -y python3-venv
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp -n .env.example .env            # then fill in .env
```

Start it. It keeps running after you close the terminal:

```bash
nohup .venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 1997 > app.log 2>&1 & echo $! > app.pid
```

```bash
tail -f app.log                    # watch the log (Ctrl+C to leave)
curl http://127.0.0.1:1997/healthz # check that it is running
kill "$(cat app.pid)"              # stop it
```

This does not restart after a crash or reboot. For a server, use a systemd service instead. Run this from the project folder:

```bash
sudo tee /etc/systemd/system/krishna-saarthi.service > /dev/null <<EOF
[Unit]
Description=Krishna Saarthi
After=network-online.target
Wants=network-online.target

[Service]
User=$USER
WorkingDirectory=$PWD
ExecStart="$PWD/.venv/bin/uvicorn" app.main:app --port 8080
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
EOF
sudo systemctl daemon-reload
sudo systemctl enable --now krishna-saarthi
```

```bash
systemctl status krishna-saarthi        # check
journalctl -u krishna-saarthi -f        # watch the log
sudo systemctl restart krishna-saarthi  # after changing the code or .env
sudo systemctl disable --now krishna-saarthi  # stop, and do not start at boot
```

Use one method or the other, not both: running two copies splits the visitor limits. The `nohup` command above accepts connections from anywhere on port 1997, without encryption, so use it for testing. The systemd service listens only on the machine itself, on port 8080. For real visitors, put an HTTPS reverse proxy such as Nginx or Caddy in front (see "Before going public").

To try the site without your API, run `uvicorn mock_api:app --port 8000` in a second terminal and put any token in `.env`.

## Sign-in

Visitors sign in with a 10-digit Indian mobile number. The password is that number reversed: `9876543210` signs in with `0123456789`. There is no sign-up and no user list, so any valid number works.

This is not real protection. Anyone who knows a number can work out its password, and the number is not verified. Do not store anything private behind it; add an SMS code first.

The number is kept only in a signed cookie, for 30 days. Set `SESSION_SECRET` in `.env` to keep visitors signed in when the server restarts.

## Other texts, stories and sayings

Below the Gita answer, the page can show up to 2 teachings from other texts and teachers, 1 traditional story, 1 real-life story, and 2 muhavare or sayings. All come from `app/data/wisdom.json`, each applied to the visitor's question. The guide can only use entries in that file, so it cannot invent a source. If nothing fits, a section is left out, and none appear when someone may be in distress.

Each entry is `[code, source, teaching]`. To add one, use a new code: `s` for a story, `h` for a real life, `p` for a saying, or `r`, `m`, `u`, `v`, `g` for texts and teachers, then an unused number. Write it in your own words, and restart the app. The entries are short paraphrases written with AI help: have someone who knows the texts check them before going public.

## Voice

- **Speak:** the microphone button turns speech into text in the question box. Choose the language under "I speak". It appears only in browsers that support speech recognition, such as Chrome and Edge, and needs HTTPS (or localhost).
- **Listen:** each finished answer can be read aloud with the voices installed on the visitor's device. A Hindi answer needs a Hindi voice.

Some browsers, including Chrome, send microphone audio to their own speech service. This app never receives it.

## How it uses your API

| Step | Call |
|---|---|
| Choose 1 to 3 verses and up to 6 other teachings, stories and sayings, and check for distress | `POST /v1/run` with `json_schema` |
| Write the answer | `POST /v1/stream` with `raw_events: true` |
| Connection check only | `GET /health`, `/v1/models`, `/v1/config` |

Every call sends `tools: "none"`, `mcp_servers: []`, `trust_project: false` and `persist_session: false`, so a visitor cannot make Claude run commands, read files or use your MCP servers. Keep it that way on a public site.

The spec does not define response bodies. The app expects `structured_output` from `/v1/run` and Claude Code's stream-json events from `/v1/stream`. If `app.check` reports an unexpected response, change `_structured` or `_event_text` in `app/client.py`.

## Where things are

- `app/guide.py`: the guide's voice, rules, distress detection and answer flow
- `app/data/`: the Gita verses and the other teachings
- `app/client.py`: the API client
- `app/auth.py`: sign-in and the session cookie
- `app/main.py`: routes and visitor limits
- `app/templates/`, `styles/app.css`: the page. After changing them or `app.js`, run `npm install` once, then `npm run css`
- `tests/`: `pip install pytest`, then `python -m pytest`

## Before going public

- Serve it over HTTPS, and use HTTPS for `CHAT_API_BASE_URL` unless both run on one machine.
- Behind a reverse proxy, start uvicorn with `--proxy-headers --forwarded-allow-ips=<proxy address>`. Otherwise all visitors share one rate limit.
- Run one worker. The limits are held in memory.
- Set the limits and `CHAT_MAX_BUDGET_USD` to what you can afford.

Questions are not stored or logged by this app. Check what your API logs.

Verses: [gita/gita](https://github.com/gita/gita), public domain (Unlicense). Fonts: Mukta, Tiro Devanagari Sanskrit and Yatra One, SIL Open Font License.
