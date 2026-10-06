import telebot
from telebot import types

TOKEN = '8637192355:AAESIv4sLcbhEyB3xj6rqqZqOIayevJVCNA'
bot = telebot.TeleBot(TOKEN)
ADMIN_ID = 8923289389

active_offers = {}
offer_id_counter = 100
admin_creation_steps = {}

# Главное меню обычного пользователя
def get_user_keyboard():
    markup = types.ReplyKeyboardMarkup(resize_keyboard=True)
    markup.add(types.KeyboardButton("📦 Проверить сделку"))
    markup.add(types.KeyboardButton("💳 Пополнить баланс"))
    return markup

# Меню администратора
def get_admin_keyboard():
    markup = types.ReplyKeyboardMarkup(resize_keyboard=True)
    markup.add(types.KeyboardButton("➕ Создать оффер"), types.KeyboardButton("👑 Мой баланс"))
    return markup

# Меню подтверждения для пользователя внутри сделки
def get_confirmation_keyboard():
    markup = types.ReplyKeyboardMarkup(resize_keyboard=True)
    markup.add(types.KeyboardButton("📨 Инициировать проверку"))
    markup.add(types.KeyboardButton("↩️ В главное меню"))
    return markup

@bot.message_handler(commands=['start'])
def start_handler(message):
    uid = message.from_user.id
    if uid == ADMIN_ID:
        txt = "🟢 Панель администратора инициализирована. Используйте кнопки ниже."
        bot.send_message(message.chat.id, txt, reply_markup=get_admin_keyboard())
    else:
        txt = "👋 Добро пожаловать в систему сопровождения торговых сделок."
        bot.send_message(message.chat.id, txt, reply_markup=get_user_keyboard())

# --- ПРОСМОТР АКТИВНЫХ СДЕЛОК ДЛЯ АДМИНИСТРАТОРА ---
@bot.message_handler(commands=['list'])
def list_offers(message):
    if message.from_user.id != ADMIN_ID: return
    if not active_offers:
        bot.send_message(ADMIN_ID, "🗄 Список активных офферов пуст.")
        return
    txt = "📋 **СПИСОК АКТИВНЫХ ОРДЕРОВ:**\n\n"
    for oid, data in active_offers.items():
        txt += f"🔹 **Ордер #{oid}**\n• Выплата: {data['price']}\n• Получатель: {data['username']}\n• Актив: {data['link']}\n━━━━━━━━━━━━━━━━━━\n"
    bot.send_message(ADMIN_ID, txt, parse_mode="Markdown")

# --- ПРОВЕРКА СДЕЛКИ ПОЛЬЗОВАТЕЛЕМ ---
@bot.message_handler(func=lambda m: m.text == "📦 Проверить сделку")
def check_offer_start(message):
    msg = bot.send_message(message.chat.id, "Введите номер сделки для ознакомления с условиями:")
    bot.register_next_step_handler(msg, check_offer_process)

def check_offer_process(message):
    try:
        oid = int(message.text.strip())
        off = active_offers.get(oid)
        
        if off:
            txt = (
                f"ℹ️ **ИНСТРУКЦИЯ ПО СДЕЛКЕ #{oid}**\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"💰 **Согласованная выплата:** {off['price']}\n"
                f"🔗 **Ссылка на целевой актив:** {off['link']}\n"
                f"👤 **Получатель средств после верификации:** {off['username']}\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"**РЕГЛАМЕНТ ПЕРЕДАЧИ АКТИВА:**\n"
                f"1. Убедитесь в наличии необходимого баланса звезд для покрытия комиссий сети.\n"
                f"2. Перейдите по указанной ссылке к вашему NFT.\n"
                f"3. Используйте штатную функцию «Передать» внутри Telegram.\n"
                f"4. Введите юзернейм партнера, зафиксированный в условиях.\n\n"
                f"После выполнения отправки нажмите кнопку «Инициировать проверку» на клавиатуре ниже."
            )
            # Переводим пользователя на клавиатуру подтверждения, сохраняя контекст сделки
            msg = bot.send_message(message.chat.id, txt, reply_markup=get_confirmation_keyboard(), parse_mode="Markdown")
            bot.register_next_step_handler(msg, user_confirmation_handler, oid)
        else:
            bot.send_message(message.chat.id, "❌ Сделка с таким номером не найдена или уже закрыта.", reply_markup=get_user_keyboard())
    except ValueError:
        bot.send_message(message.chat.id, "❌ Некорректный формат номера. Введите число.", reply_markup=get_user_keyboard())

def user_confirmation_handler(message, oid):
    if message.text == "📨 Инициировать проверку":
        bot.send_message(message.chat.id, "⏳ Запрос на модерацию успешно отправлен. Ожидайте ручной проверки администратором.", reply_markup=get_user_keyboard())
        bot.send_message(
            ADMIN_ID,
            f"🔔 **СИГНАЛ О ВЫПОЛНЕНИИ ОРДЕРА #{oid}**\n\n"
            f"Пользователь @{message.from_user.username} (ID: `{message.from_user.id}`) заявляет, что выполнил передачу актива.\n"
            f"Проверьте поступление предмета.",
            parse_mode="Markdown"
        )
    else:
        bot.send_message(message.chat.id, "Возврат в главное меню.", reply_markup=get_user_keyboard())

# --- СОЗДАНИЕ ОФФЕРА АДМИНИСТРАТОРОМ ---
@bot.message_handler(func=lambda m: m.text == "➕ Создать оффер" and m.from_user.id == ADMIN_ID)
def off_start(message):
    msg = bot.send_message(message.chat.id, "Шаг 1: Введите ссылку на NFT-подарок:")
    bot.register_next_step_handler(msg, off_link)

def off_link(message):
    admin_creation_steps[message.from_user.id] = {"link": message.text.strip()}
    msg = bot.send_message(message.chat.id, "Шаг 2: Укажите сумму выплаты:")
    bot.register_next_step_handler(msg, off_price)

def off_price(message):
    uid = message.from_user.id
    admin_creation_steps[uid]["price"] = message.text.strip()
    msg = bot.send_message(message.chat.id, "Шаг 3: Введите юзернейм получателя средств:")
    bot.register_next_step_handler(msg, off_username)

def off_username(message):
    uid = message.from_user.id
    username_info = message.text.strip()
    
    global offer_id_counter
    oid = offer_id_counter
    offer_id_counter += 1
    
    lnk = admin_creation_steps[uid]["link"]
    price = admin_creation_steps[uid]["price"]
    
    active_offers[oid] = {"link": lnk, "price": price, "username": username_info}
    del admin_creation_steps[uid]
    
    txt = (
        f"📋 **ТОРГОВЫЙ ОРДЕР #{oid} ЗАРЕГИСТРИРОВАН**\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"🔹 **Актив:** {lnk}\n"
        f"🔹 **Стоимость:** {price}\n"
        f"🔹 **Получатель:** {username_info}\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"Передайте клиенту номер этой сделки: **{oid}**."
    )
    bot.send_message(message.chat.id, txt, reply_markup=get_admin_keyboard(), parse_mode="Markdown")

if __name__ == '__main__':
    bot.infinity_polling()
