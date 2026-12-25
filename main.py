"""
Сервер для Telegram Mini App «NFT Cases»: FastAPI + aiogram 3 + aiosqlite.

Что делает:
  • POST /api/create-invoice  — создаёт счёт на оплату Telegram Stars (валюта XTR), курс 1 к 1
  • aiogram принимает платёж (pre_checkout + successful_payment) и записывает его в casino.db
  • POST /api/me              — баланс пополнений игрока из базы
  • POST /api/withdraw        — сохраняет заявку на вывод NFT и присылает вам уведомление в Telegram
  • GET  /                    — отдаёт index.html (можно хостить фронтенд прямо здесь)

Настройки берутся из переменных окружения (см. ИНСТРУКЦИЯ.txt) или впишите значения ниже.
Запуск:  uvicorn main:app --host 0.0.0.0 --port 8000
"""
import asyncio
import hashlib
import hmac
import json
import logging
import os
import secrets
import time
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import parse_qsl

import aiosqlite
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.types import (InlineKeyboardButton, InlineKeyboardMarkup, LabeledPrice, Message,
                           PreCheckoutQuery, WebAppInfo)
from fastapi import FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

# ───────────────────────── НАСТРОЙКИ ─────────────────────────
BOT_TOKEN = os.getenv("BOT_TOKEN", "ВСТАВЬТЕ_ТОКЕН_БОТА")            # токен от @BotFather
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))                           # ваш Telegram ID (узнать у @userinfobot)
def app_url() -> str:
    """Ссылка на приложение для кнопки /start: APP_URL, иначе адрес Render/Railway (подставляются автоматически)."""
    url = os.getenv("APP_URL") or os.getenv("RENDER_EXTERNAL_URL") or ""
    if not url and os.getenv("RAILWAY_PUBLIC_DOMAIN"):
        url = "https://" + os.environ["RAILWAY_PUBLIC_DOMAIN"]
    return url.strip().rstrip("/")


ALLOWED_ORIGINS = [o.strip() for o in os.getenv("ALLOWED_ORIGINS", "*").split(",") if o.strip()]   # напр. https://my-casino.netlify.app
DB_PATH = os.getenv("DB_PATH", "casino.db")
DEPOSIT_MIN, DEPOSIT_MAX = 50, 10_000
INITDATA_MAX_AGE = 24 * 3600                                         # initData старше суток не принимаем

# Каталог подарков: id папки → (название, цена в ⭐). Должен совпадать с index.html.
ITEMS = {
    "StarNotepad": ("Star Notepad", 402),
    "EternalCandle": ("Eternal Candle", 402),
    "HolidayDrink": ("Holiday Drink", 402),
    "WinterWreath": ("Winter Wreath", 402),
    "MoneyPot": ("Money Pot", 402),
    "JackInTheBox": ("Jack-in-the-Box", 402),
    "TimelessBook": ("Timeless Book", 402),
    "BigYear": ("Big Year", 402),
    "SpicedWine": ("Spiced Wine", 402),
    "TamaGadget": ("Tama Gadget", 402),
    "EasterEgg": ("Easter Egg", 402),
    "HypnoLollipop": ("Hypno Lollipop", 402),
    "PartySparkler": ("Party Sparkler", 402),
    "HomemadeCake": ("Homemade Cake", 402),
    "VictoryMedal": ("Victory Medal", 402),
    "GingerCookie": ("Ginger Cookie", 402),
    "StellarRocket": ("Stellar Rocket", 402),
    "LunarSnake": ("Lunar Snake", 402),
    "HappyBrownie": ("Happy Brownie", 402),
    "WhipCupcake": ("Whip Cupcake", 402),
    "FreshSocks": ("Fresh Socks", 402),
    "SnakeBox": ("Snake Box", 402),
    "CloverPin": ("Clover Pin", 402),
    "B-DayCandle": ("B-Day Candle", 402),
    "PetSnake": ("Pet Snake", 402),
    "CookieHeart": ("Cookie Heart", 402),
    "JesterHat": ("Jester Hat", 402),
    "SurgeBoard": ("Surge Board", 449),
    "BowTie": ("Bow Tie", 460),
    "HexPot": ("Hex Pot", 460),
    "RestlessJar": ("Restless Jar", 460),
    "FaithAmulet": ("Faith Amulet", 460),
    "SpringBasket": ("Spring Basket", 460),
    "PrettyPosy": ("Pretty Posy", 460),
    "DeskCalendar": ("Desk Calendar", 460),
    "MoodPack": ("Mood Pack", 460),
    "MousseCake": ("Mousse Cake", 460),
    "InputKey": ("Input Key", 517),
    "WitchHat": ("Witch Hat", 570),
    "SnowGlobe": ("Snow Globe", 575),
    "SantaHat": ("Santa Hat", 575),
    "MoonPendant": ("Moon Pendant", 575),
    "LushBouquet": ("Lush Bouquet", 575),
    "SpyAgaric": ("Spy Agaric", 575),
    "LightSword": ("Light Sword", 575),
    "JingleBells": ("Jingle Bells", 648),
    "SnowMittens": ("Snow Mittens", 684),
    "JoyfulBundle": ("Joyful Bundle", 690),
    "JellyBunny": ("Jelly Bunny", 721),
    "HangingStar": ("Hanging Star", 805),
    "FinePen": ("Fine Pen", 805),
    "JollyChimp": ("Jolly Chimp", 805),
    "TopHat": ("Top Hat", 863),
    "BerryBox": ("Berry Box", 863),
    "SleighBell": ("Sleigh Bell", 863),
    "EvilEye": ("Evil Eye", 863),
    "BunnyMuffin": ("Bunny Muffin", 920),
    "SakuraFlower": ("Sakura Flower", 937),
    "CrystalBall": ("Crystal Ball", 1036),
    "UFCStrike": ("UFC Strike", 1037),
    "FlyingBroom": ("Flying Broom", 1081),
    "LoveCandle": ("Love Candle", 1093),
    "HeartLocket": ("Heart Locket", 1122),
    "SkullFlower": ("Skull Flower", 1139),
    "ValentineBox": ("Valentine Box", 1151),
    "IonicDryer": ("Ionic Dryer", 1151),
    "MadPumpkin": ("Mad Pumpkin", 1151),
    "SnoopCigar": ("Snoop Cigar", 1151),
    "RecordPlayer": ("Record Player", 1208),
    "LovePotion": ("Love Potion", 1324),
    "TrappedHeart": ("Trapped Heart", 1439),
    "SkyStilettos": ("Sky Stilettos", 1553),
    "BlingBinky": ("Bling Binky", 1956),
    "CupidCharm": ("Cupid Charm", 2071),
    "KhabibsPapakha": ("Khabib’s Papakha", 2300),
    "RareBird": ("Rare Bird", 2531),
    "ToyBear": ("Toy Bear", 2761),
    "EternalRose": ("Eternal Rose", 2819),
    "ElectricSkull": ("Electric Skull", 2826),
    "DiamondRing": ("Diamond Ring", 2876),
    "NekoHelmet": ("Neko Helmet", 3049),
    "SignetRing": ("Signet Ring", 3221),
    "GenieLamp": ("Genie Lamp", 3451),
    "SharpTongue": ("Sharp Tongue", 3797),
    "BondedRing": ("Bonded Ring", 3911),
    "VintageCigar": ("Vintage Cigar", 3912),
    "VoodooDoll": ("Voodoo Doll", 3970),
    "SwissWatch": ("Swiss Watch", 4544),
    "KissedFrog": ("Kissed Frog", 4688),
    "GemSignet": ("Gem Signet", 5436),
    "MagicPotion": ("Magic Potion", 5459),
    "LowRider": ("Low Rider", 6040),
    "PerfumeBottle": ("Perfume Bottle", 6236),
    "MiniOscar": ("Mini Oscar", 6328),
    "IonGem": ("Ion Gem", 6385),
    "ArtisanBrick": ("Artisan Brick", 7019),
    "HoarseHorse": ("Hoarse Horse", 8884),
    "MightyArm": ("Mighty Arm", 9779),
    "AstralShard": ("Astral Shard", 10067),
    "NailBracelet": ("Nail Bracelet", 11389),
    "LootBag": ("Loot Bag", 11447),
    "WestsideSign": ("Westside Sign", 12080),
    "HeroicHelmet": ("Heroic Helmet", 14387),
    "DurovsGlasses": ("Durov’s Glasses", 15532),
    "PreciousPeach": ("Precious Peach", 20430),
    "ScaredCat": ("Scared Cat", 20708),
    "DurovsCap": ("Durov’s Cap", 34357),
    "ResistanceDog": ("Resistance Dog", 37417),
}

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("casino")
TOKEN_OK = ":" in BOT_TOKEN and not BOT_TOKEN.startswith("ВСТАВЬТЕ")
bot = Bot(BOT_TOKEN if TOKEN_OK else "0:placeholder")
dp = Dispatcher()
db: aiosqlite.Connection | None = None


# ───────────────────────── База данных ─────────────────────────
SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
  user_id INTEGER PRIMARY KEY,
  username TEXT, first_name TEXT,
  balance INTEGER NOT NULL DEFAULT 0,
  inventory TEXT NOT NULL DEFAULT '[]',
  withdrawals TEXT NOT NULL DEFAULT '[]',
  last_free_claim INTEGER NOT NULL DEFAULT 0,
  credits INTEGER NOT NULL DEFAULT 0,      -- сколько звёзд сервер начислил игроку за всё время (оплаты Stars и /give)
  extra TEXT NOT NULL DEFAULT '{}',        -- история Crash, статистика, незавершённая игра в Мины и т. п.
  created INTEGER, updated_at INTEGER);
CREATE TABLE IF NOT EXISTS payments(
  charge_id TEXT PRIMARY KEY, user_id INTEGER NOT NULL, amount INTEGER NOT NULL, ts INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS withdrawals(
  id INTEGER PRIMARY KEY AUTOINCREMENT, req_id INTEGER, user_id INTEGER NOT NULL, username TEXT,
  item_id TEXT NOT NULL, item_name TEXT, price INTEGER, status TEXT NOT NULL DEFAULT 'new', ts INTEGER NOT NULL);
"""


async def migrate_legacy():
    """Старая версия хранила игроков в таблице users(id, …). Переименовываем её, чтобы создать новую схему."""
    async with db.execute("PRAGMA table_info(users)") as c:
        cols = {r[1] for r in await c.fetchall()}
    if cols and "user_id" not in cols:
        await db.execute("ALTER TABLE users RENAME TO users_legacy")
        await db.commit()
        log.warning("Старая таблица users переименована в users_legacy (балансы начинаются с нуля)")


async def upsert_user(u: dict):
    now = int(time.time())
    await db.execute(
        "INSERT INTO users(user_id, username, first_name, created, updated_at) VALUES(?,?,?,?,?) "
        "ON CONFLICT(user_id) DO UPDATE SET username=excluded.username, first_name=excluded.first_name",
        (u["id"], u.get("username"), u.get("first_name"), now, now))
    await db.commit()


async def credit_user(user_id: int, amount: int):
    """Атомарно прибавляет звёзды к balance (и к счётчику credits), создавая игрока при необходимости. Коммит делает вызывающий."""
    now = int(time.time())
    await db.execute(
        "INSERT INTO users(user_id, balance, credits, created, updated_at) VALUES(?,?,?,?,?) "
        "ON CONFLICT(user_id) DO UPDATE SET balance=balance+excluded.balance, credits=credits+excluded.credits, updated_at=excluded.updated_at",
        (user_id, amount, amount, now, now))


# ───────────────────────── Проверка initData Telegram ─────────────────────────
def check_init_data(init_data: str) -> dict:
    """Проверяет подпись Telegram Mini App и возвращает данные пользователя."""
    try:
        data = dict(parse_qsl(init_data, strict_parsing=True))
        got_hash = data.pop("hash")
        check = "\n".join(f"{k}={v}" for k, v in sorted(data.items()))
        secret = hmac.new(b"WebAppData", BOT_TOKEN.encode(), hashlib.sha256).digest()
        calc = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(calc, got_hash):
            raise ValueError("bad hash")
        if time.time() - int(data.get("auth_date", "0")) > INITDATA_MAX_AGE:
            raise ValueError("expired")
        user = json.loads(data["user"])
        if not isinstance(user.get("id"), int):
            raise ValueError("no user")
        return user
    except Exception:
        raise HTTPException(401, "Откройте приложение внутри Telegram (неверный initData)")


# ───────────────────────── Бот: платежи Stars ─────────────────────────
@dp.message(CommandStart())
async def on_start(m: Message):
    url = app_url()
    if url.startswith("https://"):
        kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="🎁 Открыть игру", web_app=WebAppInfo(url=url))]])
        await m.answer("👋 Добро пожаловать!\nОткрывайте кейсы с NFT-подарками, играйте в Crash и Мины. Нажмите кнопку ниже, чтобы начать.", reply_markup=kb)
    else:
        log.warning("Для кнопки /start нужен https-адрес: задайте APP_URL или RENDER_EXTERNAL_URL")
        await m.answer("👋 Добро пожаловать! Приложение скоро будет доступно.")


BONUS_MAX = 1_000_000


@dp.message(Command("give"))
async def on_give(m: Message, command: CommandObject):
    """/give <user_id> <amount> — начислить бонусные звёзды. Работает только для ADMIN_ID, остальным не отвечает."""
    if not ADMIN_ID or m.from_user.id != ADMIN_ID:
        return
    try:
        uid_s, amount_s = (command.args or "").split()
        uid, amount = int(uid_s), int(amount_s)
        if uid <= 0 or not 0 < amount <= BONUS_MAX:
            raise ValueError
    except ValueError:
        return await m.answer(f"Формат: /give <user_id> <amount>\nНапример: /give 5207677625 5000 (сумма от 1 до {BONUS_MAX})")
    await credit_user(uid, amount)          # звёзды сразу попадают в users.balance
    await db.commit()
    log.info("Бонус: user=%s amount=%s", uid, amount)
    await m.answer(f"✅ Начислено {amount} ⭐ пользователю {uid}")


@dp.pre_checkout_query()
async def on_pre_checkout(q: PreCheckoutQuery):
    ok = False
    try:
        kind, uid, amount, _ = q.invoice_payload.split(":")
        ok = (kind == "topup" and int(uid) == q.from_user.id and q.currency == "XTR"
              and int(amount) == q.total_amount and DEPOSIT_MIN <= q.total_amount <= DEPOSIT_MAX)
    except Exception:
        pass
    await q.answer(ok=ok, error_message=None if ok else "Платёж отклонён: неверные данные счёта")


@dp.message(F.successful_payment)
async def on_paid(m: Message):
    p = m.successful_payment
    uid, amount = m.from_user.id, p.total_amount            # 1 Star = 1 ⭐ на баланс
    await upsert_user({"id": uid, "username": m.from_user.username, "first_name": m.from_user.first_name})
    try:
        await db.execute("INSERT INTO payments(charge_id, user_id, amount, ts) VALUES(?,?,?,?)",
                         (p.telegram_payment_charge_id, uid, amount, int(time.time())))
    except aiosqlite.IntegrityError:
        return                                               # этот платёж уже записан
    await credit_user(uid, amount)                           # +звёзды к balance в users
    await db.commit()
    log.info("Платёж: user=%s amount=%s charge=%s", uid, amount, p.telegram_payment_charge_id)
    await m.answer(f"✅ Баланс пополнен на {amount} ⭐")
    if ADMIN_ID:
        try:
            await bot.send_message(ADMIN_ID, f"💰 Пополнение: {amount} ⭐ от @{m.from_user.username or m.from_user.id} (ID: {uid})")
        except Exception:
            pass


# ───────────────────────── API ─────────────────────────
class InvoiceIn(BaseModel):
    amount: int = Field(ge=DEPOSIT_MIN, le=DEPOSIT_MAX)
    initData: str


EXTRA_KEYS = {"hist", "hold", "reqSeq", "stats", "mines"}


class SyncIn(BaseModel):
    balance: int = Field(ge=0, le=10**9)
    inventory: list[dict] = Field(default_factory=list, max_length=5000)
    withdrawals: list[dict] = Field(default_factory=list, max_length=5000)
    last_free_claim: int = Field(default=0, ge=0)
    extra: dict = Field(default_factory=dict)
    seen: int = Field(default=0, ge=0)


class MeIn(BaseModel):
    initData: str


class WithdrawIn(BaseModel):
    reqId: int = Field(ge=0, le=10**9)
    itemId: str
    initData: str
    text: str | None = None      # игнорируется: сообщение собирается на сервере


@asynccontextmanager
async def lifespan(app: FastAPI):
    global db
    db = await aiosqlite.connect(DB_PATH)
    await migrate_legacy()
    await db.executescript(SCHEMA)
    await db.commit()
    task = None
    if os.getenv("DISABLE_POLLING"):
        log.info("Бот отключён переменной DISABLE_POLLING")
    elif not TOKEN_OK:
        log.warning("BOT_TOKEN не задан — бот не запущен, платежи работать не будут")
    else:
        async def poll():
            try:
                await dp.start_polling(bot, handle_signals=False, allowed_updates=["message", "pre_checkout_query"])
            except Exception:
                log.exception("Бот остановился")
        task = asyncio.create_task(poll())
    yield
    if task:
        task.cancel()
    await bot.session.close()
    await db.close()


app = FastAPI(title="NFT Cases", lifespan=lifespan)
@app.middleware("http")
async def no_store(request, call_next):
    resp = await call_next(request)
    resp.headers["Cache-Control"] = "no-store, max-age=0"      # Telegram и браузеры не кэшируют ни страницу, ни ответы API
    return resp


app.add_middleware(CORSMiddleware, allow_origins=ALLOWED_ORIGINS, allow_methods=["*"], allow_headers=["*"])


@app.get("/api/health")
async def health():
    return {"ok": True}


@app.post("/api/create-invoice")
async def create_invoice(body: InvoiceIn):
    user = check_init_data(body.initData)
    await upsert_user(user)
    try:
        link = await bot.create_invoice_link(
            title="Пополнение баланса", description=f"{body.amount} ⭐ на игровой баланс",
            payload=f"topup:{user['id']}:{body.amount}:{secrets.token_hex(4)}",
            provider_token="", currency="XTR",
            prices=[LabeledPrice(label="Пополнение", amount=body.amount)])
    except Exception:
        log.exception("create_invoice_link")
        raise HTTPException(502, "Не удалось создать счёт")
    return {"invoice_link": link}


def _loads(raw, default):
    try:
        v = json.loads(raw)
        return v if isinstance(v, type(default)) else default
    except Exception:
        return default


@app.get("/api/user")
async def get_user(x_init_data: str = Header(default="")):
    """Актуальный профиль игрока с сервера. Новому игроку создаётся запись с балансом 0."""
    user = check_init_data(x_init_data)
    await upsert_user(user)
    async with db.execute("SELECT balance, inventory, withdrawals, last_free_claim, credits, extra FROM users WHERE user_id=?", (user["id"],)) as c:
        r = await c.fetchone()
    return {"balance": r[0], "inventory": _loads(r[1], []), "withdrawals": _loads(r[2], []),
            "last_free_claim": r[3], "credits": r[4], "extra": _loads(r[5], {})}


@app.post("/api/sync")
async def sync(body: SyncIn, x_init_data: str = Header(default="")):
    """Перезаписывает профиль игрока. Зачисления, пришедшие на сервер после последней загрузки клиента (оплата, /give),
    не теряются: к присланному балансу добавляется (credits − seen)."""
    user = check_init_data(x_init_data)
    await upsert_user(user)
    inv = [{k: it[k] for k in ("uid", "id", "status", "req") if k in it} for it in body.inventory
           if isinstance(it, dict) and it.get("id") in ITEMS and isinstance(it.get("uid"), str)]
    wd = [w for w in body.withdrawals if isinstance(w, dict)]
    extra = {k: v for k, v in body.extra.items() if k in EXTRA_KEYS}
    inv_s, wd_s, ex_s = json.dumps(inv, ensure_ascii=False), json.dumps(wd, ensure_ascii=False), json.dumps(extra, ensure_ascii=False)
    if len(inv_s) + len(wd_s) + len(ex_s) > 1_500_000:
        raise HTTPException(413, "Слишком большой профиль")
    now = int(time.time())
    # одна атомарная команда: новый баланс = присланный + непросмотренные клиентом зачисления
    async with db.execute(
        "UPDATE users SET balance = ? + MAX(0, credits - MIN(?, credits)), inventory=?, withdrawals=?, "
        "last_free_claim = MAX(last_free_claim, MIN(?, ?)), extra=?, updated_at=? WHERE user_id=? RETURNING balance, credits",
        (body.balance, body.seen, inv_s, wd_s, body.last_free_claim, now + 60, ex_s, now, user["id"])) as c:
        r = await c.fetchone()
    await db.commit()
    return {"balance": r[0], "credits": r[1]}


@app.post("/api/me")
async def me(body: MeIn):
    user = check_init_data(body.initData)
    await upsert_user(user)
    async with db.execute("SELECT balance FROM users WHERE user_id=?", (user["id"],)) as c:
        row = await c.fetchone()
    return {"id": user["id"], "balance": row[0] if row else 0}


@app.post("/api/withdraw")
async def withdraw(body: WithdrawIn):
    user = check_init_data(body.initData)
    if body.itemId not in ITEMS:
        raise HTTPException(400, "Неизвестный подарок")
    await upsert_user(user)
    name, price = ITEMS[body.itemId]
    cur = await db.execute(
        "INSERT INTO withdrawals(req_id, user_id, username, item_id, item_name, price, ts) VALUES(?,?,?,?,?,?,?)",
        (body.reqId, user["id"], user.get("username"), body.itemId, name, price, int(time.time())))
    await db.commit()
    who = f"@{user['username']}" if user.get("username") else user.get("first_name", "без username")
    async with db.execute("SELECT credits, balance FROM users WHERE user_id=?", (user["id"],)) as c:
        credits, balance = (await c.fetchone()) or (0, 0)
    text = (f"🚨 Новая заявка на вывод #{body.reqId}! Игрок: {who} (ID: {user['id']}) | Подарок: {name} ({price} ⭐)."
            f"\nЗачислено игроку за всё время: {credits} ⭐ | Баланс сейчас: {balance} ⭐")
    sent = False
    if ADMIN_ID:
        try:
            await bot.send_message(ADMIN_ID, text)
            sent = True
        except Exception:
            log.exception("Не удалось отправить уведомление администратору")
    return {"ok": True, "id": cur.lastrowid, "notified": sent}


INDEX = Path(__file__).with_name("index.html")


@app.get("/")
async def index():
    if not INDEX.exists():
        raise HTTPException(404, "index.html не найден рядом с main.py")
    return FileResponse(INDEX, headers={"Cache-Control": "no-store, max-age=0"})
