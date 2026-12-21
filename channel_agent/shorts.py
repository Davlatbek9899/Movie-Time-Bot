"""Popular movie shorts via the official YouTube Data API. Only links are posted."""
import os
import random
import re
from datetime import datetime, timedelta, timezone

import aiohttp

API = "https://www.googleapis.com/youtube/v3"
QUERIES = ["movie facts shorts", "movie behind the scenes shorts", "actor interview funny movie shorts",
           "movie mistakes you missed shorts", "how this movie scene was filmed shorts",
           "movie easter eggs shorts"]
MIN_VIEWS = 1_000_000
MAX_SECONDS = 180  # YouTube Shorts limit


def seconds(iso):
    m = re.fullmatch(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", iso or "")
    if not m:
        return 0
    h, mi, s = (int(x or 0) for x in m.groups())
    return h * 3600 + mi * 60 + s


def pick(videos, used, n):
    out = []
    random.shuffle(videos)
    for v in videos:
        url = f"https://youtube.com/shorts/{v['id']}"
        key = "video:" + url
        if (key in used or not 0 < seconds(v["contentDetails"].get("duration")) <= MAX_SECONDS
                or int(v["statistics"].get("viewCount", 0)) < MIN_VIEWS):
            continue
        title = re.sub(r"(https?://\S+|#\S+|@\S+)", "", v["snippet"]["title"]).strip()[:150]
        text = f"🍿 {title or 'Kino olamidan'}\n\n🎥 Muallif: {v['snippet']['channelTitle']}"
        out.append({"type": "trailer", "key": key, "url": url, "text": text})
        if len(out) == n:
            break
    return out


async def _get(session, path, **params):
    async with session.get(API + path, params=params) as r:
        r.raise_for_status()
        return await r.json()


async def generate(used, n=3):
    # key goes in a header so it never shows up in a logged URL
    headers = {"X-Goog-Api-Key": os.environ["YOUTUBE_API_KEY"]}
    since = datetime.now(timezone.utc) - timedelta(days=730)
    async with aiohttp.ClientSession(headers=headers,
                                     timeout=aiohttp.ClientTimeout(total=30)) as s:
        found = await _get(s, "/search", part="id", q=random.choice(QUERIES), type="video",
                           videoDuration="short", videoEmbeddable="true", safeSearch="strict",
                           order="viewCount", publishedAfter=f"{since:%Y-%m-%dT00:00:00Z}",
                           maxResults=50)
        ids = ",".join(i["id"]["videoId"] for i in found.get("items", []))
        if not ids:
            return []
        videos = await _get(s, "/videos", part="snippet,contentDetails,statistics", id=ids)
    return pick(videos.get("items", []), used, n)
