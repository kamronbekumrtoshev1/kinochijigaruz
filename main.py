import logging
import asyncio
import sqlite3
import random
from datetime import datetime, timedelta
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import Command, CommandObject
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.utils.keyboard import InlineKeyboardBuilder, ReplyKeyboardBuilder
from aiogram.types import (
    InlineKeyboardButton, 
    KeyboardButton,
    ReplyKeyboardRemove,
    CallbackQuery,
    Message,
    ReplyKeyboardMarkup
)

# --- SOZLAMALAR ---
TOKEN = "8324964241:AAFa9mpKV1axHCd4ylAUKEOa0Y9DdD_nAYU"
CHANNELS = ["@keraklibotim"] 
ADMIN_ID = 6053179118 

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

# --- FSM (STATES) ---
class AdminStates(StatesGroup):
    waiting_for_movie_data = State()
    waiting_for_ad_text = State()
    waiting_for_ban_id = State()
    waiting_for_unban_id = State()
    waiting_for_search_id = State()

# --- MA'LUMOTLAR BAZASI (SQLITE) ---

def init_db():
    with sqlite3.connect("bot_database.db") as conn:
        cursor = conn.cursor()
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                username TEXT,
                full_name TEXT,
                joined_at TEXT,
                is_banned INTEGER DEFAULT 0,
                phone_number TEXT
            )
        """)
        try:
            cursor.execute("ALTER TABLE users ADD COLUMN phone_number TEXT")
        except:
            pass

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS movies (
                movie_id INTEGER PRIMARY KEY,
                title TEXT,
                year INTEGER,
                url TEXT,
                created_at TEXT
            )
        """)
        
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS favorites (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                movie_id INTEGER,
                UNIQUE(user_id, movie_id)
            )
        """)
        conn.commit()

def add_or_update_user(user_id, username, full_name):
    with sqlite3.connect("bot_database.db") as conn:
        cursor = conn.cursor()
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        cursor.execute("""
            INSERT INTO users (user_id, username, full_name, joined_at, is_banned) 
            VALUES (?, ?, ?, ?, 0)
            ON CONFLICT(user_id) DO UPDATE SET 
                username = excluded.username,
                full_name = excluded.full_name
        """, (user_id, username, full_name, now))
        conn.commit()

def save_phone(user_id, phone):
    with sqlite3.connect("bot_database.db") as conn:
        cursor = conn.cursor()
        cursor.execute("UPDATE users SET phone_number = ? WHERE user_id = ?", (phone, user_id))
        conn.commit()

def get_user(user_id):
    with sqlite3.connect("bot_database.db") as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM users WHERE user_id = ?", (user_id,))
        return cursor.fetchone()

def update_ban_status(user_id, status):
    with sqlite3.connect("bot_database.db") as conn:
        cursor = conn.cursor()
        cursor.execute("UPDATE users SET is_banned = ? WHERE user_id = ?", (status, user_id))
        conn.commit()

def get_full_stats():
    with sqlite3.connect("bot_database.db") as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT COUNT(*) FROM users")
        total_users = cursor.fetchone()[0]
        cursor.execute("SELECT COUNT(*) FROM movies")
        total_movies = cursor.fetchone()[0]
        cursor.execute("SELECT COUNT(*) FROM users WHERE is_banned = 1")
        banned_users = cursor.fetchone()[0]
        
        today = datetime.now().strftime("%Y-%m-%d")
        cursor.execute("SELECT COUNT(*) FROM users WHERE joined_at LIKE ?", (f"{today}%",))
        today_users = cursor.fetchone()[0]
        
        return total_users, total_movies, banned_users, today_users

def get_all_usersdata():
    with sqlite3.connect("bot_database.db") as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT user_id, full_name FROM users")
        return cursor.fetchall()

def add_movie_to_db(m_id, title, year, url):
    with sqlite3.connect("bot_database.db") as conn:
        cursor = conn.cursor()
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        try:
            cursor.execute("INSERT INTO movies (movie_id, title, year, url, created_at) VALUES (?, ?, ?, ?, ?)", 
                           (m_id, title, year, url, now))
            conn.commit()
            return True
        except:
            return False

def get_random_movie():
    with sqlite3.connect("bot_database.db") as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM movies ORDER BY RANDOM() LIMIT 1")
        return cursor.fetchone()

def get_movie(m_id):
    with sqlite3.connect("bot_database.db") as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM movies WHERE movie_id = ?", (m_id,))
        return cursor.fetchone()

def get_all_users_list():
    with sqlite3.connect("bot_database.db") as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT user_id FROM users WHERE is_banned = 0")
        return [row[0] for row in cursor.fetchall()]

def add_to_favorites(user_id, movie_id):
    with sqlite3.connect("bot_database.db") as conn:
        cursor = conn.cursor()
        try:
            cursor.execute("INSERT INTO favorites (user_id, movie_id) VALUES (?, ?)", (user_id, movie_id))
            conn.commit()
            return True
        except:
            return False

def get_favorites(user_id):
    with sqlite3.connect("bot_database.db") as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT m.movie_id, m.title, m.year 
            FROM favorites f 
            JOIN movies m ON f.movie_id = m.movie_id 
            WHERE f.user_id = ?
        """, (user_id,))
        return cursor.fetchall()

init_db()

bot = Bot(token=TOKEN)
dp = Dispatcher(storage=MemoryStorage())

# --- MIDDLEWARE ---
@dp.message.outer_middleware()
async def ban_check_middleware(handler, event, data):
    if isinstance(event, Message):
        user = get_user(event.from_user.id)
        if user and user[4] == 1:
            await event.answer("🚫 Siz ushbu botdan foydalanishdan chetlatilgansiz!")
            return
    return await handler(event, data)

# --- FUNKSIYALAR ---
async def is_subscribed(user_id: int):
    if user_id == ADMIN_ID: return True
    for ch in CHANNELS:
        try:
            member = await bot.get_chat_member(chat_id=ch, user_id=user_id)
            if member.status in ["left", "kicked"]: return False
        except: return False
    return True

async def has_profile_photo(user_id: int):
    try:
        photos = await bot.get_user_profile_photos(user_id, limit=1)
        if photos and photos.total_count > 0:
            return True
        return False
    except Exception as e:
        logging.error(f"Avatar check error: {e}")
        return True

def main_menu(user_id: int):
    kb = ReplyKeyboardBuilder()
    kb.row(KeyboardButton(text="🎬 Tasodifiy film"), KeyboardButton(text="⏰ Keyinroq ko'raman"))
    kb.row(KeyboardButton(text="📊 Statistika"), KeyboardButton(text="❓ Yordam"))
    if user_id == ADMIN_ID:
        kb.row(KeyboardButton(text="⚙️ Admin Panel"))
    return kb.as_markup(resize_keyboard=True)

def phone_request_menu():
    kb = ReplyKeyboardBuilder()
    kb.row(KeyboardButton(text="📱 Telefon raqamni yuborish", request_contact=True))
    return kb.as_markup(resize_keyboard=True, one_time_keyboard=True)

def admin_panel_menu():
    kb = ReplyKeyboardBuilder()
    kb.row(KeyboardButton(text="➕ Kino qo'shish"), KeyboardButton(text="📢 Reklama yuborish"))
    kb.row(KeyboardButton(text="🚫 Bloklash"), KeyboardButton(text="🔓 Blokdan ochish"))
    kb.row(KeyboardButton(text="👥 Foydalanuvchilar ro'yxati"), KeyboardButton(text="🔍 Foydalanuvchini qidirish"))
    kb.row(KeyboardButton(text="📊 Batafsil Statistika"), KeyboardButton(text="🔙 Chiqish"))
    kb.adjust(2)
    return kb.as_markup(resize_keyboard=True)

# --- FOYDALANUVCHI QISMI ---

@dp.message(Command("start"))
async def cmd_start(message: Message):
    add_or_update_user(message.from_user.id, message.from_user.username, message.from_user.full_name)
    
    if not await has_profile_photo(message.from_user.id):
        return await message.answer("🖼 Botdan foydalanish uchun iltimos profil rasm (avatar) o'rnating va qayta /start bosing!\n(Eslatma: Profilingiz 'Privacy' sozlamalarida rasmingiz hammaga ko'rinadigan bo'lishi kerak)")

    if not await is_subscribed(message.from_user.id):
        builder = InlineKeyboardBuilder()
        for ch in CHANNELS:
            builder.row(InlineKeyboardButton(text="📢 Kanalga a'zo bo'lish", url=f"https://t.me/{ch[1:]}"))
        builder.row(InlineKeyboardButton(text="✅ Tasdiqlash", callback_data="check_sub_final"))
        return await message.answer("👋 Xush kelibsiz! Botdan foydalanish uchun quyidagi kanalga a'zo bo'ling:", reply_markup=builder.as_markup())
    
    user = get_user(message.from_user.id)
    if not user or not user[5]:
        return await message.answer("⚠️ Botdan to'liq foydalanish uchun telefon raqamingizni yuboring:", reply_markup=phone_request_menu())

    await message.answer("🎬 Kino kodini yuboring yoki menyudan foydalaning:", reply_markup=main_menu(message.from_user.id))

@dp.callback_query(F.data == "check_sub_final")
async def cb_check_sub(call: CallbackQuery):
    if not await has_profile_photo(call.from_user.id):
        return await call.answer("❌ Profilingizda rasm bo'lishi shart!", show_alert=True)

    if await is_subscribed(call.from_user.id):
        add_or_update_user(call.from_user.id, call.from_user.username, call.from_user.full_name)
        user = get_user(call.from_user.id)
        if not user or not user[5]:
            await call.message.delete()
            await call.message.answer("✅ Obuna tasdiqlandi! Endi pastdagi tugma orqali telefon raqamingizni yuboring:", reply_markup=phone_request_menu())
        else:
            await call.message.delete()
            await call.message.answer("🎬 Kino kodini yuboring:", reply_markup=main_menu(call.from_user.id))
    else:
        await call.answer("❌ Hali a'zo bo'lmagansiz!", show_alert=True)

@dp.message(F.contact)
async def contact_handler(message: Message):
    if message.contact.user_id != message.from_user.id:
        return await message.answer("❌ Bu sizning telefon raqamingiz emas! Iltimos, o'z raqamingizni yuboring.")
    
    save_phone(message.from_user.id, message.contact.phone_number)
    await message.answer("✅ Rahmat! Telefon raqamingiz tasdiqlandi.", reply_markup=ReplyKeyboardRemove())
    await message.answer("🎬 Endi botdan to'liq foydalanishingiz mumkin:", reply_markup=main_menu(message.from_user.id))

@dp.message(F.text == "🎬 Tasodifiy film")
async def btn_random(message: Message):
    if not await has_profile_photo(message.from_user.id):
        return await message.answer("🖼 Iltimos profil rasm o'rnating!")
    if not await is_subscribed(message.from_user.id): return
    
    movie = get_random_movie()
    if movie:
        kb = InlineKeyboardBuilder()
        kb.row(InlineKeyboardButton(text="Tomosha qilish 📥", url=movie[3]))
        kb.row(InlineKeyboardButton(text="⏰ Keyinroq ko'raman", callback_data=f"fav_{movie[0]}"))
        await message.answer(f"🎲 **Siz uchun tasodifiy film:**\n\n🎬 Nomi: {movie[1]}\n📅 Yili: {movie[2]}\n🆔 Kodi: `{movie[0]}`", 
                             reply_markup=kb.as_markup(), parse_mode="Markdown")
    else:
        await message.answer("😔 Bazada hozircha kinolar yo'q.")

@dp.message(F.text == "⏰ Keyinroq ko'raman")
async def btn_show_favorites(message: Message):
    if not await is_subscribed(message.from_user.id): return
    
    favs = get_favorites(message.from_user.id)
    if not favs:
        return await message.answer("📭 Sizda hali saqlangan kinolar yo'q.")
    
    text = "⏰ **Siz saqlagan kinolar ro'yxati:**\n\n"
    kb = InlineKeyboardBuilder()
    for m_id, title, year in favs:
        text += f"🔹 {title} ({year}) - Kod: `{m_id}`\n"
        kb.row(InlineKeyboardButton(text=f"🎬 {title}", callback_data=f"get_{m_id}"))
    
    await message.answer(text, reply_markup=kb.as_markup(), parse_mode="Markdown")

@dp.callback_query(F.data.startswith("fav_"))
async def cb_add_to_fav(call: CallbackQuery):
    m_id = int(call.data.split("_")[1])
    if add_to_favorites(call.from_user.id, m_id):
        await call.answer("✅ Ro'yxatga qo'shildi!", show_alert=True)
    else:
        await call.answer("ℹ️ Bu kino allaqachon ro'yxatingizda bor.", show_alert=True)

@dp.callback_query(F.data.startswith("get_"))
async def cb_get_movie_from_fav(call: CallbackQuery):
    m_id = int(call.data.split("_")[1])
    m = get_movie(m_id)
    if m:
        kb = InlineKeyboardBuilder()
        kb.add(InlineKeyboardButton(text="Tomosha qilish 📥", url=m[3]))
        await call.message.answer(f"🎬 **Kino:** {m[1]} ({m[2]})\n🆔 Kodi: `{m[0]}`", reply_markup=kb.as_markup(), parse_mode="Markdown")
        await call.answer()
    else:
        await call.answer("❌ Kino topilmadi.")

@dp.message(F.text == "📊 Statistika")
async def btn_stats(message: Message):
    total_u, total_m, _, _ = get_full_stats()
    await message.answer(f"📊 **Bot statistikasi:**\n\n👤 Foydalanuvchilar: {total_u}\n🎬 Kinolar: {total_m}\n📡 Holat: Onlayn ✅", parse_mode="Markdown")

@dp.message(F.text == "❓ Yordam")
async def btn_help(message: Message):
    await message.answer("❓ **Yordam kerakmi?**\n\n- Kino ko'rish uchun uning kodini yuboring.\n- Kodlarni kanallarimizdan topishingiz mumkin.\n- Muammo bo'lsa @kamronbekumrtoshevfront ga yozing.")

# --- ADMIN PANEL FUNKSIYALARI ---

@dp.message(F.text == "⚙️ Admin Panel", F.from_user.id == ADMIN_ID)
async def admin_entry(message: Message):
    await message.answer("🛠 Admin boshqaruv paneliga xush kelibsiz:", reply_markup=admin_panel_menu())

@dp.message(F.text == "📊 Batafsil Statistika", F.from_user.id == ADMIN_ID)
async def admin_detailed_stats(message: Message):
    total_u, total_m, banned_u, today_u = get_full_stats()
    text = (f"📈 **Kengaytirilgan statistika:**\n\n"
            f"👥 Jami foydalanuvchilar: {total_u}\n"
            f"🆕 Bugun qo'shilganlar: {today_u}\n"
            f"🎬 Jami kinolar: {total_m}\n"
            f"🚫 Bloklanganlar: {banned_u}")
    await message.answer(text)

@dp.message(F.text == "👥 Foydalanuvchilar ro'yxati", F.from_user.id == ADMIN_ID)
async def admin_users_list(message: Message):
    users = get_all_usersdata()
    if not users:
        return await message.answer("Bazada foydalanuvchilar yo'q.")
    text = "👥 **Foydalanuvchilar ro'yxati:**\n\n"
    for u in users[:50]:
        text += f"🆔 `{u[0]}` - {u[1]}\n"
    await message.answer(text, parse_mode="Markdown")

@dp.message(F.text == "➕ Kino qo'shish", F.from_user.id == ADMIN_ID)
async def admin_add_movie_start(message: Message, state: FSMContext):
    await message.answer("Kino ma'lumotlarini quyidagi formatda yuboring:\n\n`Kod | Nomi | Yili | Link`", parse_mode="Markdown")
    await state.set_state(AdminStates.waiting_for_movie_data)

@dp.message(AdminStates.waiting_for_movie_data)
async def admin_add_movie_process(message: Message, state: FSMContext):
    try:
        data = message.text.split("|")
        m_id, title, year, url = int(data[0].strip()), data[1].strip(), int(data[2].strip()), data[3].strip()
        if add_movie_to_db(m_id, title, year, url):
            await message.answer(f"✅ Kino muvaffaqiyatli qo'shildi!\n🎬 {title} ({year})")
        else:
            await message.answer("❌ Xato: Bu kod bazada mavjud.")
    except:
        await message.answer("❌ Noto'g'ri format.")
    await state.clear()

@dp.message(F.text == "🚫 Bloklash", F.from_user.id == ADMIN_ID)
async def admin_ban_start(message: Message, state: FSMContext):
    await message.answer("Bloklamoqchi bo'lgan foydalanuvchi ID raqamini yuboring:")
    await state.set_state(AdminStates.waiting_for_ban_id)

@dp.message(AdminStates.waiting_for_ban_id)
async def admin_ban_process(message: Message, state: FSMContext):
    if message.text.isdigit():
        update_ban_status(int(message.text), 1)
        await message.answer(f"🚫 Foydalanuvchi {message.text} bloklandi.")
    await state.clear()

@dp.message(F.text == "🔓 Blokdan ochish", F.from_user.id == ADMIN_ID)
async def admin_unban_start(message: Message, state: FSMContext):
    await message.answer("Blokdan ochmoqchi bo'lgan foydalanuvchi ID raqamini yuboring:")
    await state.set_state(AdminStates.waiting_for_unban_id)

@dp.message(AdminStates.waiting_for_unban_id)
async def admin_unban_process(message: Message, state: FSMContext):
    if message.text.isdigit():
        update_ban_status(int(message.text), 0)
        await message.answer(f"🔓 Foydalanuvchi {message.text} blokdan ochildi.")
    else:
        await message.answer("❌ Iltimos faqat raqamlardan iborat ID yuboring.")
    await state.clear()

@dp.message(F.text == "🔍 Foydalanuvchini qidirish", F.from_user.id == ADMIN_ID)
async def admin_search_start(message: Message, state: FSMContext):
    await message.answer("Foydalanuvchi ID raqamini yuboring:")
    await state.set_state(AdminStates.waiting_for_search_id)

@dp.message(AdminStates.waiting_for_search_id)
async def admin_search_process(message: Message, state: FSMContext):
    """Admin panelda foydalanuvchini qidirish va rasmini yuborish"""
    if message.text.isdigit():
        uid = int(message.text)
        user_db = get_user(uid)
        
        if user_db:
            status = "Bloklangan 🚫" if user_db[4] == 1 else "Faol ✅"
            info_text = (f"🔍 **Foydalanuvchi topildi:**\n\n"
                        f"🆔 ID: `{user_db[0]}`\n"
                        f"👤 Ism: {user_db[2]}\n"
                        f"🌐 Username: @{user_db[1] if user_db[1] else 'Mavjud emas'}\n"
                        f"🛡 Holat: {status}\n"
                        f"📞 Tel: {user_db[5] if user_db[5] else 'Yuborilmagan'}\n"
                        f"📅 Qo'shilgan: {user_db[3]}")
            
            # Profil rasmini olishga harakat qilamiz
            try:
                photos = await bot.get_user_profile_photos(uid, limit=1)
                if photos and photos.total_count > 0:
                    # Agar rasm bo'lsa, rasm bilan birga ma'lumotni yuboramiz
                    await message.answer_photo(
                        photo=photos.photos[0][-1].file_id,
                        caption=info_text,
                        parse_mode="Markdown"
                    )
                else:
                    # Agar rasm bo'lmasa, faqat matnni yuboramiz
                    await message.answer(f"🖼 (Profil rasmi yo'q yoki yopiq)\n\n{info_text}", parse_mode="Markdown")
            except Exception as e:
                # Xatolik bo'lsa ham matnni yuboramiz
                await message.answer(f"⚠️ Rasm yuklashda xatolik (Profilingiz yopiq bo'lishi mumkin).\n\n{info_text}", parse_mode="Markdown")
        else:
            await message.answer("❌ Bazada bunday ID ga ega foydalanuvchi topilmadi.")
    else:
        await message.answer("❌ Iltimos faqat ID raqamini yuboring.")
    await state.clear()

@dp.message(F.text == "📢 Reklama yuborish", F.from_user.id == ADMIN_ID)
async def admin_ad_start(message: Message, state: FSMContext):
    await message.answer("Reklama xabarini yuboring:")
    await state.set_state(AdminStates.waiting_for_ad_text)

@dp.message(AdminStates.waiting_for_ad_text)
async def admin_ad_process(message: Message, state: FSMContext):
    users = get_all_users_list()
    for uid in users:
        try:
            await message.copy_to(chat_id=uid)
            await asyncio.sleep(0.05)
        except: pass
    await message.answer("✅ Reklama yuborildi.")
    await state.clear()

@dp.message(F.text == "🔙 Chiqish")
async def admin_exit(message: Message):
    await message.answer("Asosiy menyuga qaytdingiz.", reply_markup=main_menu(message.from_user.id))

@dp.message(F.text.regexp(r'^\d+$'))
async def movie_search_handler(message: Message):
    if not await has_profile_photo(message.from_user.id):
        return await message.answer("🖼 Botdan foydalanish uchun iltimos profil rasm o'rnating!")
    
    if not await is_subscribed(message.from_user.id): return
    
    user = get_user(message.from_user.id)
    if not user or not user[5]:
        return await message.answer("⚠️ Botdan foydalanish uchun telefon raqamingizni yuboring:", reply_markup=phone_request_menu())
    
    m = get_movie(int(message.text))
    if m:
        kb = InlineKeyboardBuilder()
        kb.row(InlineKeyboardButton(text="Tomosha qilish 📥", url=m[3]))
        kb.row(InlineKeyboardButton(text="⏰ Keyinroq ko'raman", callback_data=f"fav_{m[0]}"))
        await message.answer(f"🎬 **Kino topildi!**\n\n📌 Nomi: {m[1]}\n📅 Yili: {m[2]}", reply_markup=kb.as_markup(), parse_mode="Markdown")
    else:
        await message.answer("❌ Kino topilmadi.")

async def main():
    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())