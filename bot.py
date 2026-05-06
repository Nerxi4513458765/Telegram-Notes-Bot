import asyncio
import logging
from datetime import datetime
import aiohttp
from database import Database
from config import BOT_TOKEN
 
logging.basicConfig(format="%(asctime)s - %(levelname)s - %(message)s", level=logging.INFO)
logger = logging.getLogger(__name__)
 
API = f"https://api.telegram.org/bot{BOT_TOKEN}"
db = Database()
 
user_states: dict[int, str] = {}
user_data:   dict[int, dict] = {}
 
STATE_NEW         = "waiting_note_text"
STATE_SEARCH      = "waiting_search_query"
STATE_EDIT        = "waiting_edit_text"
STATE_REMIND_NOTE = "waiting_remind_note_id"
STATE_REMIND_TIME = "waiting_remind_time"
 
 
async def api_call(session: aiohttp.ClientSession, method: str, **kwargs) -> dict:
    async with session.post(f"{API}/{method}", json=kwargs) as resp:
        return await resp.json()
 
async def send_message(session, chat_id: int, text: str, reply_markup=None) -> None:
    params = {"chat_id": chat_id, "text": text, "parse_mode": "Markdown"}
    if reply_markup:
        params["reply_markup"] = reply_markup
    await api_call(session, "sendMessage", **params)
 
async def edit_message(session, chat_id: int, message_id: int, text: str) -> None:
    await api_call(session, "editMessageText", chat_id=chat_id, message_id=message_id, text=text)
 
async def answer_callback(session, callback_id: str) -> None:
    await api_call(session, "answerCallbackQuery", callback_query_id=callback_id)
 
def note_keyboard(note_id: int) -> dict:
    return {"inline_keyboard": [[
        {"text": "✏️ Редактировать", "callback_data": f"edit_{note_id}"},
        {"text": "⏰ Напомнить",      "callback_data": f"remind_{note_id}"},
        {"text": "🗑 Удалить",        "callback_data": f"delete_{note_id}"},
    ]]}
 
 
async def handle_start(session, chat_id: int, first_name: str) -> None:
    db.ensure_user(chat_id)
    await send_message(session, chat_id,
        f"👋 Привет, {first_name}!\n\n"
        "Я — бот для заметок. Вот что я умею:\n\n"
        "📝 /new — создать заметку\n"
        "📋 /list — все заметки\n"
        "🔍 /search — поиск по заметкам\n"
        "⏰ /remind — создать напоминание\n"
        "📅 /reminders — список напоминаний\n"
        "❓ /help — помощь\n\n"
        "Или просто отправь мне текст — сохраню как заметку!"
    )
 
async def handle_help(session, chat_id: int) -> None:
    await send_message(session, chat_id,
        "📖 *Справка*\n\n"
        "📝 /new — начать создание заметки\n"
        "📋 /list — посмотреть все заметки\n"
        "🔍 /search — найти заметку по тексту\n"
        "⏰ /remind — создать напоминание для заметки\n"
        "📅 /reminders — список активных напоминаний\n"
        "❌ /cancel — отменить текущее действие\n\n"
        "💡 Совет: просто напиши что-нибудь — я сохраню это как заметку!"
    )
 
async def handle_new(session, chat_id: int) -> None:
    user_states[chat_id] = STATE_NEW
    await send_message(session, chat_id, "✏️ Напиши текст заметки.\nДля отмены — /cancel")
 
async def handle_list(session, chat_id: int) -> None:
    notes = db.get_notes(chat_id)
    if not notes:
        await send_message(session, chat_id, "📭 У тебя пока нет заметок.\nСоздай первую: /new")
        return
    for note in notes:
        preview = note["text"][:200] + ("..." if len(note["text"]) > 200 else "")
        text = f"📝 *Заметка #{note['id']}*\n🕐 {note['created_at']}\n\n{preview}"
        await send_message(session, chat_id, text, note_keyboard(note["id"]))
 
async def handle_search(session, chat_id: int) -> None:
    user_states[chat_id] = STATE_SEARCH
    await send_message(session, chat_id, "🔍 Введи слово или фразу для поиска.\nДля отмены — /cancel")
 
async def handle_cancel(session, chat_id: int) -> None:
    user_states.pop(chat_id, None)
    user_data.pop(chat_id, None)
    await send_message(session, chat_id, "❌ Действие отменено.")
 
async def handle_remind_command(session, chat_id: int) -> None:
    notes = db.get_notes(chat_id)
    if not notes:
        await send_message(session, chat_id, "📭 У тебя нет заметок.\nСначала создай заметку: /new")
        return
    text = "⏰ Для какой заметки создать напоминание?\nВведи номер заметки:\n\n"
    for note in notes:
        preview = note["text"][:60] + ("..." if len(note["text"]) > 60 else "")
        text += f"#{note['id']} — {preview}\n"
    user_states[chat_id] = STATE_REMIND_NOTE
    await send_message(session, chat_id, text)
 
async def handle_reminders_list(session, chat_id: int) -> None:
    reminders = db.get_reminders(chat_id)
    if not reminders:
        await send_message(session, chat_id,
            "📭 У тебя нет активных напоминаний.\n"
            "Создай через /remind или кнопку ⏰ под заметкой."
        )
        return
    text = "📅 *Активные напоминания:*\n\n"
    for r in reminders:
        preview = r["note_text"][:60] + ("..." if len(r["note_text"]) > 60 else "")
        text += f"⏰ {r['remind_at']} — Заметка #{r['note_id']}\n_{preview}_\n\n"
    await send_message(session, chat_id, text)
 
 
async def handle_text(session, chat_id: int, text: str) -> None:
    state = user_states.get(chat_id)
 
    if state == STATE_NEW:
        note_id = db.add_note(chat_id, text)
        user_states.pop(chat_id)
        await send_message(session, chat_id,
            f"✅ Заметка #{note_id} сохранена!\n\n📋 /list — посмотреть все заметки")
 
    elif state == STATE_SEARCH:
        notes = db.search_notes(chat_id, text)
        user_states.pop(chat_id)
        if not notes:
            await send_message(session, chat_id, f"🔎 По запросу «{text}» ничего не найдено.")
        else:
            await send_message(session, chat_id, f"🔎 Найдено заметок: {len(notes)}")
            for note in notes:
                preview = note["text"][:200] + ("..." if len(note["text"]) > 200 else "")
                msg = f"📝 *Заметка #{note['id']}*\n🕐 {note['created_at']}\n\n{preview}"
                await send_message(session, chat_id, msg, note_keyboard(note["id"]))
 
    elif state == STATE_EDIT:
        note_id = user_data.get(chat_id, {}).get("editing_note_id")
        user_states.pop(chat_id)
        user_data.pop(chat_id, None)
        if db.update_note(chat_id, note_id, text):
            await send_message(session, chat_id, f"✅ Заметка #{note_id} обновлена!")
        else:
            await send_message(session, chat_id, "❌ Не удалось обновить заметку.")
 
    elif state == STATE_REMIND_NOTE:
        if not text.isdigit():
            await send_message(session, chat_id, "❌ Введи номер заметки цифрами.")
            return
        note_id = int(text)
        note = db.get_note(chat_id, note_id)
        if not note:
            await send_message(session, chat_id, f"❌ Заметка #{note_id} не найдена.")
            return
        user_states[chat_id] = STATE_REMIND_TIME
        user_data[chat_id]   = {"remind_note_id": note_id}
        await send_message(session, chat_id,
            f"📝 Заметка #{note_id} выбрана.\n\n"
            "⏰ Введи дату и время напоминания в формате:\n"
            "*ДД.ММ.ГГГГ ЧЧ:ММ*\n\n"
            "Например: `25.12.2025 18:00`"
        )
 
    elif state == STATE_REMIND_TIME:
        note_id = user_data.get(chat_id, {}).get("remind_note_id")
        try:
            remind_at = datetime.strptime(text.strip(), "%d.%m.%Y %H:%M")
            if remind_at <= datetime.now():
                await send_message(session, chat_id,
                    "❌ Это время уже прошло. Введи будущую дату и время.")
                return
            db.add_reminder(chat_id, note_id, remind_at)
            user_states.pop(chat_id)
            user_data.pop(chat_id, None)
            await send_message(session, chat_id,
                f"✅ Напоминание установлено!\n\n"
                f"📝 Заметка #{note_id}\n"
                f"⏰ {remind_at.strftime('%d.%m.%Y в %H:%M')}"
            )
        except ValueError:
            await send_message(session, chat_id,
                "❌ Неверный формат. Попробуй ещё раз:\n`ДД.ММ.ГГГГ ЧЧ:ММ`\n\nНапример: `25.12.2025 18:00`")
 
    else:
        db.ensure_user(chat_id)
        note_id = db.add_note(chat_id, text)
        await send_message(session, chat_id,
            f"💾 Сохранено как заметка #{note_id}!\n📋 /list — посмотреть все заметки")
 
 
async def handle_callback(session, callback: dict) -> None:
    callback_id = callback["id"]
    chat_id     = callback["from"]["id"]
    message_id  = callback["message"]["message_id"]
    data        = callback.get("data", "")
 
    await answer_callback(session, callback_id)
 
    if data.startswith("delete_"):
        note_id = int(data.split("_")[1])
        db.delete_note(chat_id, note_id)
        await edit_message(session, chat_id, message_id, f"🗑 Заметка #{note_id} удалена.")
 
    elif data.startswith("edit_"):
        note_id = int(data.split("_")[1])
        user_states[chat_id] = STATE_EDIT
        user_data[chat_id]   = {"editing_note_id": note_id}
        await edit_message(session, chat_id, message_id,
            f"✏️ Редактируешь заметку #{note_id}.\nНапиши новый текст или /cancel для отмены.")
 
    elif data.startswith("remind_"):
        note_id = int(data.split("_")[1])
        user_states[chat_id] = STATE_REMIND_TIME
        user_data[chat_id]   = {"remind_note_id": note_id}
        await edit_message(session, chat_id, message_id,
            f"⏰ Напоминание для заметки #{note_id}.\n\n"
            f"Введи дату и время в формате:\nДД.ММ.ГГГГ ЧЧ:ММ\n\nНапример: 25.12.2025 18:00"
        )

 
async def reminder_loop(session: aiohttp.ClientSession) -> None:
    logger.info("Планировщик напоминаний запущен...")
    while True:
        try:
            due = db.get_due_reminders()
            for r in due:
                text = (
                    f"⏰ *Напоминание!*\n\n"
                    f"📝 *Заметка #{r['note_id']}*\n\n"
                    f"{r['note_text']}"
                )
                await send_message(session, r["chat_id"], text)
                db.mark_reminder_sent(r["id"])
                logger.info(f"Напоминание #{r['id']} отправлено пользователю {r['chat_id']}")
        except Exception as e:
            logger.error(f"Ошибка в планировщике: {e}")
        await asyncio.sleep(30)  # Проверяем каждые 30 секунд
 
async def process_update(session, update: dict) -> None:
    try:
        if "callback_query" in update:
            await handle_callback(session, update["callback_query"])
            return
 
        message = update.get("message")
        if not message:
            return
 
        chat_id    = message["chat"]["id"]
        first_name = message.get("from", {}).get("first_name", "")
        text       = message.get("text", "")
 
        if not text:
            return
 
        commands = {
            "/start":     lambda: handle_start(session, chat_id, first_name),
            "/help":      lambda: handle_help(session, chat_id),
            "/new":       lambda: handle_new(session, chat_id),
            "/list":      lambda: handle_list(session, chat_id),
            "/search":    lambda: handle_search(session, chat_id),
            "/cancel":    lambda: handle_cancel(session, chat_id),
            "/remind":    lambda: handle_remind_command(session, chat_id),
            "/reminders": lambda: handle_reminders_list(session, chat_id),
        }
 
        handler = commands.get(text)
        if handler:
            await handler()
        else:
            await handle_text(session, chat_id, text)
 
    except Exception as e:
        logger.error(f"Ошибка при обработке update: {e}")
 
async def main() -> None:
    offset = 0
    logger.info("Бот запущен...")
 
    async with aiohttp.ClientSession() as session:
        # Запускаем планировщик напоминаний параллельно с polling
        asyncio.create_task(reminder_loop(session))
 
        while True:
            try:
                result = await api_call(session, "getUpdates", offset=offset, timeout=30)
                updates = result.get("result", [])
                for update in updates:
                    offset = update["update_id"] + 1
                    asyncio.create_task(process_update(session, update))
            except Exception as e:
                logger.error(f"Ошибка polling: {e}")
                await asyncio.sleep(3)
 
if __name__ == "__main__":
    asyncio.run(main())