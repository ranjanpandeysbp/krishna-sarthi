"""Check the connection to your API:  python -m app.check"""
import asyncio
import json
import sys

from .client import ChatAPI, ChatAPIError
from .config import get_settings
from .guide import answer


async def main() -> int:
    s = get_settings()
    api = ChatAPI(s)
    print("API:", s.chat_api_base_url)
    try:
        for path in ("/health", "/v1/models", "/v1/config"):
            print(f"\nGET {path}\n ", json.dumps(await api.get(path), ensure_ascii=False)[:600])
        print("\nAsking a real question (/v1/run, then /v1/stream)...\n")
        async for e in answer(api, [{"role": "user", "text": "How do I stop worrying about results?"}]):
            if e["type"] == "text":
                print(e["text"], end="", flush=True)
            elif e["type"] != "done":
                print(f"\n[{e['type']}] {e.get('ids') or e.get('id') or ''}")
        print("\n\nEverything works.")
        return 0
    except ChatAPIError as e:
        print("\nFAILED:", e)
        if e.status in (401, 403):
            print("Check CHAT_API_TOKEN in .env.")
        return 1
    finally:
        await api.close()


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
