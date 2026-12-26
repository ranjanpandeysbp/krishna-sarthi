"""A stand-in for the Chat Platform API, for trying the site without the real one.

    uvicorn mock_api:app --port 8000     (any token works except "wrong")
"""
import asyncio
import json

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

app = FastAPI()
app.state.requests = []

ANSWER = """That sounds tiring, friend. Krishna tells Arjuna that the work is yours, but the result is not yours to command [2.47]. (This is a sample answer from the mock API.)

This week, pick one task and finish it for its own sake. Be a friend to yourself while you do [6.5] [9.99].

===
2.47 | You have a right to your work, not to a claim on its fruits.
6.5 | Lift yourself by your own self; you can be your own friend or your own enemy.
r3 | Hanuman lost heart in Lanka, then chose to search once more. Try once more before you decide it is over. (Sample.)
u1 | Yama tells Nachiketa that the good and the pleasant are different paths. Ask which one this is. (Sample.)
s16 | King Vikram went back for the Betal every time it escaped. Begin again, as often as you need to. (Sample.)
h1 | Dashrath Manjhi cut a road through a hill by hand, a little each day, for 22 years. (Sample.)
p1 | Victory and defeat are first decided in the mind. (Sample.)
g9 | This was not chosen, so it must not appear."""


def auth(c: HTTPAuthorizationCredentials = Depends(HTTPBearer())):
    if c.credentials == "wrong":
        raise HTTPException(401, "Bad token")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/v1/models", dependencies=[Depends(auth)])
def models():
    return {"data": [{"id": "sonnet"}]}


@app.get("/v1/config", dependencies=[Depends(auth)])
def config():
    return {}


@app.post("/v1/run", dependencies=[Depends(auth)])
async def run(request: Request):
    body = await request.json()
    app.state.requests.append(body)
    distress = "TEST-DISTRESS" in body["prompt"]
    return {"result": "", "structured_output": {"verses": ["2.47", "6.5", "99.1"], "others": ["p1", "r3", "u1", "g9", "zz9", "h1", "s16"], "distress": distress}}


@app.post("/v1/stream", dependencies=[Depends(auth)])
async def stream(request: Request):
    body = await request.json()
    app.state.requests.append(body)
    text = ANSWER if "[2.47]" in body["system_prompt"] else "I am glad you told me. (Sample reply from the mock API.)"

    async def events():
        for i in range(0, len(text), 7):
            delta = {"type": "content_block_delta", "delta": {"type": "text_delta", "text": text[i : i + 7]}}
            yield "data: " + json.dumps({"type": "stream_event", "event": delta}) + "\n\n"
            await asyncio.sleep(0.01)
        whole = {"type": "assistant", "message": {"content": [{"type": "text", "text": text}]}}
        yield "data: " + json.dumps(whole) + "\n\n"
        yield "data: " + json.dumps({"type": "result", "is_error": False, "result": text}) + "\n\n"

    return StreamingResponse(events(), media_type="text/event-stream")
