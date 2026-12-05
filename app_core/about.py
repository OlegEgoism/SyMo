"""Окно «О программе»: версия, ссылки, лицензия и ручная проверка обновлений."""
from __future__ import annotations

from pathlib import Path
from typing import Callable, Optional

from gi.repository import GdkPixbuf, GLib, Gtk

from .constants import APP_NAME, APP_VERSION
from .localization import tr

PROJECT_URL = "https://github.com/OlegEgoism/SyMo"
# Кнопка «Проверить обновления» не закрывает окно: ответ с этим кодом обрабатывается отдельно.
_RESPONSE_CHECK_UPDATES = 1


def _logo() -> Optional[GdkPixbuf.Pixbuf]:
    # Исходники: корень репозитория; сборка Nuitka: каталог app/ рядом с app_core.
    path = Path(__file__).resolve().parent.parent / "logo.png"
    try:
        return GdkPixbuf.Pixbuf.new_from_file_at_size(str(path), 128, 128)
    except GLib.Error:
        return None


def show_about(on_check_updates: Callable[[], None]) -> Gtk.AboutDialog:
    dialog = Gtk.AboutDialog()
    dialog.set_program_name(APP_NAME)
    dialog.set_version(APP_VERSION)
    dialog.set_comments(tr('about_comments'))
    dialog.set_website(PROJECT_URL)
    dialog.set_website_label(PROJECT_URL.removeprefix("https://"))
    dialog.set_copyright("© 2025–2026 OlegEgoism")
    dialog.set_license_type(Gtk.License.GPL_2_0)
    logo = _logo()
    if logo is not None:
        dialog.set_logo(logo)
    dialog.add_button(tr('check_updates_now'), _RESPONSE_CHECK_UPDATES)

    def on_response(d: Gtk.AboutDialog, response: int) -> None:
        if response == _RESPONSE_CHECK_UPDATES:
            on_check_updates()
        else:
            d.destroy()

    dialog.connect("response", on_response)
    dialog.show()
    return dialog
