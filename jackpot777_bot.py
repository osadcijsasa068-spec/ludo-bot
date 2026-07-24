#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
🎰 Telegram Bot "777 Джекпот" для групповых чатов
Автор: AI Assistant
Описание: Бот отслеживает анимированный эмодзи 🎰 (слот-машину) в чате.
         Если выпадает 777 — автоматически отмечает игрока и предлагает выбрать подарок.
         Если нет — молчит.
         Админ-панель работает в личных сообщениях.
"""

import asyncio
import json
import logging
from datetime import datetime
from pathlib import Path

from aiogram import Bot, Dispatcher, F, Router
from aiogram.types import (
    Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton,
    ReplyKeyboardMarkup, KeyboardButton
)
from aiogram.filters import Command, CommandStart
from aiogram.enums import ParseMode
from aiogram.client.default import DefaultBotProperties
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage

# ==================== НАСТРОЙКИ ====================
BOT_TOKEN = "8816891398:AAFSveu0Lo65j4gmyaRr-9-Y3ioN6G14IoQ"  # <-- ЗАМЕНИ НА СВОЙ ТОКЕН
ADMIN_IDS = [5207677625]  # <-- ЗАМЕНИ НА СВОЙ TELEGRAM ID

DATA_FILE = Path("bot_data.json")

# ==================== ЛОГИРОВАНИЕ ====================
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# ==================== ДАННЫЕ ====================
DEFAULT_CONFIG = {
    "gifts": [
        {"id": 1, "name": "мишка", "emoji": "🧸"},
        {"id": 2, "name": "сердечко", "emoji": "❤️"}
    ],
    "jackpot_text": "🎉 {mention}, невероятная удача!\n"
                    "Вы сорвали джекпот 777! Выберите один из двух подарков:\n\n"
                    "{gifts_list}\n\n"
                    "Нажмите на цифру соответсщуие подарку",
    "cooldown_seconds": 10,
    "last_spins": {}  # {user_id: timestamp}
}


def load_data():
    if DATA_FILE.exists():
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return DEFAULT_CONFIG.copy()


def save_data(data):
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


# ==================== ИНИЦИАЛИЗАЦИЯ ====================
bot = Bot(token=BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
dp = Dispatcher(storage=MemoryStorage())
router = Router()
dp.include_router(router)

# ==================== ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ ====================
def is_admin(user_id: int) -> bool:
    data = load_data()
    admins = data.get("admin_ids", ADMIN_IDS)
    return user_id in admins


def format_gifts_list(gifts: list) -> str:
    lines = []
    for g in gifts:
        lines.append(f"{g['id']}️⃣ {g['name']} {g['emoji']}")
    return "\n".join(lines)


def get_gifts_text(data: dict) -> str:
    gifts = data.get("gifts", DEFAULT_CONFIG["gifts"])
    return format_gifts_list(gifts)


def can_spin(user_id: int, data: dict) -> bool:
    last_spins = data.get("last_spins", {})
    uid = str(user_id)
    cooldown = data.get("cooldown_seconds", 10)
    if uid not in last_spins:
        return True
    last_time = datetime.fromisoformat(last_spins[uid])
    return (datetime.now() - last_time).total_seconds() >= cooldown


def update_last_spin(user_id: int, data: dict):
    data.setdefault("last_spins", {})[str(user_id)] = datetime.now().isoformat()
    save_data(data)


# ==================== КЛАВИАТУРЫ ====================
def admin_kb():
    buttons = [
        [InlineKeyboardButton(text="🎁 Управление подарками", callback_data="admin_gifts")],
        [InlineKeyboardButton(text="📝 Изменить текст джекпота", callback_data="admin_text")],
        [InlineKeyboardButton(text="⏱ Кулдаун (задержка)", callback_data="admin_cooldown")],
        [InlineKeyboardButton(text="👑 Управление админами", callback_data="admin_admins")],
        [InlineKeyboardButton(text="📊 Статистика", callback_data="admin_stats")],
        [InlineKeyboardButton(text="🔙 Закрыть", callback_data="admin_close")]
    ]
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def gifts_manage_kb(gifts: list):
    buttons = []
    for g in gifts:
        buttons.append([InlineKeyboardButton(
            text=f"✏️ {g['id']}️⃣ {g['name']} {g['emoji']}",
            callback_data=f"edit_gift_{g['id']}"
        )])
    buttons.append([InlineKeyboardButton(text="➕ Добавить подарок", callback_data="add_gift")])
    buttons.append([InlineKeyboardButton(text="🗑 Удалить подарок", callback_data="del_gift_menu")])
    buttons.append([InlineKeyboardButton(text="🔙 Назад в админку", callback_data="admin_panel")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def gift_choice_kb(gifts: list):
    buttons = []
    for g in gifts:
        buttons.append([InlineKeyboardButton(
            text=f"{g['id']}️⃣ {g['name']} {g['emoji']}",
            callback_data=f"pick_gift_{g['id']}"
        )])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


# ==================== СОСТОЯНИЯ FSM ====================
class AdminStates(StatesGroup):
    editing_text = State()
    editing_cooldown = State()
    adding_gift_name = State()
    adding_gift_emoji = State()
    editing_gift_name = State()
    editing_gift_emoji = State()
    adding_admin = State()
    removing_admin = State()


# ==================== ОБРАБОТЧИКИ ГРУППОВОГО ЧАТА ====================

# --- Главный обработчик: анимированный эмодзи 🎰 (слот-машина) ---
@router.message(F.dice)
async def slot_machine_handler(message: Message):
    """
    Когда кто-то кидает анимированный эмодзи 🎰 в чат,
    Telegram отправляет message.dice со значением:
    1 = 🍒🍒🍒
    2 = 🍋🍋🍋
    3 = 🍇🍇🍇
    4 = 7️⃣7️⃣7️⃣  <-- ДЖЕКПОТ!
    5 = BAR BAR BAR
    6 = 🍋BAR7️⃣
    7 = 🍇🍒BAR
    ... и т.д.
    """
    # DEBUG: смотрим, что пришло
    logger.info(f"[DICE] Chat={message.chat.id} User={message.from_user.id} "
                f"emoji={message.dice.emoji} value={message.dice.value}")

    # Проверяем, что это именно 🎰
    if message.dice.emoji != "🎰":
        return

    user = message.from_user
    user_id = user.id
    dice_value = message.dice.value

    data = load_data()

    # Проверяем кулдаун
    if not can_spin(user_id, data):
        logger.info(f"[DICE] User {user_id} в кулдауне, пропускаем")
        return  # Молчим, если кулдаун

    update_last_spin(user_id, data)

    # value == 64 — это 777 (джекпот) в Telegram Dice API для 🎰
    # (значения dice для слота: 1-64, где 64 = 777)
    if dice_value == 64:
        logger.info(f"[JACKPOT] User {user_id} выбил 777!")
        mention = user.mention_html()
        gifts = data.get("gifts", DEFAULT_CONFIG["gifts"])
        gifts_list = format_gifts_list(gifts)

        jackpot_text = data.get("jackpot_text", DEFAULT_CONFIG["jackpot_text"])
        text = jackpot_text.format(mention=mention, gifts_list=gifts_list)

        # Отвечаем на сообщение с 🎰
        await message.answer(text, reply_markup=gift_choice_kb(gifts))
    else:
        logger.info(f"[DICE] User {user_id} не выбил 777 (value={dice_value})")
        # НЕ 777 — молчим, ничего не пишем
        pass


# --- Debug: любое сообщение в группе (для проверки privacy mode) ---
@router.message(F.chat.type.in_({"group", "supergroup"}))
async def debug_group_msg(message: Message):
    """Временный обработчик для проверки, видит ли бот сообщения."""
    logger.info(f"[MSG] Chat={message.chat.id} ChatType={message.chat.type} "
                f"User={message.from_user.id} Text={message.text!r} "
                f"Dice={message.dice}")


# --- Выбор подарка (callback в группе) ---
@router.callback_query(F.data.startswith("pick_gift_"))
async def pick_gift(callback: CallbackQuery):
    gift_id = int(callback.data.split("_")[-1])
    data = load_data()
    gifts = data.get("gifts", [])
    gift = next((g for g in gifts if g["id"] == gift_id), None)

    if not gift:
        await callback.answer("❌ Подарок не найден!")
        return

    # Получаем имя игрока, который нажал кнопку
    user = callback.from_user
    mention = user.mention_html()

    await callback.message.edit_text(
        f"🎉 <b>Поздравляем, {mention}!</b>\n\n"
        f"Вы выбрали подарок: <b>{gift['name']} {gift['emoji']}</b>\n"
        f"Админ скоро свяжется с вами для вручения! 🎁"
    )
    await callback.answer("✅ Выбор сделан!")


# ==================== ЛИЧНЫЕ СООБЩЕНИЯ (АДМИНКА) ====================

@router.message(CommandStart())
async def cmd_start(message: Message):
    if message.chat.type != "private":
        return  # Игнорируем /start в группах
    await message.answer(
        "👋 Привет, админ!\n\n"
        "🎰 Бот работает в группах. Когда участник кидает анимированный эмодзи 🎰,\n"
        "и выпадает <b>777</b> — бот автоматически отмечает его и предлагает выбрать подарок.\n\n"
        "⚙️ Нажми <b>«Админ-панель»</b> для настройки.",
        reply_markup=ReplyKeyboardMarkup(
            keyboard=[[KeyboardButton(text="⚙️ Админ-панель")]],
            resize_keyboard=True
        )
    )


@router.message(F.text == "⚙️ Админ-панель")
async def admin_panel(message: Message):
    if message.chat.type != "private":
        return
    if not is_admin(message.from_user.id):
        await message.answer("⛔ У тебя нет доступа.")
        return
    await message.answer(
        "⚙️ <b>Админ-панель</b>\n\nВыбери действие:",
        reply_markup=admin_kb()
    )


@router.callback_query(F.data == "admin_panel")
async def admin_panel_cb(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("⛔ Нет доступа!")
        return
    await callback.message.edit_text(
        "⚙️ <b>Админ-панель</b>\n\nВыбери действие:",
        reply_markup=admin_kb()
    )


# ==================== УПРАВЛЕНИЕ ПОДАРКАМИ ====================
@router.callback_query(F.data == "admin_gifts")
async def admin_gifts(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("⛔ Нет доступа!")
        return
    data = load_data()
    gifts = data.get("gifts", [])
    text = "🎁 <b>Текущие подарки:</b>\n\n" + format_gifts_list(gifts)
    await callback.message.edit_text(text, reply_markup=gifts_manage_kb(gifts))
    await callback.answer()


@router.callback_query(F.data == "add_gift")
async def add_gift_start(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        await callback.answer("⛔ Нет доступа!")
        return
    await callback.message.edit_text(
        "➕ <b>Добавление подарка</b>\n\nВведи название подарка (без эмодзи):"
    )
    await state.set_state(AdminStates.adding_gift_name)
    await callback.answer()


@router.message(AdminStates.adding_gift_name)
async def add_gift_name(message: Message, state: FSMContext):
    await state.update_data(new_gift_name=message.text.strip())
    await message.answer("Теперь отправь эмодзи для подарка (например: 🧸, ❤️, 🎁):")
    await state.set_state(AdminStates.adding_gift_emoji)


@router.message(AdminStates.adding_gift_emoji)
async def add_gift_emoji(message: Message, state: FSMContext):
    data = load_data()
    state_data = await state.get_data()
    name = state_data["new_gift_name"]
    emoji = message.text.strip()

    gifts = data.get("gifts", [])
    new_id = max([g["id"] for g in gifts], default=0) + 1
    gifts.append({"id": new_id, "name": name, "emoji": emoji})
    data["gifts"] = gifts
    save_data(data)

    await message.answer(
        f"✅ Подарок добавлен: <b>{name} {emoji}</b>",
        reply_markup=ReplyKeyboardMarkup(
            keyboard=[[KeyboardButton(text="⚙️ Админ-панель")]],
            resize_keyboard=True
        )
    )
    await state.clear()


@router.callback_query(F.data.startswith("edit_gift_"))
async def edit_gift(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        await callback.answer("⛔ Нет доступа!")
        return
    gift_id = int(callback.data.split("_")[-1])
    data = load_data()
    gift = next((g for g in data["gifts"] if g["id"] == gift_id), None)
    if not gift:
        await callback.answer("❌ Подарок не найден!")
        return

    await state.update_data(edit_gift_id=gift_id)
    await callback.message.edit_text(
        f"✏️ Редактирование подарка: <b>{gift['name']} {gift['emoji']}</b>\n\n"
        f"Отправь новое название (или /cancel для отмены):"
    )
    await state.set_state(AdminStates.editing_gift_name)
    await callback.answer()


@router.message(AdminStates.editing_gift_name)
async def edit_gift_name(message: Message, state: FSMContext):
    if message.text == "/cancel":
        await state.clear()
        await message.answer("❌ Отменено.")
        return
    await state.update_data(edit_gift_name=message.text.strip())
    await message.answer("Отправь новый эмодзи для подарка:")
    await state.set_state(AdminStates.editing_gift_emoji)


@router.message(AdminStates.editing_gift_emoji)
async def edit_gift_emoji(message: Message, state: FSMContext):
    data = load_data()
    state_data = await state.get_data()
    gift_id = state_data["edit_gift_id"]
    new_name = state_data["edit_gift_name"]
    new_emoji = message.text.strip()

    for g in data["gifts"]:
        if g["id"] == gift_id:
            g["name"] = new_name
            g["emoji"] = new_emoji
            break

    save_data(data)
    await message.answer(f"✅ Подарок обновлён: <b>{new_name} {new_emoji}</b>")
    await state.clear()


@router.callback_query(F.data == "del_gift_menu")
async def del_gift_menu(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("⛔ Нет доступа!")
        return
    data = load_data()
    gifts = data.get("gifts", [])
    buttons = []
    for g in gifts:
        buttons.append([InlineKeyboardButton(
            text=f"🗑 {g['id']}️⃣ {g['name']} {g['emoji']}",
            callback_data=f"confirm_del_{g['id']}"
        )])
    buttons.append([InlineKeyboardButton(text="🔙 Назад", callback_data="admin_gifts")])
    await callback.message.edit_text(
        "🗑 <b>Удаление подарка</b>\n\nВыбери подарок для удаления:",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons)
    )
    await callback.answer()


@router.callback_query(F.data.startswith("confirm_del_"))
async def confirm_del_gift(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("⛔ Нет доступа!")
        return
    gift_id = int(callback.data.split("_")[-1])
    data = load_data()
    data["gifts"] = [g for g in data["gifts"] if g["id"] != gift_id]
    save_data(data)
    await callback.answer("✅ Подарок удалён!")
    await admin_gifts(callback)


# ==================== ИЗМЕНЕНИЕ ТЕКСТА ====================
@router.callback_query(F.data == "admin_text")
async def admin_text(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        await callback.answer("⛔ Нет доступа!")
        return
    data = load_data()
    current = data.get("jackpot_text", DEFAULT_CONFIG["jackpot_text"])
    await callback.message.edit_text(
        "📝 <b>Редактирование текста джекпота</b>\n\n"
        f"<b>Текущий текст:</b>\n<code>{current}</code>\n\n"
        "Доступные переменные:\n"
        "• <code>{mention}</code> — упоминание игрока\n"
        "• <code>{gifts_list}</code> — список подарков\n\n"
        "Отправь новый текст (или /cancel):"
    )
    await state.set_state(AdminStates.editing_text)
    await callback.answer()


@router.message(AdminStates.editing_text)
async def save_jackpot_text(message: Message, state: FSMContext):
    if message.text == "/cancel":
        await state.clear()
        await message.answer("❌ Отменено.")
        return

    data = load_data()
    data["jackpot_text"] = message.text
    save_data(data)
    await message.answer("✅ Текст джекпота обновлён!")
    await state.clear()


# ==================== КУЛДАУН ====================
@router.callback_query(F.data == "admin_cooldown")
async def admin_cooldown(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        await callback.answer("⛔ Нет доступа!")
        return
    data = load_data()
    current = data.get("cooldown_seconds", 10)
    await callback.message.edit_text(
        "⏱ <b>Кулдаун между спинами</b>\n\n"
        f"Текущее значение: <b>{current} сек</b>\n\n"
        "Отправь новое значение в секундах:"
    )
    await state.set_state(AdminStates.editing_cooldown)
    await callback.answer()


@router.message(AdminStates.editing_cooldown)
async def save_cooldown(message: Message, state: FSMContext):
    if message.text == "/cancel":
        await state.clear()
        await message.answer("❌ Отменено.")
        return

    try:
        val = int(message.text.strip())
        if val < 0:
            raise ValueError
    except ValueError:
        await message.answer("❌ Введи положительное число!")
        return

    data = load_data()
    data["cooldown_seconds"] = val
    save_data(data)
    await message.answer(f"✅ Кулдаун установлен на <b>{val} сек</b>!")
    await state.clear()


# ==================== СТАТИСТИКА ====================
@router.callback_query(F.data == "admin_stats")
async def admin_stats(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("⛔ Нет доступа!")
        return
    data = load_data()
    gifts_count = len(data.get("gifts", []))
    cooldown = data.get("cooldown_seconds", 10)
    spins = len(data.get("last_spins", {}))

    await callback.message.edit_text(
        "📊 <b>Статистика бота</b>\n\n"
        f"🎁 Подарков в базе: <b>{gifts_count}</b>\n"
        f"⏱ Кулдаун: <b>{cooldown} сек</b>\n"
        f"👥 Уникальных игроков (спинов): <b>{spins}</b>",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🔙 Назад", callback_data="admin_panel")]
        ])
    )
    await callback.answer()


@router.callback_query(F.data == "admin_close")
async def admin_close(callback: CallbackQuery):
    await callback.message.delete()
    await callback.answer()



# ==================== УПРАВЛЕНИЕ АДМИНАМИ ====================
@router.callback_query(F.data == "admin_admins")
async def admin_admins(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("⛔ Нет доступа!")
        return
    data = load_data()
    admins = data.get("admin_ids", ADMIN_IDS)
    admin_list = "\n".join([f"• <code>{uid}</code>" for uid in admins])
    await callback.message.edit_text(
        f"👑 <b>Управление админами</b>\n\n"
        f"<b>Текущие админы:</b>\n{admin_list}\n\n"
        f"Выбери действие:",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="➕ Добавить админа", callback_data="add_admin")],
            [InlineKeyboardButton(text="🗑 Удалить админа", callback_data="remove_admin")],
            [InlineKeyboardButton(text="🔙 Назад", callback_data="admin_panel")]
        ])
    )
    await callback.answer()


@router.callback_query(F.data == "add_admin")
async def add_admin_start(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        await callback.answer("⛔ Нет доступа!")
        return
    await callback.message.edit_text(
        "➕ <b>Добавление админа</b>\n\n"
        "Отправь Telegram ID нового админа (только цифры):\n"
        "Узнать ID можно у @userinfobot"
    )
    await state.set_state(AdminStates.adding_admin)
    await callback.answer()


@router.message(AdminStates.adding_admin)
async def add_admin_save(message: Message, state: FSMContext):
    if message.text == "/cancel":
        await state.clear()
        await message.answer("❌ Отменено.")
        return

    try:
        new_id = int(message.text.strip())
    except ValueError:
        await message.answer("❌ Введи только цифры! Попробуй ещё раз или /cancel:")
        return

    data = load_data()
    admins = data.get("admin_ids", ADMIN_IDS.copy())
    if new_id in admins:
        await message.answer("⚠️ Этот пользователь уже админ!")
        await state.clear()
        return

    admins.append(new_id)
    data["admin_ids"] = admins
    save_data(data)

    await message.answer(
        f"✅ Админ <code>{new_id}</code> добавлен!",
        reply_markup=ReplyKeyboardMarkup(
            keyboard=[[KeyboardButton(text="⚙️ Админ-панель")]],
            resize_keyboard=True
        )
    )
    await state.clear()


@router.callback_query(F.data == "remove_admin")
async def remove_admin_start(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        await callback.answer("⛔ Нет доступа!")
        return
    data = load_data()
    admins = data.get("admin_ids", ADMIN_IDS.copy())
    buttons = []
    for uid in admins:
        buttons.append([InlineKeyboardButton(
            text=f"🗑 {uid}",
            callback_data=f"confirm_remove_admin_{uid}"
        )])
    buttons.append([InlineKeyboardButton(text="🔙 Назад", callback_data="admin_admins")])
    await callback.message.edit_text(
        "🗑 <b>Удаление админа</b>\n\nВыбери админа для удаления:",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons)
    )
    await callback.answer()


@router.callback_query(F.data.startswith("confirm_remove_admin_"))
async def confirm_remove_admin(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("⛔ Нет доступа!")
        return
    uid = int(callback.data.split("_")[-1])
    data = load_data()
    admins = data.get("admin_ids", ADMIN_IDS.copy())
    if uid in admins:
        admins.remove(uid)
        data["admin_ids"] = admins
        save_data(data)
        await callback.answer(f"✅ Админ {uid} удалён!")
    else:
        await callback.answer("❌ Админ не найден!")
    await admin_admins(callback)

# ==================== ЗАПУСК ====================
async def main():
    logger.info("🤖 Бот запущен! Жду анимированные эмодзи 🎰 в чатах...")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
