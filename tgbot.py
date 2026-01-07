import flet as ft
import pyautogui
import pythoncom
from groq import Groq
import os
from dotenv import load_dotenv
import asyncio
import json
from datetime import datetime
import uuid
import sounddevice as sd
import queue
import threading
from vosk import Model, KaldiRecognizer
import sys
from gtts import gTTS
import pygame
from io import BytesIO
import feedparser
import httpx
import webbrowser
import subprocess
import re
import mss
import mss.tools
from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
from comtypes import CLSCTX_ALL
from ctypes import cast, POINTER
import screen_brightness_control as sbc

# Импорт системы синхронизации
from sync_messages import message_sync

load_dotenv()

q = queue.Queue()
model = Model("vosk-model-small-ru-0.22")
recognizer = KaldiRecognizer(model, 16000)


def main(page: ft.Page):
    # Настройки страницы
    page.title = "голосовой помощник"
    page.window_width = 1000
    page.window_height = 900
    page.window_resizable = False
    page.padding = 10

    HISTORY_DIR = "chat_history"
    is_dark_theme = True
    current_chat_id = None
    is_rail_visible = True
    is_recording = False  # Флаг состояния записи
    current_speech = None  # Текущее воспроизводимое сообщение
    skip_speech = False  # Флаг для пропуска озвучки
    speech_speed = 3  # Скорость озвучки (1.0 - нормальная, 1.5 - ускоренная)

    SCREENSHOTS_DIR = "screenshots"

    # Создаем элементы интерфейса ДО их использования
    toggle_rail_button = ft.IconButton(
        icon=ft.Icons.ARROW_BACK,
        on_click=None,  # Будет установлено позже
        icon_color=ft.Colors.WHITE,
        tooltip="Свернуть/развернуть панель чатов",
        style=ft.ButtonStyle(
            shape=ft.RoundedRectangleBorder(radius=10),
            padding=10,
        )
    )

    from number_parser import parse_ordinal, parse_number
    from number_parser import parse_number as parse_num

    def extract_number(text):
        try:
            return parse_num(text, language='ru')
        except:
            return None

    def init_pygame_mixer():
        try:
            pygame.mixer.init()
            return True
        except Exception as e:
            print(f"Ошибка инициализации pygame.mixer: {e}")
            return False

    mixer_initialized = init_pygame_mixer()

    async def speak_text(text, speed=1.5):
        nonlocal current_speech, skip_speech
        if not text.strip():
            return

        current_speech = text
        skip_speech = False

        try:
            # Создаем временный файл в памяти
            tts = gTTS(text=text, lang='ru', slow=False)
            fp = BytesIO()
            tts.write_to_fp(fp)
            fp.seek(0)

            # Останавливаем предыдущее воспроизведение
            pygame.mixer.music.stop()

            # Загружаем звук
            pygame.mixer.music.load(fp)

            # Устанавливаем скорость воспроизведения (если поддерживается)
            try:
                pygame.mixer.music.set_endevent(pygame.USEREVENT)
                pygame.mixer.music.play()

                # Ускорение воспроизведения
                if speed != 1.0 and hasattr(pygame.mixer.music, 'set_speed'):
                    pygame.mixer.music.set_speed(speed)

            except AttributeError:
                # Если ускорение не поддерживается, просто воспроизводим
                pygame.mixer.music.play()

            # Ждем завершения или команды пропуска
            while pygame.mixer.music.get_busy() and not skip_speech:
                await asyncio.sleep(0.1)

            if skip_speech:
                pygame.mixer.music.stop()

        except Exception as e:
            print(f"Ошибка воспроизведения: {e}")
        finally:
            current_speech = None

    def recognize_speech():
        def callback(indata, frames, time, status):
            if status:
                print(status, file=sys.stderr)
            if is_recording:
                q.put(bytes(indata))

        with sd.RawInputStream(samplerate=16000, blocksize=8000, dtype='int16',
                               channels=1, callback=callback):
            print("Слушаю...")
            while is_recording:
                data = q.get()
                if recognizer.AcceptWaveform(data):
                    text = json.loads(recognizer.Result())["text"].lower()
                    if text:
                        print("Вы сказали:", text)

                        if "скриншот" in text or "снимок экрана" in text:
                            page.run_task(handle_screenshot)
                        elif text.startswith("включи песню") or text.startswith("найди песню"):
                            page.run_task(play_music, text)
                        elif text.startswith("включи"):
                            page.run_task(play_youtube, text)
                        elif text.startswith("открой"):
                            page.run_task(handle_open_command, text)
                        elif text.startswith("найди"):
                            page.run_task(find_something, text)
                        elif "громкость" in text and "на" in text:
                            match = re.search(r"громкость.*на\s*(.+)", text)
                            if match:
                                spoken = match.group(1)
                                level = extract_number(spoken)
                                if level is not None:
                                    page.run_task(async_set_volume, level)
                        elif "яркость" in text and "на" in text:
                            match = re.search(r"яркость.*на\s*(.+)", text)
                            if match:
                                spoken = match.group(1)
                                value = extract_number(spoken)
                                if value is not None:
                                    page.run_task(async_set_brightness, value)
                        elif "погода" in text:
                            page.run_task(show_weather)
                        elif "новости" in text:
                            page.run_task(show_news)
                        else:
                            text_field.value = text
                            page.update()
                            page.run_task(send_message)
                        break

    # Боковая панель для чатов
    chat_list = ft.ListView(expand=True)
    nav_rail = ft.Container(
        content=ft.Column([
            ft.FloatingActionButton(
                icon=ft.Icons.ADD,
                text="Новый чат",
                on_click=None,  # Будет установлено позже
                bgcolor=ft.Colors.BLUE_700,
                width=200,
                height=50
            ),
            ft.Divider(height=10),
            ft.Container(
                content=chat_list,
                expand=True,
                padding=ft.padding.only(top=10)
            )
        ]),
        width=300,
        padding=10,
        bgcolor=ft.Colors.BLUE_GREY_900,
    )

    rail_container = ft.Container(
        content=nav_rail,
        width=300,
        border=ft.border.only(right=ft.border.BorderSide(1, ft.Colors.BLUE_GREY_800)),
    )

    def get_chat_filename(chat_id):
        return os.path.join(HISTORY_DIR, f"chat_{chat_id}.json")

    def toggle_rail(e):
        nonlocal is_rail_visible
        is_rail_visible = not is_rail_visible

        if is_rail_visible:
            rail_container.width = 300
            rail_container.visible = True
            toggle_rail_button.icon = ft.Icons.ARROW_BACK
        else:
            rail_container.width = 0
            rail_container.visible = False
            toggle_rail_button.icon = ft.Icons.MENU

        page.update()

    def save_history():
        if current_chat_id is None:
            return

        history = []
        for msg in chat.controls:
            if isinstance(msg, ft.Container):
                is_user = msg.margin.left == 0
                sender = "Вы" if is_user else "Ассистент"
                text = msg.content.controls[1].value
                timestamp = msg.content.controls[0].controls[1].value
                history.append({
                    "sender": sender,
                    "text": text,
                    "is_user": is_user,
                    "timestamp": timestamp
                })

        try:
            with open(get_chat_filename(current_chat_id), "w", encoding="utf-8") as f:
                json.dump(history, f, ensure_ascii=False, indent=2)
            
            # Синхронизируем с системой сообщений только новые сообщения
            # (избегаем дублирования при загрузке истории)
            if len(history) > 0:
                last_msg = history[-1]
                message_sync.add_gui_message(current_chat_id, last_msg["sender"], last_msg["text"], last_msg["is_user"])
                
        except Exception as e:
            print(f"Ошибка сохранения истории: {e}")

    def load_history(chat_id):
        nonlocal current_chat_id
        current_chat_id = chat_id

        chat.controls.clear()

        try:
            # Проверяем, является ли это Telegram чатом
            if chat_id.startswith("telegram_"):
                # Извлекаем оригинальный chat_id из Telegram
                original_chat_id = chat_id.replace("telegram_", "")
                
                # Загружаем сообщения из системы синхронизации
                messages = message_sync.get_messages_for_chat(original_chat_id)
                
                for msg in messages:
                    container = create_message_container(
                        msg["sender"],
                        msg["is_user"],
                        msg["text"],
                        msg["timestamp"]
                    )
                    chat.controls.append(container)
                
                print(f"📱 Загружено {len(messages)} сообщений из Telegram чата: {original_chat_id}")
                
            else:
                # Обычный GUI чат
                filename = get_chat_filename(chat_id)
                if os.path.exists(filename):
                    with open(filename, "r", encoding="utf-8") as f:
                        history = json.load(f)
                        for msg in history:
                            container = create_message_container(
                                msg["sender"],
                                msg["is_user"],
                                msg["text"],
                                msg["timestamp"]
                            )
                            chat.controls.append(container)

            update_chat_list()
            page.update()
        except Exception as e:
            print(f"Ошибка загрузки истории: {e}")

    def create_new_chat(e=None):
        new_chat_id = str(uuid.uuid4())
        load_history(new_chat_id)

        notification = ft.Text("Новый чат создан", color=ft.Colors.WHITE)
        page.snack_bar = ft.SnackBar(
            content=notification,
            bgcolor=ft.Colors.GREEN_700 if is_dark_theme else ft.Colors.GREEN_300
        )
        page.snack_bar.open = True
        page.update()

    def update_chat_list():
        chat_list.controls.clear()

        chat_list.controls.append(
            ft.ListTile(
                title=ft.Text("+ Новый чат", weight="bold"),
                leading=ft.Icon(ft.Icons.ADD),
                on_click=create_new_chat,
            )
        )

        # Добавляем Telegram чаты
        try:
            telegram_chats = message_sync.get_all_chats()
            for telegram_chat_id in telegram_chats:
                # Получаем последнее сообщение из этого чата
                messages = message_sync.get_messages_for_chat(telegram_chat_id, limit=1)
                if messages:
                    last_message = messages[-1]["text"]
                    timestamp = messages[-1]["timestamp"]
                else:
                    last_message = "Telegram чат"
                    timestamp = ""
                
                # Создаем GUI chat_id
                gui_chat_id = f"telegram_{telegram_chat_id}"
                
                chat_list.controls.append(
                    ft.ListTile(
                        title=ft.Text(f"📱 {last_message[:25]}..." if len(last_message) > 25 else f"📱 {last_message}"),
                        subtitle=ft.Text(timestamp),
                        leading=ft.Icon(ft.Icons.TELEGRAM, color=ft.Colors.BLUE_400),
                        on_click=lambda e, cid=gui_chat_id: load_history(cid),
                        selected=gui_chat_id == current_chat_id,
                    )
                )
        except Exception as e:
            print(f"Ошибка загрузки Telegram чатов: {e}")

        # Добавляем обычные GUI чаты
        chat_files = [f for f in os.listdir(HISTORY_DIR) if f.startswith("chat_") and f.endswith(".json")]

        for chat_file in sorted(chat_files, key=lambda x: os.path.getmtime(os.path.join(HISTORY_DIR, x)), reverse=True):
            chat_id = chat_file[5:-5]
            try:
                with open(os.path.join(HISTORY_DIR, chat_file), "r", encoding="utf-8") as f:
                    history = json.load(f)
                    if history:
                        last_message = history[-1]["text"]
                        timestamp = history[-1]["timestamp"]
                    else:
                        last_message = "Пустой чат"
                        timestamp = ""

                chat_list.controls.append(
                    ft.ListTile(
                        title=ft.Text(last_message[:30] + "..." if len(last_message) > 30 else last_message),
                        subtitle=ft.Text(timestamp),
                        leading=ft.Icon(ft.Icons.CHAT_BUBBLE_OUTLINE),
                        on_click=lambda e, cid=chat_id: load_history(cid),
                        selected=chat_id == current_chat_id,
                    )
                )
            except:
                continue

    def toggle_theme(e):
        nonlocal is_dark_theme
        is_dark_theme = not is_dark_theme
        page.theme_mode = ft.ThemeMode.DARK if is_dark_theme else ft.ThemeMode.LIGHT
        update_theme_colors()
        update_chat_messages_theme()
        page.update()

    def update_chat_messages_theme():
        for message in chat.controls:
            if isinstance(message, ft.Container):
                is_user_message = message.margin.left == 0
                if is_dark_theme:
                    message.bgcolor = ft.Colors.BLUE_800 if is_user_message else ft.Colors.BLUE_GREY_900
                    if len(message.content.controls) > 0 and isinstance(message.content.controls[0], ft.Text):
                        message.content.controls[0].color = ft.Colors.WHITE if is_user_message else ft.Colors.BLUE_400
                else:
                    message.bgcolor = ft.Colors.BLUE_100 if is_user_message else ft.Colors.BLUE_GREY_100
                    if len(message.content.controls) > 0 and isinstance(message.content.controls[0], ft.Text):
                        message.content.controls[
                            0].color = ft.Colors.BLUE_700 if is_user_message else ft.Colors.BLUE_600

    def update_theme_colors():
        if is_dark_theme:
            text_field.bgcolor = ft.Colors.BLUE_GREY_900
            text_field.color = ft.Colors.WHITE
            text_field.focused_border_color = ft.Colors.BLUE_400
            chat.border = ft.border.all(1, ft.Colors.BLUE_GREY_800)
            status.color = ft.Colors.BLUE_200
            voice_button.bgcolor = ft.Colors.BLUE_600
            send_button.bgcolor = ft.Colors.BLUE_800
            assistant_icon.color = ft.Colors.BLUE_300
            screenshot_button.bgcolor = ft.Colors.BLUE_700
            open_button.bgcolor = ft.Colors.BLUE_700
            nav_rail.bgcolor = ft.Colors.BLUE_GREY_900
            toggle_rail_button.icon_color = ft.Colors.WHITE
            for action in quick_actions.controls:
                action.bgcolor = ft.Colors.BLUE_700
        else:
            text_field.bgcolor = ft.Colors.GREY_50
            text_field.color = ft.Colors.BLACK
            text_field.focused_border_color = ft.Colors.BLUE_600
            chat.border = ft.border.all(1, ft.Colors.GREY_300)
            status.color = ft.Colors.BLUE_600
            voice_button.bgcolor = ft.Colors.BLUE_400
            send_button.bgcolor = ft.Colors.BLUE_600
            assistant_icon.color = ft.Colors.BLUE_500
            screenshot_button.bgcolor = ft.Colors.BLUE_300
            open_button.bgcolor = ft.Colors.BLUE_300
            nav_rail.bgcolor = ft.Colors.BLUE_GREY_100
            toggle_rail_button.icon_color = ft.Colors.BLACK
            for action in quick_actions.controls:
                action.bgcolor = ft.Colors.BLUE_400

    async def check_new_messages():
        """Проверяет новые сообщения из Telegram и добавляет их в интерфейс"""
        while True:
            try:
                # Получаем новые сообщения
                new_messages = message_sync.get_new_messages()
                
                for msg in new_messages:
                    # Пропускаем сообщения из GUI
                    if msg.get('source') == 'gui':
                        continue
                    
                    # Получаем данные сообщения
                    sender = msg.get('sender', 'Telegram')
                    text = msg.get('text', '')
                    timestamp = msg.get('timestamp', '')
                    is_user = msg.get('is_user', False)
                    telegram_chat_id = msg.get('chat_id', '')
                    
                    # Создаем специальный chat_id для Telegram чатов в GUI
                    telegram_gui_chat_id = f"telegram_{telegram_chat_id}"
                    
                    # Если текущий чат - это Telegram чат или чат не открыт
                    if current_chat_id == telegram_gui_chat_id or current_chat_id is None:
                        # Создаем контейнер сообщения
                        container = create_message_container(sender, is_user, text, timestamp)
                        chat.controls.append(container)
                        
                        # Прокручиваем к последнему сообщению
                        chat.scroll_to(offset=float('inf'))
                        
                        # Обновляем интерфейс
                        page.update()
                        
                        # Озвучиваем сообщения от ассистента
                        if not is_user and text:
                            await speak_text(text)
                        
                        # Сохраняем в историю
                        if current_chat_id is None:
                            # Создаем новый чат для Telegram
                            load_history(telegram_gui_chat_id)
                        else:
                            save_history()
                    
                    # Также добавляем сообщение в общий Telegram чат
                    else:
                        # Проверяем, есть ли уже Telegram чат в списке
                        telegram_chats = message_sync.get_all_chats()
                        if telegram_chat_id not in telegram_chats:
                            # Создаем новый Telegram чат
                            load_history(telegram_gui_chat_id)
                
                # Обновляем список чатов
                update_chat_list()
                
            except Exception as e:
                print(f"Ошибка проверки новых сообщений: {e}")
            
            # Ждем 2 секунды перед следующей проверкой
            await asyncio.sleep(2)

    # Инициализация Groq клиента
    try:
        client = Groq(api_key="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")
    except Exception as e:
        print(f"Ошибка инициализации Groq: {e}")
        client = None

    # Стили
    button_style = ft.ButtonStyle(
        shape=ft.CircleBorder(),
        padding=20,
    )

    # Функции ГП
    async def async_set_volume(level):
        """
        Устанавливает громкость через nircmd.exe (уровень от 0 до 100)
        """
        try:
            level = max(0, min(100, int(level)))  # ограничение от 0 до 100
            # Переводим уровень в диапазон 0–65535
            volume_value = int(level * 655.35)
            nircmd_path = os.path.join(os.getcwd(), "nircmd.exe")
            subprocess.call([nircmd_path, "setsysvolume", str(volume_value)])
        except Exception as e:
            print("Ошибка установки громкости:", e)
            page.run_task(speak_text, "Не удалось изменить громкость.")

    async def async_set_brightness(value):
        try:
            sbc.set_brightness(value)
        except Exception as e:
            print("Ошибка яркости:", e)

    def set_volume(level):
        """
        Устанавливает громкость через nircmd.exe (уровень от 0 до 100)
        """
        try:
            level = max(0, min(100, int(level)))  # ограничение от 0 до 100
            # Переводим уровень в диапазон 0–65535
            volume_value = int(level * 655.35)
            nircmd_path = os.path.join(os.getcwd(), "nircmd.exe")
            subprocess.call([nircmd_path, "setsysvolume", str(volume_value)])
        except Exception as e:
            print("Ошибка установки громкости:", e)
            page.run_task(speak_text, "Не удалось изменить громкость.")

    def set_brightness(value):
        try:
            sbc.set_brightness(value)
        except Exception as e:
            print("Ошибка яркости:", e)

    async def play_music(query):
        # Очищаем запрос от команды "включи"
        clean_query = re.sub(r'включи песню\s*', '', query, flags=re.IGNORECASE).strip()

        # Формируем URL для поиска на YouTube
        music_url = f"https://music.yandex.by/search?text={clean_query}"

        # Открываем в браузере
        webbrowser.open(music_url)

        # Сообщение в чате
        timestamp = datetime.now().strftime("%H:%M")
        response = f"Открываю YandexMusic с запросом: {clean_query}"

        user_msg = create_message_container("Вы", True, f"Включи {clean_query}", timestamp)
        assistant_msg = create_message_container("Ассистент", False, response, timestamp)

        chat.controls.append(user_msg)
        chat.controls.append(assistant_msg)
        page.update()

        await speak_text(response)
        save_history()

    async def play_youtube(query):
        # Очищаем запрос от команды "включи"
        clean_query = re.sub(r'включи\s*', '', query, flags=re.IGNORECASE).strip()

        # Формируем URL для поиска на YouTube
        youtube_url = f"https://www.youtube.com/results?search_query={clean_query}"

        # Открываем в браузере
        webbrowser.open(youtube_url)

        # Сообщение в чате
        timestamp = datetime.now().strftime("%H:%M")
        response = f"Открываю YouTube с запросом: {clean_query}"

        user_msg = create_message_container("Вы", True, f"Включи {clean_query}", timestamp)
        assistant_msg = create_message_container("Ассистент", False, response, timestamp)

        chat.controls.append(user_msg)
        chat.controls.append(assistant_msg)
        page.update()

        await speak_text(response)
        save_history()

    def get_weather(city="Витебск", days=3):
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
            print(f"Ошибка погоды: {e}")
            return None

    async def show_weather(e=None):
        # Сообщение от пользователя
        timestamp = datetime.now().strftime("%H:%M")
        user_msg = create_message_container("Вы", True, "Какая сейчас погода?", timestamp)
        chat.controls.append(user_msg)
        page.update()

        # Получаем погоду
        loading_indicator.visible = True
        page.update()
        weather = get_weather()
        loading_indicator.visible = False

        if not weather:
            await speak_text("Не получилось узнать погоду")
            return

        # Выводим погоду
        lines = weather.split('\n')
        timestamp = datetime.now().strftime("%H:%M")

        # Текущая погода
        current = create_message_container("Ассистент", False, lines[0], timestamp)
        chat.controls.append(current)
        page.update()
        await speak_text(lines[0])

        # Прогноз
        forecast_title = create_message_container("Ассистент", False, lines[1], timestamp)
        chat.controls.append(forecast_title)
        page.update()
        await speak_text("Прогноз на несколько дней")

        # По дням
        for day in lines[2:]:
            if day.strip():
                day_msg = create_message_container("Погода", False, f"• {day}", timestamp)
                chat.controls.append(day_msg)
                page.update()
                await speak_text(day)
                await asyncio.sleep(0.5)

        save_history()

    def get_news():
        try:
            feed = feedparser.parse("https://lenta.ru/rss/news")
            return [item['title'] for item in feed['items'][:5]]
        except Exception as e:
            print(f"Ошибка новостей: {e}")
            return None

    async def show_news(e=None):
        # Сообщение от пользователя
        timestamp = datetime.now().strftime("%H:%M")
        user_msg = create_message_container("Вы", True, "Какие последние новости?", timestamp)
        chat.controls.append(user_msg)
        page.update()

        # Получаем новости
        loading_indicator.visible = True
        page.update()
        news = get_news()
        loading_indicator.visible = False

        if not news:
            await speak_text("Не удалось загрузить новости")
            return

        # Выводим новости
        timestamp = datetime.now().strftime("%H:%M")
        title = create_message_container("Ассистент", False, "Последние новости:", timestamp)
        chat.controls.append(title)
        page.update()
        await speak_text("Вот последние новости")

        for item in news:
            news_msg = create_message_container("Новости", False, f"• {item}", timestamp)
            chat.controls.append(news_msg)
            page.update()
            await speak_text(item)
            await asyncio.sleep(1)

        save_history()

    def open_site(url):
        try:
            webbrowser.open(url)
            return f"Открываю {url}"
        except Exception as e:
            print(f"Ошибка открытия сайта: {e}")
            return None

    def open_app(app_name):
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
                print(f"Ошибка запуска приложения: {e}")
                return None
        else:
            return None

    async def handle_open_command(text):
        # Определяем что открывать
        command = text.lower().replace("открой", "").strip()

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

        if command in sites:
            result = open_site(sites[command])
            if result:
                await show_system_message(result)
            else:
                await show_system_message("Не удалось открыть сайт")
            return

        # Попробуем открыть приложение
        result = open_app(command)
        if result:
            await show_system_message(result)
        else:
            await show_system_message(f"Не знаю как открыть '{command}'")

    async def show_system_message(text):
        timestamp = datetime.now().strftime("%H:%M")
        msg = create_message_container("Система", False, text, timestamp)
        chat.controls.append(msg)
        page.update()
        await speak_text(text)
        save_history()

    # Запись и скриншот
    def ensure_screenshots_dir_exists():
        """Создаёт папку для скриншотов, если её нет"""
        os.makedirs(SCREENSHOTS_DIR, exist_ok=True)

    async def take_screenshot():
        """Создаёт скриншот экрана и возвращает результат"""
        try:
            ensure_screenshots_dir_exists()
            timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
            filename = os.path.join(SCREENSHOTS_DIR, f"screenshot_{timestamp}.png")

            with mss.mss() as sct:
                sct.shot(output=filename)

            return True, filename
        except Exception as e:
            return False, str(e)

    async def handle_screenshot():
        """Обрабатывает создание скриншота"""
        timestamp = datetime.now().strftime("%H:%M")
        success, message = await take_screenshot()

        if success:
            result = f"📸 Скриншот сохранён: {message}"
        else:
            result = f"❌ Ошибка: {message}"

        # Добавляем сообщение в чат
        msg = create_message_container("Система", False, result, timestamp)
        chat.controls.append(msg)
        page.update()
        await speak_text("Скриншот сохранён" if success else "Ошибка создания скриншота")
        save_history()

    # скриншот
    async def find_something(query):
        # Очищаем запрос от команды "найди"
        clean_query = re.sub(r'найди\s*', '', query, flags=re.IGNORECASE).strip()

        # Формируем URL для поиска на google
        google_url = f"https://www.google.com/search?q={clean_query}"

        # Открываем в браузере
        webbrowser.open(google_url)

        # Сообщение в чате
        timestamp = datetime.now().strftime("%H:%M")
        response = f"Открываю Google с запросом: {clean_query}"

        user_msg = create_message_container("Вы", True, f"найди {clean_query}", timestamp)
        assistant_msg = create_message_container("Ассистент", False, response, timestamp)

        chat.controls.append(user_msg)
        chat.controls.append(assistant_msg)
        page.update()

        await speak_text(response)
        save_history()

    # Функции чата
    def toggle_voice(e):
        nonlocal is_recording
        is_recording = not is_recording

        if is_recording:
            voice_button.bgcolor = ft.Colors.RED_500
            voice_button.content = ft.ProgressRing(width=40, height=40, stroke_width=3, color=ft.Colors.WHITE)
            status.value = "Слушаю... Говорите сейчас"

            # Запускаем распознавание в отдельном потоке
            threading.Thread(target=recognize_speech_and_reset, daemon=True).start()
        else:
            reset_voice_button()

        page.update()

    def recognize_speech_and_reset():
        recognize_speech()  # Ваша существующая функция распознавания
        # После завершения распознавания
        is_recording = False
        reset_voice_button()
        page.update()

    def reset_voice_button():
        voice_button.bgcolor = ft.Colors.BLUE_600 if is_dark_theme else ft.Colors.BLUE_400
        voice_button.content = ft.Icon(ft.Icons.MIC, size=40)
        status.value = "Готов к работе"

    async def skip_current_speech(e):
        nonlocal skip_speech

        # Первое нажатие
        skip_speech = True
        status.value = "Озвучка прервана"
        page.update()

        await asyncio.sleep(0.1)  # Короткая пауза

        # Эмулируем второе нажатие
        skip_speech = True
        await asyncio.sleep(2)

        if not is_recording:
            status.value = "Готов к работе"
            page.update()

    async def get_groq_response(prompt):
        if not client:
            return "Ошибка: сервис временно недоступен"

        try:
            chat_completion = client.chat.completions.create(
                messages=[{
                    "role": "system",
                    "content": "Ты - голосовой помощник отвечаешь максимально кратко максимум пару предложений, любишь колкие шутки и замечания. Отвечай на русском языке."
                }, {
                    "role": "user",
                    "content": prompt
                }],
                model="compound-beta-mini",
                temperature=1,
                max_tokens=1024
            )
            return chat_completion.choices[0].message.content
        except Exception as e:
            return f"Ошибка API: {str(e)}"

    async def typewriter_effect(text_control, full_text, is_user=False):
        text_control.value = ""
        page.update()

        if is_user:
            # Для пользователя - текст появляется сразу без озвучки
            text_control.opacity = 0
            text_control.value = full_text
            page.update()

            for opacity in [0.2, 0.5, 0.8, 1.0]:
                text_control.opacity = opacity
                page.update()
                await asyncio.sleep(0.1)
        else:
            # Для ассистента - оригинальный эффект печати с ускоренной озвучкой
            tts_task = asyncio.create_task(speak_text(full_text, speed=speech_speed))

            for char in full_text:
                if skip_speech:  # Если озвучка была пропущена
                    text_control.value = full_text  # Показываем весь текст сразу
                    page.update()
                    break

                text_control.value += char
                page.update()
                await asyncio.sleep(0.00025 if char not in ".!?" else 0.005)

            await tts_task  # Ждем завершения озвучки

    async def send_message(e=None):
        if text := text_field.value.strip():
            timestamp = datetime.now().strftime("%H:%M")
            user_message_container = create_message_container("Вы", True, "", timestamp)
            chat.controls.append(user_message_container)
            text_field.value = ""
            page.update()

            user_typing_text = user_message_container.content.controls[1]
            await typewriter_effect(user_typing_text, text, is_user=True)

            loading_indicator.visible = True
            page.update()

            response = await get_groq_response(text)
            loading_indicator.visible = False

            assistant_timestamp = datetime.now().strftime("%H:%M")
            assistant_message_container = create_message_container("Ассистент", False, "", assistant_timestamp)
            chat.controls.append(assistant_message_container)
            page.update()

            assistant_typing_text = assistant_message_container.content.controls[1]
            await typewriter_effect(assistant_typing_text, response)

            # Сбрасываем флаг пропуска перед новой озвучкой
            nonlocal skip_speech
            skip_speech = False
            await speak_text(response)

            # Синхронизируем сообщения с системой
            if current_chat_id:
                message_sync.add_gui_message(current_chat_id, "Вы", text, True)
                message_sync.add_gui_message(current_chat_id, "Ассистент", response, False)

            save_history()

    def create_message_container(sender, is_user, text="", timestamp=None):
        if timestamp is None:
            timestamp = datetime.now().strftime("%H:%M")

        if is_dark_theme:
            sender_color = ft.Colors.WHITE if is_user else ft.Colors.BLUE_400
            bg_color = ft.Colors.BLUE_800 if is_user else ft.Colors.BLUE_GREY_900
        else:
            sender_color = ft.Colors.BLUE_700 if is_user else ft.Colors.BLUE_600
            bg_color = ft.Colors.BLUE_100 if is_user else ft.Colors.BLUE_GREY_100

        return ft.Container(
            content=ft.Column([
                ft.Row([
                    ft.Text(sender,
                            color=sender_color,
                            weight="bold",
                            size=16),
                    ft.Text(timestamp,
                            color=sender_color,
                            size=12,
                            opacity=0.7)
                ], spacing=10),
                ft.Text(text, size=14, selectable=True)
            ], spacing=5),
            bgcolor=bg_color,
            padding=15,
            border_radius=15,
            margin=ft.margin.only(
                left=100 if not is_user else 0,
                right=0 if not is_user else 100,
                bottom=15
            )
        )

    # Элементы интерфейса

    def toggle_settings_sliders(e):
        nonlocal show_settings
        show_settings = not show_settings
        settings_container.visible = show_settings
        page.update()

    settings_container = ft.Column([
        ft.Slider(
            min=0,
            max=100,
            value=100,
            divisions=20,
            label="Громкость: {value}%",
            on_change=lambda e: set_volume(e.control.value)
        ),
        ft.Slider(
            min=0,
            max=100,
            value=100,
            divisions=20,
            label="Яркость: {value}%",
            on_change=lambda e: set_brightness(e.control.value)
        )
    ], visible=False)

    voice_button = ft.ElevatedButton(
        content=ft.Icon(ft.Icons.MIC, size=40),
        style=button_style,
        width=100,
        height=100,
        bgcolor=ft.Colors.BLUE_600,
        on_click=toggle_voice,
    )

    skip_button = ft.IconButton(
        icon=ft.Icons.SKIP_NEXT,
        tooltip="Пропустить озвучку",
        on_click=skip_current_speech,
        style=ft.ButtonStyle(
            bgcolor=ft.Colors.RED_700 if is_dark_theme else ft.Colors.RED_300,
            shape=ft.RoundedRectangleBorder(radius=10),
        )
    )

    send_button = ft.IconButton(
        icon=ft.Icons.SEND_ROUNDED,
        icon_size=30,
        style=button_style,
        width=70,
        height=70,
        bgcolor=ft.Colors.BLUE_800,
        on_click=send_message,
    )

    theme_switch = ft.Switch(
        value=is_dark_theme,
        active_track_color=ft.Colors.BLUE_700,
        inactive_track_color=ft.Colors.GREY_600,
        active_color=ft.Colors.BLUE_300,
        inactive_thumb_color=ft.Colors.GREY_300,
        width=50,
        height=30,
        on_change=toggle_theme,
        tooltip="Сменить тему"
    )

    theme_control = ft.Row([
        ft.Icon(ft.Icons.LIGHT_MODE, color=ft.Colors.AMBER, size=20),
        theme_switch,
        ft.Icon(ft.Icons.DARK_MODE, color=ft.Colors.BLUE_300, size=20),
    ], spacing=5, alignment=ft.MainAxisAlignment.CENTER)

    # Кнопки быстрых действий
    async def handle_quick_action(e, message):
        text_field.value = message
        page.update()
        await send_message(e)

    def quick_action_click(e, message):
        page.run_task(handle_quick_action, e, message)

    async def clear_chat_history(e):
        chat.controls.clear()
        page.update()
        if current_chat_id:
            try:
                os.remove(get_chat_filename(current_chat_id))
                create_new_chat()
            except:
                pass
        notification = ft.Text("История очищена", color=ft.Colors.WHITE)
        page.snack_bar = ft.SnackBar(
            content=notification,
            bgcolor=ft.Colors.RED_700 if is_dark_theme else ft.Colors.RED_300
        )
        page.snack_bar.open = True
        page.update()

    def clear_chat_click(e):
        page.run_task(clear_chat_history, e)

    # Кнопки
    screenshot_button = ft.IconButton(
        icon=ft.Icons.CAMERA,
        tooltip="Сделать скриншот",
        on_click=lambda _: page.run_task(handle_screenshot),
        style=ft.ButtonStyle(
            bgcolor=ft.Colors.BLUE_600,
            shape=ft.RoundedRectangleBorder(radius=10),
            padding=10
        )
    )

    clear_button = ft.IconButton(
        icon=ft.Icons.DELETE,
        tooltip="Очистить историю",
        on_click=clear_chat_click,
        style=ft.ButtonStyle(
            bgcolor=ft.Colors.RED_700 if is_dark_theme else ft.Colors.RED_300
        )
    )

    find_button = ft.PopupMenuButton(
        icon=ft.Icons.SEARCH_OUTLINED,
        tooltip="Найти в Youtube/Google",
        items=[
            ft.PopupMenuItem(
                text="Найти в гугл",
                on_click=lambda _: page.run_task(find_something, text_field.value if text_field.value else "")
            ),
            ft.PopupMenuItem(
                text="Включи на ютубе",
                on_click=lambda _: page.run_task(play_youtube, text_field.value if text_field.value else "")
            ),
        ],
        shape=ft.RoundedRectangleBorder(radius=10),
        style=ft.ButtonStyle(
            bgcolor=ft.Colors.BLUE_600,
            padding=10
        )
    )
    open_button = ft.PopupMenuButton(
        icon=ft.Icons.OPEN_IN_BROWSER,
        tooltip="Открыть сайт/приложение",
        items=[
            ft.PopupMenuItem(
                text="Google",
                on_click=lambda _: page.run_task(handle_open_command, "открой google")
            ),
            ft.PopupMenuItem(
                text="YouTube",
                on_click=lambda _: page.run_task(handle_open_command, "открой youtube")
            ),
            ft.PopupMenuItem(
                text="Gmail",
                on_click=lambda _: page.run_task(handle_open_command, "открой gmail")
            ),
            ft.PopupMenuItem(
                text="ВКонтакте",
                on_click=lambda _: page.run_task(handle_open_command, "открой vk")
            ),
            ft.PopupMenuItem(),  # Разделитель
            ft.PopupMenuItem(
                text="Калькулятор",
                icon=ft.Icons.CALCULATE,
                on_click=lambda _: page.run_task(handle_open_command, "открой калькулятор")
            ),
            ft.PopupMenuItem(
                text="Блокнот",
                icon=ft.Icons.NOTE_ALT,
                on_click=lambda _: page.run_task(handle_open_command, "открой блокнот")
            ),
            ft.PopupMenuItem(
                text="Проводник",
                icon=ft.Icons.FOLDER_OPEN,
                on_click=lambda _: page.run_task(handle_open_command, "открой проводник")
            ),
            ft.PopupMenuItem(),  # Разделитель
            ft.PopupMenuItem(
                text="Другое...",
                icon=ft.Icons.MORE_HORIZ,
                on_click=lambda _: page.run_task(
                    handle_open_command,
                    "открой " + text_field.value if text_field.value else "открой google"
                )
            ),
        ],
        shape=ft.RoundedRectangleBorder(radius=10),
        style=ft.ButtonStyle(
            bgcolor=ft.Colors.BLUE_600,
            padding=10
        )
    )

    quick_actions = ft.Row([
        screenshot_button,
        ft.FilledButton(
            "Погода",
            icon=ft.Icons.WB_CLOUDY_OUTLINED,
            on_click=show_weather,
            style=ft.ButtonStyle(
                shape=ft.RoundedRectangleBorder(radius=10),
                padding=10,
                bgcolor=ft.Colors.BLUE_700
            )
        ),
        ft.FilledButton(
            "Новости",
            icon=ft.Icons.NEWSPAPER_OUTLINED,
            on_click=show_news,
            style=ft.ButtonStyle(
                shape=ft.RoundedRectangleBorder(radius=10),
                padding=10,
                bgcolor=ft.Colors.BLUE_700
            )
        ),
        ft.FilledButton(
            "Шутка",
            icon=ft.Icons.MOOD_OUTLINED,
            on_click=lambda e: quick_action_click(e, "Расскажи анекдот"),
            style=ft.ButtonStyle(
                shape=ft.RoundedRectangleBorder(radius=10),
                padding=10,
                bgcolor=ft.Colors.BLUE_700
            )
        ),
        ft.FilledButton(
            "Музыка",
            icon=ft.Icons.MUSIC_NOTE,
            on_click=lambda e: page.run_task(
                play_music,
                text_field.value if text_field.value else ""
            ),
            style=ft.ButtonStyle(
                shape=ft.RoundedRectangleBorder(radius=10),
                padding=10,
                bgcolor=ft.Colors.BLUE_700
            )
        ),
        ft.FilledButton(
            "Настройки",
            icon=ft.Icons.SETTINGS,
            on_click=toggle_settings_sliders,
            style=ft.ButtonStyle(
                shape=ft.RoundedRectangleBorder(radius=10),
                padding=10,
                bgcolor=ft.Colors.BLUE_700
            )
        ),
        open_button,
        find_button,
        clear_button,
    ],
        spacing=10,
        alignment=ft.MainAxisAlignment.CENTER
    )

    text_field = ft.TextField(
        hint_text="Введите сообщение...",
        expand=True,
        border_radius=20,
        border_color=ft.Colors.BLUE_GREY_800,
        focused_border_color=ft.Colors.BLUE_400,
        bgcolor=ft.Colors.BLUE_GREY_900,
        color=ft.Colors.WHITE,
        multiline=True,
        min_lines=1,
        max_lines=5,
        on_submit=send_message,
        shift_enter=True,
    )

    chat = ft.ListView(expand=True, spacing=15, auto_scroll=True)
    status = ft.Text("Готов к работе", color=ft.Colors.BLUE_200, size=16)

    loading_indicator = ft.ProgressRing(
        width=20,
        height=20,
        stroke_width=2,
        visible=False
    )

    assistant_icon = ft.Icon(ft.Icons.ASSISTANT, size=60, color=ft.Colors.BLUE_300)

    # Устанавливаем обработчики событий
    toggle_rail_button.on_click = toggle_rail
    nav_rail.content.controls[0].on_click = create_new_chat

    # Создаем основной контейнер с чатом
    main_container = ft.Container(
        content=ft.Column([
            ft.Row([
                toggle_rail_button,
                assistant_icon,
                status,
                theme_control,
                loading_indicator,
                skip_button
            ], alignment="center"),

            ft.Container(
                content=chat,
                border=ft.border.all(1, ft.Colors.BLUE_GREY_800),
                border_radius=15,
                padding=20,
                expand=True,
                margin=ft.margin.only(bottom=20)
            ),

            ft.Column([
                ft.Container(
                    content=quick_actions,
                    margin=ft.margin.only(bottom=10)
                ),
                settings_container
            ]),

            ft.Row([
                voice_button,
                ft.Container(text_field, expand=True, margin=ft.margin.symmetric(horizontal=20)),
                send_button
            ], alignment="center", height=100)
        ], expand=True),
        expand=True
    )

    # Создаем строку с боковой панелью и основным контентом
    content = ft.Row(
        [rail_container, main_container],
        expand=True,
        spacing=0
    )

    # Добавляем все на страницу
    page.add(content)

    # Инициализация
    if not os.path.exists(HISTORY_DIR):
        os.makedirs(HISTORY_DIR)

    update_chat_list()
    create_new_chat()

    # Устанавливаем темную тему по умолчанию
    page.theme_mode = ft.ThemeMode.DARK
    update_theme_colors()
    page.update()
    show_settings = False  # Показывает/скрывает слайдеры
    
    # Запускаем мониторинг новых сообщений из Telegram
    page.run_task(check_new_messages)


ft.app(target=main)