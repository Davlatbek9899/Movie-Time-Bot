"""Drafts built from TMDB data. Nothing is downloaded: Telegram fetches images by URL,
trailers are links to the official YouTube upload. Facts come from TMDB, not from an LLM."""
import os
import random

import aiohttp

API = "https://api.themoviedb.org/3"
IMG = "https://image.tmdb.org/t/p/w780"
NONE = "Xech biri ❌"
# official YouTube uploads only; the short kinds play like shorts
KINDS = {"Trailer": "rasmiy treyler", "Teaser": "qisqa tizer", "Clip": "filmdan lavha",
         "Behind the Scenes": "sahna ortida", "Featurette": "film haqida"}
MIN_VOTES = 5000  # only widely seen movies


async def _get(session, path, **params):
    async with session.get(API + path, params=params) as r:
        r.raise_for_status()
        return await r.json()


def _year(m):
    return (m.get("release_date") or "")[:4]


def _name(m):
    return f"{m['title'][:80]} ({_year(m)})"


def usable(movies):
    return [m for m in movies if not m.get("adult") and m.get("poster_path")
            and _year(m) and m.get("vote_count", 0) >= MIN_VOTES]


async def trailer(s, pool, used):
    for m in pool:
        key = f"trailer:{m['id']}"
        if key in used:
            continue
        videos = (await _get(s, f"/movie/{m['id']}/videos"))["results"]
        found = [v for v in videos if v.get("site") == "YouTube" and v.get("official")
                 and v.get("type") in KINDS]
        if found:
            v = random.choice(found)
            text = (f"🎬 {_name(m)}: {KINDS[v['type']]}\n⭐ TMDB: {m['vote_average']:.1f}/10\n"
                    f"Ko'rganmisiz? 👇\n\nManba: TMDB")
            return {"type": "trailer", "key": key, "text": text,
                    "url": f"https://youtu.be/{v['key']}"}


async def frame(s, pool, used):
    """Guess the movie from a still that has no text on it."""
    for m in pool:
        key = f"frame:{m['id']}"
        if key in used:
            continue
        images = (await _get(s, f"/movie/{m['id']}/images", include_image_language="null"))
        stills = images.get("backdrops", [])[:8]
        wrong = [_name(x) for x in pool if x["id"] != m["id"]]
        if not stills or len(wrong) < 3:
            continue
        options = random.sample(wrong, 3) + [_name(m)]
        random.shuffle(options)
        return {"type": "frame", "key": key, "photo": IMG + random.choice(stills)["file_path"],
                "question": "🖼 Bu kadr qaysi filmdan?", "options": options,
                "correct": options.index(_name(m))}


def versus(pool, used):
    picks = []
    for m in pool:
        if f"versus:{m['id']}" not in used:
            picks.append(m)
        if len(picks) == 3:
            return {"type": "versus", "key": f"versus:{picks[0]['id']}",
                    "photos": [IMG + p["poster_path"] for p in picks],
                    "question": "Qaysi birini ko'ramiz? 👀",
                    "options": [_name(p) for p in picks] + [NONE]}


async def generate(used):
    headers = {"Authorization": "Bearer " + os.environ["TMDB_TOKEN"]}
    async with aiohttp.ClientSession(headers=headers,
                                     timeout=aiohttp.ClientTimeout(total=30)) as s:
        # the most voted movies of all time, plus the most voted recent ones
        queries = [{"page": p} for p in random.sample(range(1, 11), 3)]
        queries += [{"page": p, "primary_release_date.gte": "2015-01-01"}
                    for p in random.sample(range(1, 6), 2)]
        movies = []
        for q in queries:
            movies += (await _get(s, "/discover/movie", sort_by="vote_count.desc",
                                  include_adult="false", **q))["results"]
        pool = list({m["id"]: m for m in usable(movies)}.values())
        random.shuffle(pool)
        items = []
        rest = pool
        for build in (trailer, frame):
            item = await build(s, rest, used)
            if item:
                items.append(item)
                # a movie appears in only one draft of a batch
                taken = int(item["key"].split(":")[1])
                rest = [m for m in rest if m["id"] != taken]
        items.append(versus(rest, used))
    return [i for i in items if i]
