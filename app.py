
import os
import json
import hmac
import hashlib
import time
import asyncio
from urllib.parse import parse_qsl
from contextlib import asynccontextmanager

import psycopg
from psycopg.rows import dict_row

from fastapi import FastAPI, HTTPException, Request, UploadFile, File, Form
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from aiogram import Bot, Dispatcher
from aiogram.filters import CommandStart
from aiogram.types import Message, WebAppInfo, KeyboardButton, ReplyKeyboardMarkup
from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))
SELLER_USERNAME = os.getenv("SELLER_USERNAME", "").strip().lstrip("@")
WEBAPP_URL = os.getenv("WEBAPP_URL", "").strip().rstrip("/")
DATABASE_URL = os.getenv("DATABASE_URL", "").strip()

MAX_PHOTO_BYTES = 5 * 1024 * 1024

if not BOT_TOKEN:
    raise RuntimeError("Укажи BOT_TOKEN в переменных окружения.")
if not ADMIN_ID:
    raise RuntimeError("Укажи ADMIN_ID в переменных окружения.")
if not WEBAPP_URL.startswith("https://"):
    raise RuntimeError("WEBAPP_URL должен быть HTTPS-адресом.")
if not DATABASE_URL:
    raise RuntimeError("Укажи DATABASE_URL в переменных окружения Render.")

def db():
    return psycopg.connect(DATABASE_URL, row_factory=dict_row)

def init_db():
    with db() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS products (
                id BIGSERIAL PRIMARY KEY,
                title TEXT NOT NULL,
                description TEXT NOT NULL,
                image_content BYTEA NOT NULL,
                image_content_type TEXT NOT NULL,
                created_at BIGINT NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS reviews (
                id BIGSERIAL PRIMARY KEY,
                user_id BIGINT NOT NULL,
                username TEXT,
                display_name TEXT NOT NULL,
                text TEXT NOT NULL,
                created_at BIGINT NOT NULL
            )
        """)

def validate_init_data(init_data: str):
    if not init_data:
        raise HTTPException(401, "Открой магазин через Telegram.")

    try:
        pairs = dict(parse_qsl(init_data, keep_blank_values=True))
        received_hash = pairs.pop("hash", None)

        if not received_hash:
            raise ValueError("hash missing")

        data_check_string = "\n".join(
            f"{key}={value}" for key, value in sorted(pairs.items())
        )

        secret_key = hmac.new(
            b"WebAppData",
            BOT_TOKEN.encode(),
            hashlib.sha256
        ).digest()

        calculated = hmac.new(
            secret_key,
            data_check_string.encode(),
            hashlib.sha256
        ).hexdigest()

        if not hmac.compare_digest(calculated, received_hash):
            raise ValueError("invalid signature")

        auth_date = int(pairs.get("auth_date", "0"))
        if time.time() - auth_date > 86400:
            raise ValueError("expired init data")

        user = json.loads(pairs.get("user", "{}"))
        if not user.get("id"):
            raise ValueError("user missing")

        return user

    except Exception:
        raise HTTPException(
            401,
            "Не удалось проверить Telegram-пользователя. Открой Mini App заново."
        )

def current_user(request: Request):
    return validate_init_data(
        request.headers.get("X-Telegram-Init-Data", "")
    )

def require_admin(request: Request):
    user = current_user(request)
    if int(user["id"]) != ADMIN_ID:
        raise HTTPException(403, "Эта функция доступна только администратору.")
    return user

bot = Bot(BOT_TOKEN)
dp = Dispatcher()

@dp.message(CommandStart())
async def start(message: Message):
    keyboard = ReplyKeyboardMarkup(
        keyboard=[[
            KeyboardButton(
                text="Открыть магазин",
                web_app=WebAppInfo(url=WEBAPP_URL)
            )
        ]],
        resize_keyboard=True
    )
    await message.answer(
        "Добро пожаловать! Нажми кнопку ниже, чтобы открыть магазин.",
        reply_markup=keyboard
    )

class ReviewIn(BaseModel):
    text: str

@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    polling_task = asyncio.create_task(dp.start_polling(bot))
    yield
    await dp.stop_polling()
    polling_task.cancel()
    try:
        await polling_task
    except asyncio.CancelledError:
        pass
    await bot.session.close()

app = FastAPI(title="Pedro Telegram Shop", lifespan=lifespan)
app.mount("/static", StaticFiles(directory="static"), name="static")

@app.get("/")
async def home():
    return FileResponse("static/index.html")

@app.get("/health")
async def health():
    return {"ok": True}

@app.get("/api/config")
async def config():
    return {"seller_username": SELLER_USERNAME}

@app.get("/api/products")
async def products():
    with db() as conn:
        rows = conn.execute("""
            SELECT id, title, description,
                   '/api/products/' || id || '/image' AS image,
                   created_at
            FROM products
            ORDER BY id DESC
        """).fetchall()
    return rows

@app.get("/api/products/{product_id}/image")
async def product_image(product_id: int):
    with db() as conn:
        row = conn.execute("""
            SELECT image_content, image_content_type
            FROM products
            WHERE id = %s
        """, (product_id,)).fetchone()

    if not row:
        raise HTTPException(404, "Фото не найдено.")

    return Response(
        content=bytes(row["image_content"]),
        media_type=row["image_content_type"],
        headers={"Cache-Control": "public, max-age=3600"}
    )

@app.post("/api/products")
async def add_product(
    request: Request,
    title: str = Form(...),
    description: str = Form(...),
    photo: UploadFile = File(...)
):
    require_admin(request)

    title = title.strip()
    description = description.strip()

    if not title or not description:
        raise HTTPException(400, "Заполни название и описание.")

    if photo.content_type not in (
        "image/jpeg", "image/png", "image/webp"
    ):
        raise HTTPException(400, "Можно загрузить JPG, PNG или WEBP.")

    content = await photo.read()

    if not content or len(content) > MAX_PHOTO_BYTES:
        raise HTTPException(400, "Фото должно быть не больше 5 МБ.")

    with db() as conn:
        row = conn.execute("""
            INSERT INTO products (
                title, description, image_content,
                image_content_type, created_at
            )
            VALUES (%s, %s, %s, %s, %s)
            RETURNING id
        """, (
            title,
            description,
            content,
            photo.content_type,
            int(time.time())
        )).fetchone()

    return {"ok": True, "id": row["id"]}

@app.delete("/api/products/{product_id}")
async def delete_product(product_id: int, request: Request):
    require_admin(request)

    with db() as conn:
        row = conn.execute("""
            DELETE FROM products
            WHERE id = %s
            RETURNING id
        """, (product_id,)).fetchone()

    if not row:
        raise HTTPException(404, "Товар не найден.")

    return {"ok": True}

@app.get("/api/reviews")
async def reviews():
    with db() as conn:
        rows = conn.execute("""
            SELECT id, user_id, username, display_name, text, created_at
            FROM reviews
            ORDER BY id DESC
        """).fetchall()
    return rows

@app.post("/api/reviews")
async def add_review(data: ReviewIn, request: Request):
    user = current_user(request)
    text = data.text.strip()

    if len(text) < 3 or len(text) > 1000:
        raise HTTPException(
            400,
            "Отзыв должен содержать от 3 до 1000 символов."
        )

    display = " ".join(
        x for x in [
            user.get("first_name", ""),
            user.get("last_name", "")
        ] if x
    ) or "Покупатель"

    with db() as conn:
        row = conn.execute("""
            INSERT INTO reviews (
                user_id, username, display_name, text, created_at
            )
            VALUES (%s, %s, %s, %s, %s)
            RETURNING id
        """, (
            int(user["id"]),
            user.get("username"),
            display,
            text,
            int(time.time())
        )).fetchone()

    return {"ok": True, "id": row["id"]}

@app.delete("/api/reviews/{review_id}")
async def delete_review(review_id: int, request: Request):
    require_admin(request)

    with db() as conn:
        row = conn.execute("""
            DELETE FROM reviews
            WHERE id = %s
            RETURNING id
        """, (review_id,)).fetchone()

    if not row:
        raise HTTPException(404, "Отзыв не найден.")

    return {"ok": True}

@app.get("/api/admin-check")
async def admin_check(request: Request):
    user = current_user(request)
    return {"admin": int(user["id"]) == ADMIN_ID}

