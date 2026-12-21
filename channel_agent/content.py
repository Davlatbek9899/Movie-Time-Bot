import json
import os

import aiohttp

LIMITS = {"text": 1000, "question": 300, "option": 100, "explanation": 200}

PROMPT = """Sen Movie Time kino kanalining muharririsan. O'zbek tilida (lotin) {n} ta qisqa, qiziqarli
material yoz: post, poll va quiz aralash. Faqat keng ma'lum va aniq faktlar; ishonching komil
bo'lmasa fakt yozma. Film yuklash, ko'rish havolasi va reklama yozma.
Faqat JSON massiv qaytar:
[{{"type":"post","text":"..."}},
 {{"type":"poll","question":"...","options":["..",".."]}},
 {{"type":"quiz","question":"...","options":["..",".."],"correct":0,"explanation":"..."}}]
Quyidagilarni takrorlama: {used}"""


def valid(item):
    """Reject anything Telegram would refuse, and any link or mention."""
    if not isinstance(item, dict):
        return False
    kind = item.get("type")
    strings = []
    if kind == "post":
        strings.append((item.get("text"), LIMITS["text"]))
    elif kind in ("poll", "quiz"):
        options = item.get("options")
        if not isinstance(options, list) or not 2 <= len(options) <= 10:
            return False
        strings.append((item.get("question"), LIMITS["question"]))
        strings += [(o, LIMITS["option"]) for o in options]
        if kind == "quiz":
            c = item.get("correct")
            if type(c) is not int or not 0 <= c < len(options):
                return False
            if item.get("explanation"):
                strings.append((item["explanation"], LIMITS["explanation"]))
    else:
        return False
    for s, limit in strings:
        if not isinstance(s, str) or not s.strip() or len(s) > limit:
            return False
        if any(bad in s.lower() for bad in ("http", "t.me/", "www.", "@")):
            return False
    return True


def parse(reply):
    start, end = reply.find("["), reply.rfind("]")
    if start < 0 or end < start:
        return []
    try:
        data = json.loads(reply[start:end + 1])
    except ValueError:
        return []
    return [i for i in data if valid(i)]


async def generate(n, used):
    """Any OpenAI-compatible provider (Gemini, Groq, Ollama)."""
    url = os.environ["LLM_BASE_URL"].rstrip("/") + "/chat/completions"
    body = {"model": os.environ["LLM_MODEL"], "messages": [
        {"role": "user", "content": PROMPT.format(n=n, used="; ".join(used) or "-")}]}
    headers = {"Authorization": "Bearer " + os.environ.get("LLM_API_KEY", "")}
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=90)) as s:
        async with s.post(url, json=body, headers=headers) as r:
            r.raise_for_status()
            data = await r.json()
    return parse(data["choices"][0]["message"]["content"])
