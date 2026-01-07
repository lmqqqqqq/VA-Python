import json
import os
import time
from datetime import datetime
from typing import Dict, List, Optional
import threading
import queue

class MessageSync:
    """Класс для синхронизации сообщений между Telegram ботом и GUI"""
    
    def __init__(self, sync_file: str = "chat_history/sync_messages.json"):
        self.sync_file = sync_file
        self.message_queue = queue.Queue()
        self.last_check_time = 0
        self._ensure_sync_file()
    
    def _ensure_sync_file(self):
        """Создает файл синхронизации если его нет"""
        os.makedirs(os.path.dirname(self.sync_file), exist_ok=True)
        if not os.path.exists(self.sync_file):
            with open(self.sync_file, 'w', encoding='utf-8') as f:
                json.dump([], f, ensure_ascii=False, indent=2)
    
    def add_telegram_message(self, user_id: int, chat_id: str, sender: str, text: str, is_user: bool = True):
        """Добавляет сообщение из Telegram в общую историю"""
        try:
            # Загружаем существующие сообщения
            if os.path.exists(self.sync_file):
                with open(self.sync_file, 'r', encoding='utf-8') as f:
                    messages = json.load(f)
            else:
                messages = []
            
            # Создаем новое сообщение
            new_message = {
                "id": f"telegram_{user_id}_{chat_id}_{int(time.time())}",
                "source": "telegram",
                "user_id": user_id,
                "chat_id": chat_id,
                "sender": sender,
                "text": text,
                "is_user": is_user,
                "timestamp": datetime.now().strftime("%H:%M"),
                "created_at": time.time()
            }
            
            # Добавляем в список
            messages.append(new_message)
            
            # Сохраняем обратно
            with open(self.sync_file, 'w', encoding='utf-8') as f:
                json.dump(messages, f, ensure_ascii=False, indent=2)
            
            # Добавляем в очередь для GUI
            self.message_queue.put(new_message)
            
            print(f"📱 Telegram сообщение синхронизировано: {sender}: {text[:50]}...")
            
        except Exception as e:
            print(f"❌ Ошибка синхронизации Telegram сообщения: {e}")
    
    def add_gui_message(self, chat_id: str, sender: str, text: str, is_user: bool = True):
        """Добавляет сообщение из GUI в общую историю"""
        try:
            # Загружаем существующие сообщения
            if os.path.exists(self.sync_file):
                with open(self.sync_file, 'r', encoding='utf-8') as f:
                    messages = json.load(f)
            else:
                messages = []
            
            # Создаем новое сообщение
            new_message = {
                "id": f"gui_{chat_id}_{int(time.time())}",
                "source": "gui",
                "chat_id": chat_id,
                "sender": sender,
                "text": text,
                "is_user": is_user,
                "timestamp": datetime.now().strftime("%H:%M"),
                "created_at": time.time()
            }
            
            # Добавляем в список
            messages.append(new_message)
            
            # Сохраняем обратно
            with open(self.sync_file, 'w', encoding='utf-8') as f:
                json.dump(messages, f, ensure_ascii=False, indent=2)
            
            print(f"🖥️ GUI сообщение синхронизировано: {sender}: {text[:50]}...")
            
        except Exception as e:
            print(f"❌ Ошибка синхронизации GUI сообщения: {e}")
    
    def get_new_messages(self, since_time: Optional[float] = None) -> List[Dict]:
        """Получает новые сообщения с указанного времени"""
        try:
            if not os.path.exists(self.sync_file):
                return []
            
            with open(self.sync_file, 'r', encoding='utf-8') as f:
                messages = json.load(f)
            
            if since_time is None:
                since_time = self.last_check_time
            
            # Фильтруем новые сообщения
            new_messages = [msg for msg in messages if msg.get('created_at', 0) > since_time]
            
            # Обновляем время последней проверки
            if messages:
                self.last_check_time = max(msg.get('created_at', 0) for msg in messages)
            
            return new_messages
            
        except Exception as e:
            print(f"❌ Ошибка получения новых сообщений: {e}")
            return []
    
    def get_messages_for_chat(self, chat_id: str, limit: int = 50) -> List[Dict]:
        """Получает сообщения для конкретного чата"""
        try:
            if not os.path.exists(self.sync_file):
                return []
            
            with open(self.sync_file, 'r', encoding='utf-8') as f:
                messages = json.load(f)
            
            # Фильтруем сообщения для данного чата
            chat_messages = [msg for msg in messages if msg.get('chat_id') == chat_id]
            
            # Возвращаем последние сообщения
            return chat_messages[-limit:] if limit else chat_messages
            
        except Exception as e:
            print(f"❌ Ошибка получения сообщений чата: {e}")
            return []
    
    def get_all_chats(self) -> List[str]:
        """Получает список всех чатов"""
        try:
            if not os.path.exists(self.sync_file):
                return []
            
            with open(self.sync_file, 'r', encoding='utf-8') as f:
                messages = json.load(f)
            
            # Получаем уникальные chat_id
            chat_ids = list(set(msg.get('chat_id') for msg in messages if msg.get('chat_id')))
            return chat_ids
            
        except Exception as e:
            print(f"❌ Ошибка получения списка чатов: {e}")
            return []
    
    def clear_old_messages(self, days: int = 7):
        """Очищает старые сообщения"""
        try:
            if not os.path.exists(self.sync_file):
                return
            
            with open(self.sync_file, 'r', encoding='utf-8') as f:
                messages = json.load(f)
            
            # Вычисляем время для удаления
            cutoff_time = time.time() - (days * 24 * 60 * 60)
            
            # Фильтруем сообщения
            filtered_messages = [msg for msg in messages if msg.get('created_at', 0) > cutoff_time]
            
            # Сохраняем обратно
            with open(self.sync_file, 'w', encoding='utf-8') as f:
                json.dump(filtered_messages, f, ensure_ascii=False, indent=2)
            
            print(f"🧹 Удалено {len(messages) - len(filtered_messages)} старых сообщений")
            
        except Exception as e:
            print(f"❌ Ошибка очистки старых сообщений: {e}")

# Глобальный экземпляр для синхронизации
message_sync = MessageSync() 