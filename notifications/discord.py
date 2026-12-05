from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Optional

from app_core import secret_store
from app_core.constants import DISCORD_CONFIG_FILE
from app_core.settings import atomic_write_json, read_json
from notifications.base import normalize_interval, post_with_retries, truncate_message

# requests (~30 мс при запуске) импортируется внутри функций отправки:
# пока Telegram и Discord выключены, он не нужен.
if TYPE_CHECKING:
    from requests import Response

logger = logging.getLogger(__name__)


class DiscordNotifier:
    MAX_MESSAGE_LENGTH = 2000
    _MAX_SEND_RETRIES = 3
    _MAX_RETRY_AFTER_SEC = 30.0

    def __init__(self, autoload: bool = True):
        self.webhook_url: Optional[str] = None
        self.enabled: bool = False
        self.notification_interval: int = 3600
        # False — состояние по расписанию не присылается, только оповещения.
        self.send_status: bool = True
        # Причина последней неудачной отправки — для окна настроек («Проверить»).
        self.last_error: Optional[str] = None
        # Адрес помечен как лежащий в связке ключей, но не прочитался: пустое поле в
        # настройках не должно стирать его из связки.
        self.webhook_unreadable = False
        if autoload:
            self.load_config()

    def configure(self, webhook_url: str, enabled: bool, interval: int, send_status: bool = True) -> None:
        """Задать параметры в памяти, не трогая файл конфигурации."""
        self.webhook_url = (webhook_url or '').strip() or None
        if self.webhook_url:
            self.webhook_unreadable = False
        self.enabled = bool(enabled)
        self.notification_interval = normalize_interval(interval)
        self.send_status = bool(send_status)

    def load_config(self) -> None:
        config = read_json(DISCORD_CONFIG_FILE)
        if config:
            webhook_url = secret_store.load_secret(config, 'DISCORD_WEBHOOK_URL', 'discord_webhook_url')
            self.webhook_unreadable = secret_store.is_unreadable(config, 'DISCORD_WEBHOOK_URL', webhook_url)
            self.configure(
                webhook_url or '',
                config.get('enabled', False),
                config.get('notification_interval', 3600),
                config.get('send_status', True),
            )
            # Адрес webhook из старых версий лежит в файле открытым текстом: переносим в связку ключей.
            if config.get('DISCORD_WEBHOOK_URL') and secret_store.available():
                self._write_config()

    def save_config(self, webhook_url: str, enabled: bool, interval: int, send_status: bool = True) -> bool:
        self.configure(webhook_url, enabled, interval, send_status)
        return self._write_config()

    def _write_config(self) -> bool:
        try:
            atomic_write_json(DISCORD_CONFIG_FILE, {
                **secret_store.save_secret('DISCORD_WEBHOOK_URL', 'discord_webhook_url', self.webhook_url,
                                           unreadable=self.webhook_unreadable),
                'enabled': self.enabled,
                'notification_interval': self.notification_interval,
                'send_status': self.send_status,
            }, mode=0o600)
            return True
        except Exception as e:
            logger.exception("Ошибка сохранения конфигурации Discord: %s", e)
            return False

    def send_message(self, message: str, force: bool = False) -> bool:
        import requests
        if (not force and not self.enabled) or not self.webhook_url:
            return False
        payload = {
            "content": truncate_message(message, self.MAX_MESSAGE_LENGTH),
            "username": "System Monitor",
        }
        try:
            response = post_with_retries(
                lambda: requests.post(self.webhook_url, json=payload, timeout=(3, 7)),
                channel="Discord",
                max_attempts=self._MAX_SEND_RETRIES,
                retry_after=self._extract_retry_after,
            )
        except Exception as e:
            self.last_error = e.__class__.__name__
            logger.exception("Ошибка отправки сообщения в Discord: %s", e.__class__.__name__)
            return False
        if response is None:
            self.last_error = "no connection to discord.com"
            return False
        if response.status_code not in (200, 204):
            try:
                message = response.json().get("message")
            except (ValueError, AttributeError):
                message = None
            self.last_error = f"HTTP {response.status_code}: {message}" if message else f"HTTP {response.status_code}"
            logger.error("Ошибка отправки в Discord: %s", self.last_error)
            return False
        self.last_error = None
        return True

    @classmethod
    def _extract_retry_after(cls, response: Response) -> float:
        try:
            retry_after = float(response.json().get("retry_after", 1.0))
        except (TypeError, ValueError, AttributeError):
            return 1.0
        return max(0.1, min(cls._MAX_RETRY_AFTER_SEC, retry_after))
