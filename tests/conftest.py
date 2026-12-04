"""Тесты не трогают настоящие файлы пользователя: HOME подменяется до импорта
app_core (пути настроек вычисляются при импорте)."""
import os
import sys
import tempfile
import warnings
from pathlib import Path

os.environ["HOME"] = tempfile.mkdtemp(prefix="symo-tests-")

# PyGObject 3.52+ сам выдаёт это предупреждение, загружая оверрайды модуля Secret;
# SyMo уже использует GLibUnix.signal_add (app_core/app.py).
warnings.filterwarnings("ignore", message=r"GLib\.unix_signal_add_full is deprecated",
                        category=DeprecationWarning)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import gi  # noqa: E402

gi.require_version("Gtk", "3.0")

from app_core.localization import set_language  # noqa: E402

set_language("en")

from app_core import secret_store  # noqa: E402

# Тесты не должны писать в настоящую связку ключей пользователя.
secret_store._SCHEMA = None
