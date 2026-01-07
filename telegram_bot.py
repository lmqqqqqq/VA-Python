import asyncio
import json
import os
import re
import subprocess
import webbrowser
from datetime import datetime
from io import BytesIO
import httpx
import feedparser
import mss
import mss.tools
import screen_brightness_control as sbc
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, MessageHandler, CallbackQueryHandler, filters, ContextTypes
from groq import Groq
from gtts import gTTS
import pygame
from number_parser import parse_number
import uuid

# Импорт системы синхронизации
from sync_messages import message_sync

# Загрузка переменных окружения
from dotenv import load_dotenv
load_dotenv()

# Конфигурация
TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN", "7893818636:AAHlorSEIai_GV4NYYW6FcjkSnAQ3zyuD7I")
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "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")

# Инициализация клиентов
groq_client = Groq(api_key=GROQ_API_KEY)

# Инициализация pygame для озвучки
try:
    pygame.mixer.init()
    MIXER_AVAILABLE = True
except:
    MIXER_AVAILABLE = False

# Папки для файлов
SCREENSHOTS_DIR = "screenshots"
CHAT_HISTORY_DIR = "chat_history"

# Создание папок если не существуют
os.makedirs(SCREENSHOTS_DIR, exist_ok=True)
os.makedirs(CHAT_HISTORY_DIR, exist_ok=True)

class TelegramAssistant:
    def __init__(self):
        self.user_chats = {}  # Хранение чатов пользователей
        
    def get_chat_filename(self, user_id, chat_id):
        return os.path.join(CHAT_HISTORY_DIR, f"telegram_{user_id}_{chat_id}.json")
    
    def save_message(self, user_id, chat_id, sender, text, is_user=True):
        """Сохраняет сообщение в историю чата"""
        filename = self.get_chat_filename(user_id, chat_id)
        
        try:
            if os.path.exists(filename):
                with open(filename, "r", encoding="utf-8") as f:
                    history = json.load(f)
            else:
                history = []
            
            history.append({
                "sender": sender,
                "text": text,
                "is_user": is_user,
                "timestamp": datetime.now().strftime("%H:%M")
            })
            
            with open(filename, "w", encoding="utf-8") as f:
                json.dump(history, f, ensure_ascii=False, indent=2)
            
            # Синхронизируем с GUI
            message_sync.add_telegram_message(user_id, chat_id, sender, text, is_user)
                
        except Exception as e:
            print(f"Ошибка сохранения сообщения: {e}")
    
    def load_chat_history(self, user_id, chat_id, limit=10):
        """Загружает историю чата"""
        filename = self.get_chat_filename(user_id, chat_id)
        
        try:
            if os.path.exists(filename):
                with open(filename, "r", encoding="utf-8") as f:
                    history = json.load(f)
                return history[-limit:] if limit else history
        except Exception as e:
            print(f"Ошибка загрузки истории: {e}")
        
        return []
    
    def create_new_chat(self, user_id):
        """Создает новый чат для пользователя"""
        chat_id = str(uuid.uuid4())
        self.user_chats[user_id] = chat_id
        return chat_id
    
    def get_current_chat(self, user_id):
        """Получает текущий чат пользователя"""
        if user_id not in self.user_chats:
            self.create_new_chat(user_id)
        return self.user_chats[user_id]
    
    async def get_groq_response(self, prompt, user_id, chat_id):
        """Получает ответ от Groq API"""
        if not groq_client:
            return "Ошибка: сервис временно недоступен"
        
        try:
            # Загружаем историю для контекста
            history = self.load_chat_history(user_id, chat_id, limit=5)
            messages = [{
                "role": "system",
                "content": "Ты - голосовой помощник в Telegram. Отвечай кратко, с юмором и на русском языке. Максимум 2-3 предложения."
            }]
            
            # Добавляем историю
            for msg in history:
                role = "user" if msg["is_user"] else "assistant"
                messages.append({
                    "role": role,
                    "content": msg["text"]
                })
            
            # Добавляем текущий запрос
            messages.append({
                "role": "user",
                "content": prompt
            })
            
            chat_completion = groq_client.chat.completions.create(
                messages=messages,
                model="compound-beta-mini",
                temperature=1,
                max_tokens=1024
            )
            return chat_completion.choices[0].message.content
        except Exception as e:
            return f"Ошибка API: {str(e)}"
    
    def extract_number(self, text):
        """Извлекает число из текста"""
        try:
            return parse_number(text, language='ru')
        except:
            return None
    
    async def set_volume(self, level):
        """Устанавливает громкость системы"""
        try:
            level = max(0, min(100, int(level)))
            volume_value = int(level * 655.35)
            nircmd_path = os.path.join(os.getcwd(), "nircmd.exe")
            subprocess.call([nircmd_path, "setsysvolume", str(volume_value)])
            return f"Громкость установлена на {level}%"
        except Exception as e:
            return f"Ошибка установки громкости: {e}"
    
    async def set_brightness(self, value):
        """Устанавливает яркость экрана"""
        try:
            sbc.set_brightness(value)
            return f"Яркость установлена на {value}%"
        except Exception as e:
            return f"Ошибка установки яркости: {e}"
    
    async def take_screenshot(self):
        """Создает скриншот экрана"""
        try:
            timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
            filename = os.path.join(SCREENSHOTS_DIR, f"screenshot_{timestamp}.png")
            
            with mss.mss() as sct:
                sct.shot(output=filename)
            
            return True, filename
        except Exception as e:
            return False, str(e)
    
    def get_weather(self, city="Витебск", days=3):
        """Получает информацию о погоде"""
        try:
            url = f"https://api.open-meteo.com/v1/forecast?latitude=53.9&longitude=27.57&current_weather=true&daily=temperature_2m_max,temperature_2m_min,windspeed_10m_max&timezone=auto&forecast_days={days}"
            response = httpx.get(url).json()
            
            current = response["current_weather"]
            current_weather = f"Сейчас в {city} {current['temperature']}°C, ветер {current['windspeed']} м/с\n"
            
            forecast = "Прогноз на следующие дни:\n"
            for i in range(days):
                date = response["daily"]["time"][i]
                max_temp = response["daily"]["temperature_2m_max"][i]
                min_temp = response["daily"]["temperature_2m_min"][i]
                max_wind = response["daily"]["windspeed_10m_max"][i]
                forecast += f"{date}: от {min_temp}°C до {max_temp}°C, ветер до {max_wind} м/с\n"
                
            return current_weather + forecast
        except Exception as e:
            return f"Ошибка получения погоды: {e}"
    
    def get_news(self):
        """Получает последние новости"""
        try:
            feed = feedparser.parse("https://lenta.ru/rss/news")
            news = [item['title'] for item in feed['items'][:5]]
            return "\n".join([f"• {item}" for item in news])
        except Exception as e:
            return f"Ошибка получения новостей: {e}"
    
    def open_site(self, url):
        """Открывает сайт в браузере"""
        try:
            webbrowser.open(url)
            return f"Открываю {url}"
        except Exception as e:
            return f"Ошибка открытия сайта: {e}"
    
    def open_app(self, app_name):
        """Открывает приложение"""
        app_commands = {
            "калькулятор": "calc.exe",
            "блокнот": "notepad.exe",
            "проводник": "explorer.exe",
            "word": "winword.exe",
            "excel": "excel.exe",
        }
        
        if app_name.lower() in app_commands:
            try:
                subprocess.Popen(app_commands[app_name.lower()])
                return f"Запускаю {app_name}"
            except Exception as e:
                return f"Ошибка запуска приложения: {e}"
        else:
            return f"Не знаю как открыть '{app_name}'"
    
    async def create_voice_message(self, text):
        """Создает голосовое сообщение из текста"""
        if not MIXER_AVAILABLE:
            return None
            
        try:
            tts = gTTS(text=text, lang='ru', slow=False)
            fp = BytesIO()
            tts.write_to_fp(fp)
            fp.seek(0)
            return fp
        except Exception as e:
            print(f"Ошибка создания голосового сообщения: {e}")
            return None

# Создаем экземпляр помощника
assistant = TelegramAssistant()

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик команды /start"""
    user_id = update.effective_user.id
    chat_id = assistant.create_new_chat(user_id)
    
    welcome_text = (
        "🤖 Привет! Я ваш голосовой помощник в Telegram!\n\n"
        "📋 Что я умею:\n"
        "• Отвечать на вопросы с помощью ИИ\n"
        "• Делать скриншоты экрана\n"
        "• Показывать погоду и новости\n"
        "• Управлять громкостью и яркостью\n"
        "• Открывать сайты и приложения\n"
        "• Искать в Google/YouTube\n\n"
        "💡 Просто напишите мне что-нибудь или используйте команды:\n"
        "/help - показать все команды\n"
        "/weather - погода\n"
        "/news - новости\n"
        "/screenshot - скриншот\n"
        "/volume - управление громкостью\n"
        "/brightness - управление яркостью"
    )
    
    keyboard = [
        [InlineKeyboardButton("🌤️ Погода", callback_data="weather")],
        [InlineKeyboardButton("📰 Новости", callback_data="news")],
        [InlineKeyboardButton("📸 Скриншот", callback_data="screenshot")],
        [InlineKeyboardButton("🎵 Музыка", callback_data="music")],
        [InlineKeyboardButton("🔍 Поиск", callback_data="search")],
        [InlineKeyboardButton("⚙️ Настройки", callback_data="settings")]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await update.message.reply_text(welcome_text, reply_markup=reply_markup)
    assistant.save_message(user_id, chat_id, "Пользователь", "/start", True)
    assistant.save_message(user_id, chat_id, "Ассистент", welcome_text, False)

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик команды /help"""
    help_text = (
        "📚 Доступные команды:\n\n"
        "🔹 Основные команды:\n"
        "/start - начать работу\n"
        "/help - показать эту справку\n"
        "/newchat - создать новый чат\n\n"
        "🔹 Информация:\n"
        "/weather - показать погоду\n"
        "/news - показать новости\n\n"
        "🔹 Управление системой:\n"
        "/screenshot - сделать скриншот\n"
        "/volume [0-100] - установить громкость\n"
        "/brightness [0-100] - установить яркость\n\n"
        "🔹 Поиск и открытие:\n"
        "/search [запрос] - поиск в Google\n"
        "/youtube [запрос] - поиск на YouTube\n"
        "/open [сайт/приложение] - открыть\n\n"
        "💡 Вы также можете просто написать мне любой вопрос!"
    )
    
    await update.message.reply_text(help_text)

async def new_chat(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик команды /newchat"""
    user_id = update.effective_user.id
    chat_id = assistant.create_new_chat(user_id)
    
    await update.message.reply_text("✅ Создан новый чат! История предыдущего чата сохранена.")

async def weather_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик команды /weather"""
    user_id = update.effective_user.id
    chat_id = assistant.get_current_chat(user_id)
    
    weather = assistant.get_weather()
    await update.message.reply_text(f"🌤️ {weather}")
    
    assistant.save_message(user_id, chat_id, "Пользователь", "/weather", True)
    assistant.save_message(user_id, chat_id, "Ассистент", weather, False)

async def news_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик команды /news"""
    user_id = update.effective_user.id
    chat_id = assistant.get_current_chat(user_id)
    
    news = assistant.get_news()
    await update.message.reply_text(f"📰 Последние новости:\n\n{news}")
    
    assistant.save_message(user_id, chat_id, "Пользователь", "/news", True)
    assistant.save_message(user_id, chat_id, "Ассистент", news, False)

async def screenshot_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик команды /screenshot"""
    user_id = update.effective_user.id
    chat_id = assistant.get_current_chat(user_id)
    
    await update.message.reply_text("📸 Делаю скриншот...")
    
    success, result = await assistant.take_screenshot()
    if success:
        with open(result, 'rb') as photo:
            await update.message.reply_photo(photo, caption="📸 Скриншот готов!")
        response = "Скриншот успешно создан"
    else:
        await update.message.reply_text(f"❌ Ошибка: {result}")
        response = f"Ошибка создания скриншота: {result}"
    
    assistant.save_message(user_id, chat_id, "Пользователь", "/screenshot", True)
    assistant.save_message(user_id, chat_id, "Ассистент", response, False)

async def volume_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик команды /volume"""
    user_id = update.effective_user.id
    chat_id = assistant.get_current_chat(user_id)
    
    if context.args:
        try:
            level = int(context.args[0])
            result = await assistant.set_volume(level)
            await update.message.reply_text(f"🔊 {result}")
        except ValueError:
            await update.message.reply_text("❌ Укажите число от 0 до 100")
            return
    else:
        await update.message.reply_text("🔊 Укажите уровень громкости (0-100): /volume 50")
        return
    
    assistant.save_message(user_id, chat_id, "Пользователь", f"/volume {context.args[0]}", True)
    assistant.save_message(user_id, chat_id, "Ассистент", result, False)

async def brightness_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик команды /brightness"""
    user_id = update.effective_user.id
    chat_id = assistant.get_current_chat(user_id)
    
    if context.args:
        try:
            level = int(context.args[0])
            result = await assistant.set_brightness(level)
            await update.message.reply_text(f"💡 {result}")
        except ValueError:
            await update.message.reply_text("❌ Укажите число от 0 до 100")
            return
    else:
        await update.message.reply_text("💡 Укажите уровень яркости (0-100): /brightness 50")
        return
    
    assistant.save_message(user_id, chat_id, "Пользователь", f"/brightness {context.args[0]}", True)
    assistant.save_message(user_id, chat_id, "Ассистент", result, False)

async def search_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик команды /search"""
    user_id = update.effective_user.id
    chat_id = assistant.get_current_chat(user_id)
    
    if not context.args:
        await update.message.reply_text("🔍 Укажите что искать: /search погода")
        return
    
    query = " ".join(context.args)
    url = f"https://www.google.com/search?q={query}"
    
    result = assistant.open_site(url)
    await update.message.reply_text(f"🔍 {result}\n\nПоисковый запрос: {query}")
    
    assistant.save_message(user_id, chat_id, "Пользователь", f"/search {query}", True)
    assistant.save_message(user_id, chat_id, "Ассистент", result, False)

async def youtube_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик команды /youtube"""
    user_id = update.effective_user.id
    chat_id = assistant.get_current_chat(user_id)
    
    if not context.args:
        await update.message.reply_text("🎵 Укажите что искать: /youtube музыка")
        return
    
    query = " ".join(context.args)
    url = f"https://www.youtube.com/results?search_query={query}"
    
    result = assistant.open_site(url)
    await update.message.reply_text(f"🎵 {result}\n\nПоисковый запрос: {query}")
    
    assistant.save_message(user_id, chat_id, "Пользователь", f"/youtube {query}", True)
    assistant.save_message(user_id, chat_id, "Ассистент", result, False)

async def open_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик команды /open"""
    user_id = update.effective_user.id
    chat_id = assistant.get_current_chat(user_id)
    
    if not context.args:
        await update.message.reply_text("🔗 Укажите что открыть: /open google")
        return
    
    target = " ".join(context.args).lower()
    
    # Попробуем открыть сайт
    sites = {
        "youtube": "https://youtube.com",
        "ютуб": "https://youtube.com",
        "google": "https://google.com",
        "гугл": "https://google.com",
        "почту": "https://mail.google.com",
        "gmail": "https://mail.google.com",
        "яндекс": "https://yandex.ru",
        "вконтакте": "https://vk.com",
        "vk": "https://vk.com",
        "facebook": "https://facebook.com",
        "фейсбук": "https://facebook.com",
    }
    
    if target in sites:
        result = assistant.open_site(sites[target])
        await update.message.reply_text(f"🔗 {result}")
    else:
        # Попробуем открыть приложение
        result = assistant.open_app(target)
        await update.message.reply_text(f"🔗 {result}")
    
    assistant.save_message(user_id, chat_id, "Пользователь", f"/open {target}", True)
    assistant.save_message(user_id, chat_id, "Ассистент", result, False)

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик текстовых сообщений"""
    user_id = update.effective_user.id
    chat_id = assistant.get_current_chat(user_id)
    text = update.message.text.lower()
    
    # Сохраняем сообщение пользователя
    assistant.save_message(user_id, chat_id, "Пользователь", update.message.text, True)
    
    # Обработка специальных команд
    if "скриншот" in text or "снимок экрана" in text:
        await update.message.reply_text("📸 Делаю скриншот...")
        success, result = await assistant.take_screenshot()
        if success:
            with open(result, 'rb') as photo:
                await update.message.reply_photo(photo, caption="📸 Скриншот готов!")
            response = "Скриншот успешно создан"
        else:
            await update.message.reply_text(f"❌ Ошибка: {result}")
            response = f"Ошибка создания скриншота: {result}"
        
        assistant.save_message(user_id, chat_id, "Ассистент", response, False)
        return
    
    elif "погода" in text:
        weather = assistant.get_weather()
        await update.message.reply_text(f"🌤️ {weather}")
        assistant.save_message(user_id, chat_id, "Ассистент", weather, False)
        return
    
    elif "новости" in text:
        news = assistant.get_news()
        await update.message.reply_text(f"📰 Последние новости:\n\n{news}")
        assistant.save_message(user_id, chat_id, "Ассистент", news, False)
        return
    
    elif text.startswith("включи песню") or text.startswith("найди песню"):
        clean_query = re.sub(r'включи песню\s*|найди песню\s*', '', text, flags=re.IGNORECASE).strip()
        music_url = f"https://music.yandex.by/search?text={clean_query}"
        result = assistant.open_site(music_url)
        await update.message.reply_text(f"🎵 {result}\n\nПоисковый запрос: {clean_query}")
        assistant.save_message(user_id, chat_id, "Ассистент", result, False)
        return
    
    elif text.startswith("включи"):
        clean_query = re.sub(r'включи\s*', '', text, flags=re.IGNORECASE).strip()
        youtube_url = f"https://www.youtube.com/results?search_query={clean_query}"
        result = assistant.open_site(youtube_url)
        await update.message.reply_text(f"🎵 {result}\n\nПоисковый запрос: {clean_query}")
        assistant.save_message(user_id, chat_id, "Ассистент", result, False)
        return
    
    elif text.startswith("открой"):
        command = text.replace("открой", "").strip()
        sites = {
            "youtube": "https://youtube.com",
            "ютуб": "https://youtube.com",
            "google": "https://google.com",
            "гугл": "https://google.com",
            "почту": "https://mail.google.com",
            "gmail": "https://mail.google.com",
            "яндекс": "https://yandex.ru",
            "вконтакте": "https://vk.com",
            "vk": "https://vk.com",
            "facebook": "https://facebook.com",
            "фейсбук": "https://facebook.com",
        }
        
        if command in sites:
            result = assistant.open_site(sites[command])
        else:
            result = assistant.open_app(command)
        
        await update.message.reply_text(f"🔗 {result}")
        assistant.save_message(user_id, chat_id, "Ассистент", result, False)
        return
    
    elif text.startswith("найди"):
        clean_query = re.sub(r'найди\s*', '', text, flags=re.IGNORECASE).strip()
        google_url = f"https://www.google.com/search?q={clean_query}"
        result = assistant.open_site(google_url)
        await update.message.reply_text(f"🔍 {result}\n\nПоисковый запрос: {clean_query}")
        assistant.save_message(user_id, chat_id, "Ассистент", result, False)
        return
    
    elif "громкость" in text and "на" in text:
        match = re.search(r"громкость.*на\s*(.+)", text)
        if match:
            spoken = match.group(1)
            level = assistant.extract_number(spoken)
            if level is not None:
                result = await assistant.set_volume(level)
                await update.message.reply_text(f"🔊 {result}")
                assistant.save_message(user_id, chat_id, "Ассистент", result, False)
                return
    
    elif "яркость" in text and "на" in text:
        match = re.search(r"яркость.*на\s*(.+)", text)
        if match:
            spoken = match.group(1)
            value = assistant.extract_number(spoken)
            if value is not None:
                result = await assistant.set_brightness(value)
                await update.message.reply_text(f"💡 {result}")
                assistant.save_message(user_id, chat_id, "Ассистент", result, False)
                return
    
    # Обычный диалог с ИИ
    await update.message.reply_text("🤔 Думаю...")
    
    response = await assistant.get_groq_response(update.message.text, user_id, chat_id)
    
    # Создаем голосовое сообщение
    voice_file = await assistant.create_voice_message(response)
    
    if voice_file:
        await update.message.reply_voice(voice_file, caption=response)
    else:
        await update.message.reply_text(response)
    
    assistant.save_message(user_id, chat_id, "Ассистент", response, False)

async def handle_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик callback кнопок"""
    query = update.callback_query
    await query.answer()
    
    user_id = query.from_user.id
    chat_id = assistant.get_current_chat(user_id)
    
    if query.data == "weather":
        weather = assistant.get_weather()
        await query.edit_message_text(f"🌤️ {weather}")
        assistant.save_message(user_id, chat_id, "Пользователь", "Погода", True)
        assistant.save_message(user_id, chat_id, "Ассистент", weather, False)
    
    elif query.data == "news":
        news = assistant.get_news()
        await query.edit_message_text(f"📰 Последние новости:\n\n{news}")
        assistant.save_message(user_id, chat_id, "Пользователь", "Новости", True)
        assistant.save_message(user_id, chat_id, "Ассистент", news, False)
    
    elif query.data == "screenshot":
        await query.edit_message_text("📸 Делаю скриншот...")
        success, result = await assistant.take_screenshot()
        if success:
            with open(result, 'rb') as photo:
                await context.bot.send_photo(chat_id=query.message.chat_id, photo=photo, caption="📸 Скриншот готов!")
            response = "Скриншот успешно создан"
        else:
            await context.bot.send_message(chat_id=query.message.chat_id, text=f"❌ Ошибка: {result}")
            response = f"Ошибка создания скриншота: {result}"
        
        assistant.save_message(user_id, chat_id, "Пользователь", "Скриншот", True)
        assistant.save_message(user_id, chat_id, "Ассистент", response, False)
    
    elif query.data == "music":
        keyboard = [
            [InlineKeyboardButton("🎵 Yandex Music", callback_data="yandex_music")],
            [InlineKeyboardButton("🎵 YouTube Music", callback_data="youtube_music")],
            [InlineKeyboardButton("🔙 Назад", callback_data="back_to_main")]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        await query.edit_message_text("🎵 Выберите музыкальный сервис:", reply_markup=reply_markup)
    
    elif query.data == "search":
        await query.edit_message_text("🔍 Напишите что хотите найти, например:\n\n'найди погода'\n'найди рецепт борща'")
    
    elif query.data == "settings":
        keyboard = [
            [InlineKeyboardButton("🔊 Громкость", callback_data="volume_settings")],
            [InlineKeyboardButton("💡 Яркость", callback_data="brightness_settings")],
            [InlineKeyboardButton("🔙 Назад", callback_data="back_to_main")]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        await query.edit_message_text("⚙️ Настройки системы:", reply_markup=reply_markup)
    
    elif query.data == "back_to_main":
        keyboard = [
            [InlineKeyboardButton("🌤️ Погода", callback_data="weather")],
            [InlineKeyboardButton("📰 Новости", callback_data="news")],
            [InlineKeyboardButton("📸 Скриншот", callback_data="screenshot")],
            [InlineKeyboardButton("🎵 Музыка", callback_data="music")],
            [InlineKeyboardButton("🔍 Поиск", callback_data="search")],
            [InlineKeyboardButton("⚙️ Настройки", callback_data="settings")]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        await query.edit_message_text("🤖 Главное меню:", reply_markup=reply_markup)

async def error_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик ошибок"""
    print(f"Ошибка: {context.error}")
    if update:
        await update.message.reply_text("❌ Произошла ошибка. Попробуйте позже.")

def main():
    """Основная функция запуска бота"""
    print("🤖 Запуск Telegram бота...")
    
    # Создаем приложение
    application = Application.builder().token(TELEGRAM_TOKEN).build()
    
    # Добавляем обработчики команд
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("help", help_command))
    application.add_handler(CommandHandler("newchat", new_chat))
    application.add_handler(CommandHandler("weather", weather_command))
    application.add_handler(CommandHandler("news", news_command))
    application.add_handler(CommandHandler("screenshot", screenshot_command))
    application.add_handler(CommandHandler("volume", volume_command))
    application.add_handler(CommandHandler("brightness", brightness_command))
    application.add_handler(CommandHandler("search", search_command))
    application.add_handler(CommandHandler("youtube", youtube_command))
    application.add_handler(CommandHandler("open", open_command))
    
    # Добавляем обработчики сообщений
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
    application.add_handler(CallbackQueryHandler(handle_callback))
    
    # Добавляем обработчик ошибок
    application.add_error_handler(error_handler)
    
    print("✅ Бот запущен! Нажмите Ctrl+C для остановки.")
    
    # Запускаем бота
    application.run_polling(allowed_updates=Update.ALL_TYPES)

if __name__ == "__main__":
    main() 