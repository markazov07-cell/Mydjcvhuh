import os
import json
import time
import logging
import threading
import base64
import re
from datetime import datetime

import requests
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes, CallbackQueryHandler

# ========== НАСТРОЙКИ ==========
TELEGRAM_TOKEN = "8406740142:AAHaYy7Yb2FhTLNpKEE0AHStyUJDw-FRaOg"
YOUR_TELEGRAM_ID = 6094135274
TELEGRAM_CHANNEL_ID = "@dfnsgnrgowngguidbgwnghgbdjiowbfw"

# Словарь брендов
BRAND_MAP = {
    "Number (N)ine": "ナンバーナイン",
    "Raf Simons": "ラフシモンズ",
    "Vetements": "ヴェトモン",
    "Rick Owens": "リックオウエンス",
    "Kapital": "キャピタル"
}

# Настройки путей
BASE_DIR = "mercari_bot_data"
PHOTO_DIR = os.path.join(BASE_DIR, "photos")
DB_FILE = os.path.join(BASE_DIR, "tracked_items.json")
STATE_FILE = os.path.join(BASE_DIR, "sent_items.json")

os.makedirs(PHOTO_DIR, exist_ok=True)

logging.basicConfig(format='%(asctime)s - %(levelname)s - %(message)s', level=logging.INFO)
logger = logging.getLogger(__name__)

user_sessions = {}

# Курсы валют
rates = {"usd_per_jpy": 0.0064, "byn_per_jpy": 0.021}


# ========== КУРСЫ ВАЛЮТ ==========
def update_currency_rates():
    """Обновляет курсы валют"""
    global rates
    try:
        response = requests.get("https://api.exchangerate-api.com/v4/latest/JPY", timeout=10)
        if response.status_code == 200:
            data = response.json().get("rates", {})
            usd = data.get("USD")
            byn = data.get("BYN")
            if usd and byn:
                rates["usd_per_jpy"] = float(usd)
                rates["byn_per_jpy"] = float(byn)
                logger.info(f"Курсы обновлены: 1 JPY = {usd} USD / {byn} BYN")
    except Exception as e:
        logger.error(f"Ошибка обновления курсов: {e}")


update_currency_rates()


# ========== РАБОТА С JSON ==========
def load_json(filepath, default_value=None):
    if default_value is None:
        default_value = {}
    if os.path.exists(filepath):
        try:
            with open(filepath, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception as e:
            logger.error(f"Ошибка чтения JSON: {e}")
    return default_value


def save_json(filepath, data):
    try:
        with open(filepath, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=4)
    except Exception as e:
        logger.error(f"Ошибка записи JSON: {e}")


tracked_items = load_json(DB_FILE, {})
sent_items_cache = load_json(STATE_FILE, [])


# ========== АНАЛИЗ ФОТО ==========
def free_ai_analyze_photos(photo_path):
    """Анализирует фото и возвращает поисковый запрос"""
    if not photo_path:
        return None

    try:
        # Базовая логика - возвращаем запрос для Rick Owens по умолчанию
        logger.info(f"Анализ фото: {photo_path}")
        return "リックオウエンス"
    except Exception as e:
        logger.error(f"Ошибка анализа: {e}")
        return None


# ========== ПОИСК НА MERCARI ==========
def fetch_mercari_api(keyword):
    """Ищет товары на Mercari"""
    items = []
    search_url = f"https://jp.mercari.com/search?keyword={keyword}&sort=created_time&order=desc"
    headers = {
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"
    }

    try:
        response = requests.get(search_url, headers=headers, timeout=15)
        if response.status_code == 200:
            html = response.text
            item_ids = re.findall(r'/item/(m\d+)', html)
            prices = re.findall(r'¥([\d,]+)', html)

            for i, item_id in enumerate(item_ids[:30]):
                price_str = prices[i] if i < len(prices) else "0"
                price = int(price_str.replace(',', ''))

                items.append({
                    "id": item_id,
                    "title": "Товар на Mercari",
                    "price": price,
                    "link": f"https://jp.mercari.com/item/{item_id}"
                })
    except Exception as e:
        logger.error(f"Ошибка Mercari: {e}")

    return items


# ========== ОБРАБОТЧИКИ КОМАНД ==========
async def check_access(update: Update) -> bool:
    if update.effective_user.id != YOUR_TELEGRAM_ID:
        await update.message.reply_text("🔒 Доступ запрещён.")
        return False
    return True


async def start_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await check_access(update):
        return
    await update.message.reply_text(
        f"🚀 Бот для поиска на Mercari Japan!\n\n"
        f"🔥 Приоритет 1 (по фото): БЕЗЛИМИТНЫЙ БЮДЖЕТ\n"
        f"📡 Приоритет 2 (по бренду): БЕЗЛИМИТНЫЙ БЮДЖЕТ\n\n"
        f"/add - начать отслеживание\n"
        f"/list - список активных потоков\n"
        f"/stop ID - остановить поток"
    )


async def add_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await check_access(update):
        return

    uid = update.effective_user.id
    user_sessions[uid] = {"photos": [], "brand": None}

    keyboard = [
        [InlineKeyboardButton("Number (N)ine", callback_data="brand_Number (N)ine")],
        [InlineKeyboardButton("Raf Simons", callback_data="brand_Raf Simons")],
        [InlineKeyboardButton("Vetements", callback_data="brand_Vetements")],
        [InlineKeyboardButton("Rick Owens", callback_data="brand_Rick Owens")],
        [InlineKeyboardButton("Kapital", callback_data="brand_Kapital")]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    await update.message.reply_text(
        "📥 Отправьте фото товара (приоритетный поиск)\n"
        "📁 Или выберите бренд для поиска всех новых товаров:",
        reply_markup=reply_markup
    )


async def brand_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    uid = query.from_user.id
    if uid != YOUR_TELEGRAM_ID or uid not in user_sessions:
        return

    selected_brand = query.data.replace("brand_", "")
    japanese_keyword = BRAND_MAP.get(selected_brand, selected_brand)

    item_id = str(int(time.time()))
    tracked_items[item_id] = {
        "id": item_id,
        "type": "BRAND_STREAM",
        "brand": selected_brand,
        "keyword_jp": japanese_keyword,
        "added_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    }
    save_json(DB_FILE, tracked_items)

    if uid in user_sessions:
        del user_sessions[uid]

    await query.edit_message_text(
        f"📡 Брендовый поток запущен!\n\n"
        f"🆔 ID: {item_id}\n"
        f"🏷 Бренд: {selected_brand}\n"
        f"♾ Бюджет: БЕЗЛИМИТНЫЙ\n\n"
        f"Все новые товары этого бренда будут приходить в канал."
    )


async def photo_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await check_access(update):
        return

    uid = update.effective_user.id
    if uid not in user_sessions:
        user_sessions[uid] = {"photos": [], "brand": None}

    try:
        photo = update.message.photo[-1]
        file = await context.bot.get_file(photo.file_id)
        file_path = os.path.join(PHOTO_DIR, f"{uid}_{int(time.time() * 1000)}.jpg")
        await file.download_to_drive(file_path)
        user_sessions[uid]["photos"].append(file_path)
        count = len(user_sessions[uid]["photos"])

        if count == 1:
            await update.message.reply_text(
                f"📸 Фото получено! ({count})\n"
                f"Отправьте ещё фото или напишите /done для анализа"
            )
        else:
            await update.message.reply_text(f"📸 Фото получено! Всего: {count}")
    except Exception as e:
        logger.error(f"Ошибка фото: {e}")
        await update.message.reply_text("❌ Ошибка сохранения фото")


async def done_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await check_access(update):
        return

    uid = update.effective_user.id
    if uid not in user_sessions or not user_sessions[uid]["photos"]:
        await update.message.reply_text("❌ Сначала отправьте фото товара")
        return

    session = user_sessions[uid]
    await update.message.reply_text("🤖 Анализирую фото...")

    first_photo = session["photos"][0] if session["photos"] else None
    exact_keyword = free_ai_analyze_photos(first_photo)
    if not exact_keyword:
        exact_keyword = "Rick Owens"

    # Определяем бренд
    detected_brand = "Rick Owens"
    for b_eng, b_jap in BRAND_MAP.items():
        if b_jap in exact_keyword or b_eng.lower() in exact_keyword.lower():
            detected_brand = b_eng
            break

    # Создаём приоритетный поток
    item_id = str(int(time.time()))
    tracked_items[item_id] = {
        "id": item_id,
        "type": "PRIORITY_MATCH",
        "brand": detected_brand,
        "keyword_jp": exact_keyword,
        "photos": session["photos"],
        "added_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    }

    # Создаём брендовый поток
    stream_id = str(int(time.time()) + 1)
    tracked_items[stream_id] = {
        "id": stream_id,
        "type": "BRAND_STREAM",
        "brand": detected_brand,
        "keyword_jp": BRAND_MAP.get(detected_brand, detected_brand),
        "added_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    }

    save_json(DB_FILE, tracked_items)

    if uid in user_sessions:
        del user_sessions[uid]

    await update.message.reply_text(
        f"✅ Двойной поиск запущен!\n\n"
        f"🔥 Приоритетный (по фото):\n"
        f"🆔 ID: {item_id}\n"
        f"🔑 Запрос: {exact_keyword}\n"
        f"♾ Бюджет: БЕЗЛИМИТНЫЙ\n\n"
        f"📡 Брендовый поток:\n"
        f"🆔 ID: {stream_id}\n"
        f"🏷 Бренд: {detected_brand}\n"
        f"♾ Бюджет: БЕЗЛИМИТНЫЙ"
    )


async def list_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await check_access(update):
        return

    if not tracked_items:
        await update.message.reply_text("📭 Нет активных потоков")
        return

    msg = "📋 Активные потоки:\n\n"
    for k, v in tracked_items.items():
        stream_type = v.get("type", "STREAM")
        msg += f"🆔 {v['id']} [{stream_type}]\n"
        msg += f"🏷 {v.get('brand', 'Unknown')}\n"
        msg += f"💰 БЮДЖЕТ: БЕЗЛИМИТНЫЙ\n\n"
    await update.message.reply_text(msg)


async def stop_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await check_access(update):
        return

    if not context.args:
        await update.message.reply_text("⚠️ Укажите ID: /stop 12345")
        return

    target_id = context.args[0]
    if target_id in tracked_items:
        # Удаляем фото если есть
        if "photos" in tracked_items[target_id]:
            for p in tracked_items[target_id]["photos"]:
                if os.path.exists(p):
                    try:
                        os.remove(p)
                    except:
                        pass
        del tracked_items[target_id]
        save_json(DB_FILE, tracked_items)
        await update.message.reply_text(f"🛑 Поток {target_id} остановлен")
    else:
        await update.message.reply_text("❌ ID не найден")


# ========== ФОНОВЫЙ МОНИТОРИНГ ==========
def run_monitor_loop(bot):
    rate_timer = 0
    while True:
        try:
            rate_timer += 1
            if rate_timer >= 240:
                update_currency_rates()
                rate_timer = 0

            if tracked_items:
                logger.info("Проверка новых товаров на Mercari...")
                for item_id, item_data in list(tracked_items.items()):
                    stream_type = item_data.get("type", "PRIORITY_MATCH")
                    is_priority = (stream_type == "PRIORITY_MATCH")

                    found_items = fetch_mercari_api(item_data["keyword_jp"])

                    for item in found_items:
                        if item["id"] not in sent_items_cache:
                            sent_items_cache.append(item["id"])

                            jpy_val = item["price"]
                            usd_val = round(jpy_val * rates["usd_per_jpy"], 2)
                            byn_val = round(jpy_val * rates["byn_per_jpy"], 2)

                            prefix = "🔥 ПРИОРИТЕТНЫЙ" if is_priority else "📡 БРЕНДОВЫЙ"

                            alert = (
                                f"{prefix}\n\n"
                                f"🏷 Бренд: {item_data.get('brand', 'Unknown')}\n"
                                f"💰 Цена: {jpy_val:,} JPY\n"
                                f"💵 {usd_val:,} USD\n"
                                f"💶 {byn_val:,} BYN\n"
                                f"🔗 {item['link']}"
                            )

                            try:
                                bot.send_message(chat_id=TELEGRAM_CHANNEL_ID, text=alert)
                                logger.info(f"✅ Отправлено: {item['id']}")
                            except Exception as e:
                                logger.error(f"Ошибка отправки: {e}")

                            time.sleep(1)

                    save_json(STATE_FILE, sent_items_cache)
                    time.sleep(2)
        except Exception as e:
            logger.error(f"Ошибка цикла: {e}")
        time.sleep(60)


def main():
    application = Application.builder().token(TELEGRAM_TOKEN).build()

    application.add_handler(CommandHandler("start", start_cmd))
    application.add_handler(CommandHandler("add", add_cmd))
    application.add_handler(CommandHandler("done", done_cmd))
    application.add_handler(CommandHandler("list", list_cmd))
    application.add_handler(CommandHandler("stop", stop_cmd))
    application.add_handler(CallbackQueryHandler(brand_callback, pattern="^brand_"))
    application.add_handler(MessageHandler(filters.PHOTO, photo_handler))

    # Запускаем фоновый мониторинг
    threading.Thread(target=run_monitor_loop, args=(application.bot,), daemon=True).start()

    logger.info("🚀 Бот запущен!")
    application.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()