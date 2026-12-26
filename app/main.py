"""Krishna Saarthi web app."""
import asyncio
import json
import logging
import secrets
import time
from collections import deque
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import parse_qs

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field, field_validator

from . import auth
from .client import ChatAPI, ChatAPIError
from .config import get_settings
from .guide import answer

HERE = Path(__file__).parent
log = logging.getLogger("uvicorn.error")
templates = Jinja2Templates(directory=HERE / "templates")
# Added to the script and style links, so browsers fetch them again after an update.
templates.env.globals["version"] = max(int((HERE / "static" / f).stat().st_mtime) for f in ("app.js", "app.css"))

STARTERS = [
    "I work hard but nothing comes of it. Why keep going?",
    "मेरा मन बहुत भटकता है, इसे शांत कैसे करूँ?",
    "Family ek career chahti hai, main dusra. Kya karun?",
    "I can't forgive someone who hurt me.",
]

# For the microphone, which has to be told what language to expect.
LANGUAGES = [
    ("en-IN", "English"), ("hi-IN", "हिन्दी"), ("bn-IN", "বাংলা"), ("gu-IN", "ગુજરાતી"), ("kn-IN", "ಕನ್ನಡ"),
    ("ml-IN", "മലയാളം"), ("mr-IN", "मराठी"), ("pa-IN", "ਪੰਜਾਬੀ"), ("ta-IN", "தமிழ்"), ("te-IN", "తెలుగు"),
]


class Limiter:
    """Per-visitor and daily limits, held in memory: run one worker, or move this to Redis."""

    def __init__(self, per_minute: int, daily: int):
        self.per_minute, self.daily = per_minute, daily
        self.hits: dict[str, deque[float]] = {}
        self.day, self.count = date.today(), 0

    def check(self, who: str) -> str | None:
        now = time.monotonic()
        if self.day != date.today():
            self.day, self.count = date.today(), 0
        for key in [k for k, q in self.hits.items() if q[-1] < now - 60]:
            del self.hits[key]
        q = self.hits.get(who, deque())
        while q and q[0] < now - 60:
            q.popleft()
        if len(q) >= self.per_minute:
            return "You have asked many questions in a short time. Please wait a minute."
        if self.count >= self.daily:
            return "The guide has answered all it can today. Please come back tomorrow."
        q.append(now)
        self.hits[who] = q
        self.count += 1
        return None


@asynccontextmanager
async def lifespan(app: FastAPI):
    s = get_settings()
    app.state.api = ChatAPI(s)
    app.state.limiter = Limiter(s.rate_per_minute, s.daily_limit)
    secret = s.session_secret.get_secret_value() if s.session_secret else secrets.token_hex(32)
    app.state.session_key = secret.encode()
    app.state.slots = asyncio.Semaphore(s.max_concurrent)
    yield
    await app.state.api.close()


app = FastAPI(title="Krishna Saarthi", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")


@app.middleware("http")
async def security_headers(request: Request, call_next):
    r = await call_next(request)
    r.headers["Content-Security-Policy"] = (
        "default-src 'self'; img-src 'self' data:; object-src 'none'; "
        "base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
    )
    r.headers["X-Content-Type-Options"] = "nosniff"
    r.headers["Referrer-Policy"] = "no-referrer"
    return r


class Message(BaseModel):
    role: Literal["user", "assistant"]
    text: Annotated[str, Field(min_length=1, max_length=4000)]


class Ask(BaseModel):
    messages: Annotated[list[Message], Field(min_length=1, max_length=9)]

    @field_validator("messages")
    @classmethod
    def _last(cls, v: list[Message]) -> list[Message]:
        if v[-1].role != "user" or not v[-1].text.strip():
            raise ValueError("the last message must be a question")
        return v


def signed_in(request: Request) -> str | None:
    return auth.read_session(request.cookies.get(auth.COOKIE), request.app.state.session_key)


@app.get("/", response_class=HTMLResponse)
async def home(request: Request):
    mobile = signed_in(request)
    if not mobile:
        return RedirectResponse("/login", 303)
    return templates.TemplateResponse(request, "index.html", {"starters": STARTERS, "mobile": mobile, "languages": LANGUAGES},
                                      headers={"Cache-Control": "no-store"})


@app.get("/login", response_class=HTMLResponse)
async def login_page(request: Request):
    if signed_in(request):
        return RedirectResponse("/", 303)
    return templates.TemplateResponse(request, "login.html")


@app.post("/login", response_class=HTMLResponse)
async def login(request: Request):
    form = parse_qs((await request.body()).decode("utf-8", "replace"))
    typed = form.get("mobile", [""])[0]
    mobile = auth.clean_mobile(typed)
    if not mobile:
        error = "Enter a 10-digit mobile number."
    elif not auth.password_ok(mobile, form.get("password", [""])[0]):
        error = "That mobile number and password do not match."
    else:
        r = RedirectResponse("/", 303)
        r.set_cookie(auth.COOKIE, auth.make_session(mobile, request.app.state.session_key), max_age=auth.MAX_AGE,
                     httponly=True, samesite="lax", secure=request.url.scheme == "https")
        return r
    return templates.TemplateResponse(request, "login.html", {"error": error, "mobile": typed}, status_code=401)


@app.post("/logout")
async def logout():
    r = RedirectResponse("/login", 303)
    r.delete_cookie(auth.COOKIE)
    return r


@app.get("/healthz")
async def healthz():
    return {"ok": True}


@app.post("/ask")
async def ask(body: Ask, request: Request):
    """Answer a question as a stream of JSON lines."""
    state = request.app.state
    if not signed_in(request):
        raise HTTPException(401, "Your sign-in has ended. Reload the page to sign in again.")
    # Limited by address, not mobile number: anyone can sign in with any number.
    who = request.client.host if request.client else "unknown"
    if blocked := state.limiter.check(who):
        raise HTTPException(429, blocked)
    messages = [m.model_dump() for m in body.messages]

    async def events():
        try:
            async with state.slots:
                async for event in answer(state.api, messages):
                    yield json.dumps(event, ensure_ascii=False) + "\n"
        except ChatAPIError as e:
            # Details go to the server log only; questions are never logged.
            log.error("Chat API: %s", e)
            text = ("The guide is busy just now. Please wait a minute and ask again." if e.status == 429
                    else "The answer did not come through. Please try again.")
            yield json.dumps({"type": "error", "text": text}) + "\n"

    return StreamingResponse(
        events(), media_type="application/x-ndjson",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )
