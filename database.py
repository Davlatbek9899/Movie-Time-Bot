import asyncpg
import os
from dotenv import load_dotenv

load_dotenv()

DB_CONFIG = {
    "host": os.getenv("DB_HOST"),
    "port": int(os.getenv("DB_PORT")),
    "database": os.getenv("DB_NAME"),
    "user": os.getenv("DB_USER"),
    "password": os.getenv("DB_PASSWORD"),
}

pool = None


async def init_db():
    global pool
    pool = await asyncpg.create_pool(**DB_CONFIG)


async def close_db():
    global pool
    if pool:
        await pool.close()


async def add_movie(data: dict) -> int:
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            INSERT INTO movies (
                title, year, language, imdb, duration, size_gb,
                quality, genres, description, tagline,
                poster_file_id, main_channel_message_id, has_parts
            ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13)
            RETURNING id
            """,
            data["title"], data["year"], data["language"],
            data["imdb"], data["duration"], data["size_gb"],
            data["quality"], data["genres"], data["description"],
            data["tagline"], data.get("poster_file_id"),
            data.get("main_channel_message_id"), data["has_parts"],
        )
        return row["id"]


async def update_movie_main_message(movie_id: int, message_id: int):
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE movies SET main_channel_message_id=$1 WHERE id=$2",
            message_id, movie_id
        )


async def get_movie(movie_id: int):
    async with pool.acquire() as conn:
        return await conn.fetchrow("SELECT * FROM movies WHERE id=$1", movie_id)


async def get_all_movies():
    async with pool.acquire() as conn:
        return await conn.fetch("SELECT id, title, language, year FROM movies ORDER BY id DESC")


async def increment_views(movie_id: int):
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE movies SET views = views + 1 WHERE id=$1", movie_id
        )


async def add_movie_part(movie_id: int, part_number: int, file_id: str, message_id: int):
    async with pool.acquire() as conn:
        await conn.execute(
            """
            INSERT INTO movie_parts (movie_id, part_number, file_id, db_channel_message_id)
            VALUES ($1,$2,$3,$4)
            """,
            movie_id, part_number, file_id, message_id
        )


async def get_movie_parts(movie_id: int):
    async with pool.acquire() as conn:
        return await conn.fetch(
            "SELECT * FROM movie_parts WHERE movie_id=$1 ORDER BY part_number",
            movie_id
        )


async def add_subtitle(movie_id: int, language: str, db_message_id: int):
    async with pool.acquire() as conn:
        await conn.execute(
            "INSERT INTO subtitles (movie_id, language, db_message_id) VALUES ($1,$2,$3)",
            movie_id, language, db_message_id
        )


async def get_subtitles(movie_id: int):
    async with pool.acquire() as conn:
        return await conn.fetch(
            "SELECT * FROM subtitles WHERE movie_id=$1", movie_id
        )


# ─── SERIALS ──────────────────────────────────────────────

async def add_serial(data: dict) -> int:
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            INSERT INTO serials (
                title, year, language, imdb, quality,
                genres, description, tagline, poster_file_id,
                has_subtitle
            ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10)
            RETURNING id
            """,
            data["title"], data["year"], data["language"],
            data["imdb"], data["quality"], data["genres"],
            data["description"], data["tagline"],
            data.get("poster_file_id"), data.get("has_subtitle", False)
        )
        return row["id"]


async def update_serial_main_message(serial_id: int, message_id: int):
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE serials SET main_channel_message_id=$1 WHERE id=$2",
            message_id, serial_id
        )


async def get_serial(serial_id: int):
    async with pool.acquire() as conn:
        return await conn.fetchrow("SELECT * FROM serials WHERE id=$1", serial_id)


async def get_all_serials():
    async with pool.acquire() as conn:
        return await conn.fetch(
            "SELECT id, title, language, year FROM serials ORDER BY id DESC"
        )


async def increment_serial_views(serial_id: int):
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE serials SET views = views + 1 WHERE id=$1", serial_id
        )


async def add_episode(serial_id: int, episode_number: int, has_parts: bool = False, episode_label: str = "") -> int:
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            INSERT INTO serial_episodes (serial_id, episode_number, has_parts, episode_label)
            VALUES ($1,$2,$3,$4) RETURNING id
            """,
            serial_id, episode_number, has_parts, episode_label
        )
        return row["id"]


async def get_episodes(serial_id: int):
    async with pool.acquire() as conn:
        return await conn.fetch(
            "SELECT * FROM serial_episodes WHERE serial_id=$1 ORDER BY episode_number",
            serial_id
        )


async def get_episode(episode_id: int):
    async with pool.acquire() as conn:
        return await conn.fetchrow(
            "SELECT * FROM serial_episodes WHERE id=$1", episode_id
        )


async def add_episode_part(episode_id: int, part_number: int, file_id: str, db_message_id: int):
    async with pool.acquire() as conn:
        await conn.execute(
            """
            INSERT INTO episode_parts (episode_id, part_number, file_id, db_message_id)
            VALUES ($1,$2,$3,$4)
            """,
            episode_id, part_number, file_id, db_message_id
        )


async def get_episode_parts(episode_id: int):
    async with pool.acquire() as conn:
        return await conn.fetch(
            "SELECT * FROM episode_parts WHERE episode_id=$1 ORDER BY part_number",
            episode_id
        )


async def add_episode_subtitle(episode_id: int, db_message_id: int):
    async with pool.acquire() as conn:
        await conn.execute(
            "INSERT INTO episode_subtitles (episode_id, db_message_id) VALUES ($1,$2)",
            episode_id, db_message_id
        )


async def get_episode_subtitles(episode_id: int):
    async with pool.acquire() as conn:
        return await conn.fetch(
            "SELECT * FROM episode_subtitles WHERE episode_id=$1",
            episode_id
        )
