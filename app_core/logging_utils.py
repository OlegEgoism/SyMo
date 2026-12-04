from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import IO, Optional, Union

from logging.handlers import RotatingFileHandler

from .constants import APP_LOG_FILE, LOG_FILE

_LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"
_APP_LOG_MAX_BYTES = 1024 * 1024
_PRIVATE_MODE = 0o600


def open_private_log(path: Union[str, Path]) -> IO[str]:
    """Открыть лог на дозапись только для владельца: в логах история нажатий, ID
    пользователей Telegram и события питания. Права файла, созданного прежними версиями,
    и его копии после ротации (.1) тоже сужаются."""
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, _PRIVATE_MODE)
    try:
        os.fchmod(fd, _PRIVATE_MODE)
        fh = os.fdopen(fd, "a", encoding="utf-8")
    except BaseException:
        os.close(fd)
        raise
    restrict_existing(f"{path}.1")
    return fh


def restrict_existing(*paths: Union[str, Path]) -> None:
    for path in paths:
        try:
            os.chmod(path, _PRIVATE_MODE)
        except OSError:
            pass


class _PrivateRotatingFileHandler(RotatingFileHandler):
    def _open(self) -> IO[str]:
        return open_private_log(self.baseFilename)


def setup_logging(level: int = logging.INFO) -> None:
    """Диагностический лог в stderr и в ~/.symo_app.log: из файла его можно сохранить
    в настройках и приложить к сообщению об ошибке. Повторный вызов ничего не меняет."""
    root = logging.getLogger()
    if root.handlers:
        return
    logging.basicConfig(level=level, format=_LOG_FORMAT)
    try:
        handler = _PrivateRotatingFileHandler(APP_LOG_FILE, maxBytes=_APP_LOG_MAX_BYTES, backupCount=1,
                                              encoding="utf-8")
    except OSError as e:
        logging.getLogger(__name__).warning("Не удалось открыть %s: %s", APP_LOG_FILE, e)
        return
    handler.setFormatter(logging.Formatter(_LOG_FORMAT))
    root.addHandler(handler)


class MetricsLogWriter:
    """Пишет строки метрик в открытый файл; ротация по позиции записи, без stat()."""

    def __init__(self, path: Path = LOG_FILE) -> None:
        self.path = Path(path)
        self._fh: Optional[IO[str]] = None
        # Старый лог остаётся на диске и при выключенной записи метрик.
        restrict_existing(self.path, f"{self.path}.1")

    def _open(self) -> IO[str]:
        if self._fh is None or self._fh.closed:
            self._fh = open_private_log(self.path)
        return self._fh

    def write(self, line: str, max_bytes: int) -> None:
        fh = self._open()
        fh.write(line)
        fh.flush()
        if fh.tell() > max_bytes:
            self.rotate()

    def rotate(self) -> None:
        self.close()
        backup = self.path.with_suffix(self.path.suffix + ".1")
        try:
            if backup.exists():
                backup.unlink()
            if self.path.exists():
                self.path.rename(backup)
        except OSError as e:
            logging.getLogger(__name__).warning("Ошибка ротации лога: %s", e)

    def ensure_exists(self) -> None:
        if not self.path.exists():
            self.path.touch(mode=_PRIVATE_MODE)

    def close(self) -> None:
        if self._fh is not None:
            try:
                self._fh.close()
            except OSError:
                pass
            self._fh = None
