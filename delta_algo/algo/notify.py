"""Optional Telegram alerts. Set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID in .env to enable."""
import threading
import requests
from algo.settings import env


class Notifier:
    def __init__(self):
        self.token, self.chat = env("TELEGRAM_BOT_TOKEN"), env("TELEGRAM_CHAT_ID")

    @property
    def enabled(self):
        return bool(self.token and self.chat)

    def send(self, text):
        if not self.enabled:
            return

        def _go():
            try:
                requests.post(f"https://api.telegram.org/bot{self.token}/sendMessage",
                              json=dict(chat_id=self.chat, text=text), timeout=10)
            except requests.RequestException:
                pass
        threading.Thread(target=_go, daemon=True).start()
