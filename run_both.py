#!/usr/bin/env python3
"""
Скрипт для запуска GUI приложения и Telegram бота одновременно
"""

import subprocess
import sys
import time
import os
from threading import Thread

def run_gui():
    """Запускает GUI приложение"""
    try:
        print("🚀 Запуск GUI приложения...")
        subprocess.run([sys.executable, "tgbot.py"], check=True)
    except KeyboardInterrupt:
        print("🛑 GUI приложение остановлено")
    except Exception as e:
        print(f"❌ Ошибка запуска GUI: {e}")

def run_telegram_bot():
    """Запускает Telegram бота"""
    try:
        print("🤖 Запуск Telegram бота...")
        subprocess.run([sys.executable, "telegram_bot.py"], check=True)
    except KeyboardInterrupt:
        print("🛑 Telegram бот остановлен")
    except Exception as e:
        print(f"❌ Ошибка запуска Telegram бота: {e}")

def main():
    """Основная функция"""
    print("🎯 Запуск голосового помощника...")
    print("📱 GUI приложение + Telegram бот")
    print("=" * 50)
    
    # Проверяем наличие необходимых файлов
    required_files = ["tgbot.py", "telegram_bot.py"]
    for file in required_files:
        if not os.path.exists(file):
            print(f"❌ Файл {file} не найден!")
            return
    
    # Проверяем наличие .env файла
    # if not os.path.exists(".env"):
    #     print("⚠️  Файл .env не найден!")
    #     print("📝 Создайте файл .env на основе config_example.env")
    #     print("🔑 Получите токен Telegram бота у @BotFather")
    #     return
    
    # Запускаем оба приложения в отдельных потоках
    gui_thread = Thread(target=run_gui, daemon=True)
    bot_thread = Thread(target=run_telegram_bot, daemon=True)
    
    try:
        gui_thread.start()
        time.sleep(2)  # Небольшая задержка
        bot_thread.start()
        
        print("✅ Оба приложения запущены!")
        print("🖥️  GUI: http://localhost:8550")
        print("📱 Telegram: найдите вашего бота")
        print("🛑 Нажмите Ctrl+C для остановки")
        
        # Ждем завершения
        while True:
            time.sleep(1)
            
    except KeyboardInterrupt:
        print("\n🛑 Остановка приложений...")
        print("👋 До свидания!")

if __name__ == "__main__":
    main() 