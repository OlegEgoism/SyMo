import json

from app_core import localization
from app_core.localization import format_uptime
from app_core.settings import normalize_settings, read_json, sanitize_ping_host


def test_corrupted_json_is_set_aside(tmp_path):
    path = tmp_path / "s.json"
    path.write_text('{"cpu": false,')
    assert read_json(path) == {}
    assert not path.exists()
    assert [p.read_text() for p in tmp_path.glob("s.json.bad-*")] == ['{"cpu": false,']


def test_non_utf8_and_non_object_are_set_aside(tmp_path):
    path = tmp_path / "s.json"
    path.write_bytes(b'{"a": "\xff"}')
    assert read_json(path) == {} and not path.exists()
    path.write_text("[1, 2]")
    assert read_json(path) == {} and not path.exists()


def test_valid_and_missing_files(tmp_path):
    path = tmp_path / "s.json"
    assert read_json(path) == {}
    path.write_text(json.dumps({"cpu": False}))
    assert read_json(path) == {"cpu": False}


def test_normalize_settings_sanitizes_values():
    s = normalize_settings({"language": " RU ", "ping_host": "-f evil", "alert_ram_percent": 500,
                            "disk_path": "home", "log_interval_sec": 0, "graph_line_color": "#ABCDEF"})
    assert s["language"] == "ru"
    assert s["ping_host"] == "8.8.8.8"
    assert s["alert_ram_percent"] == 100
    assert s["disk_path"] == "/"
    assert s["log_interval_sec"] == 1
    assert s["graph_line_color_cpu"] == "#abcdef"
    assert normalize_settings({"language": "xx"})["language"] is None
    assert normalize_settings({})["check_updates"] is True
    assert normalize_settings({"update_last_check": "bad"})["update_last_check"] == 0.0
    assert s["menu_order"][-1] == "show_system_info" and "battery" in s["menu_order"]


def test_ping_host():
    assert sanitize_ping_host("example.org") == "example.org"
    assert sanitize_ping_host("2001:db8::1") == "2001:db8::1"
    assert sanitize_ping_host("a b") == "8.8.8.8"


def test_unknown_language_falls_back_to_english():
    localization.set_language("xx")
    assert localization.get_language() == "en"


def test_format_uptime_plurals():
    localization.set_language("ru")
    try:
        assert format_uptime("1 day, 2:03:04") == "1 день, 2:03:04"
        assert format_uptime("3 days, 2:03:04") == "3 дня, 2:03:04"
        assert format_uptime("11 days, 2:03:04") == "11 дней, 2:03:04"
        assert format_uptime("2:03:04") == "2:03:04"
    finally:
        localization.set_language("en")


def test_keyboard_counter_is_opt_in(monkeypatch):
    from app_core.input_counters import InputCounters
    assert normalize_settings({})["keyboard_clicks"] is False
    # Кто уже включил счётчик, тот его и сохраняет.
    assert normalize_settings({"keyboard_clicks": True})["keyboard_clicks"] is True

    monkeypatch.setenv("XDG_SESSION_TYPE", "x11")
    started = []
    monkeypatch.setattr(InputCounters, "_start", lambda self, kind: started.append(kind) or object())
    counters = InputCounters()
    counters.sync(normalize_settings({}))
    assert started == ["mouse"] and counters.keyboard_listener is None


def test_message_over_settings_accepts_clicks():
    from gi.repository import Gtk
    from app_core.dialogs import SettingsDialog
    from app_core.ui import show_message

    settings = SettingsDialog(None, normalize_settings({}))
    settings.show()
    message = show_message("Error", "Please enter the bot token and chat ID", settings)
    try:
        ok_button = message.get_widget_for_response(Gtk.ResponseType.OK)
        # GTK отдаёт клики только окну, захватившему ввод (модальному), и его потомкам.
        grab = Gtk.grab_get_current()
        assert grab is None or ok_button.is_ancestor(grab)
    finally:
        message.destroy()
        settings.destroy()


def test_malformed_values_do_not_break_startup(tmp_path):
    from app_core.settings import load_settings
    path = tmp_path / "settings.json"
    # Infinity модуль json принимает; такой файл раньше не давал SyMo запуститься.
    path.write_text('{"menu_order": 5, "max_log_mb": Infinity, "graph_history_minutes": -Infinity, '
                    '"update_last_check": Infinity, "cpu": "false", "logging_enabled": 1}')
    settings = load_settings(path)
    assert settings["menu_order"] == normalize_settings({})["menu_order"]
    assert settings["max_log_mb"] == 5 and settings["graph_history_minutes"] == 5
    assert settings["update_last_check"] == 0.0
    assert settings["cpu"] is True and settings["logging_enabled"] is True
    assert normalize_settings({"menu_order": True})["menu_order"] == settings["menu_order"]


def test_counters_hidden_from_menu_where_they_cannot_work():
    from app_core.app import visible_menu_keys
    settings = normalize_settings({"keyboard_clicks": True, "mouse_clicks": True})
    assert "mouse_clicks" in visible_menu_keys(settings, True)
    hidden = visible_menu_keys(settings, False)
    assert "mouse_clicks" not in hidden and "keyboard_clicks" not in hidden and "cpu" in hidden


def test_tray_warning_only_in_gnome_without_watcher(monkeypatch):
    from app_core import app
    monkeypatch.setattr(app, "tray_watcher_present", lambda: False)
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "XFCE")
    assert not app.tray_needs_extension()          # старая панель покажет значок и так
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "ubuntu:GNOME")
    assert app.tray_needs_extension()
    monkeypatch.setattr(app, "tray_watcher_present", lambda: True)
    assert not app.tray_needs_extension()


def test_settings_window_layout():
    from gi.repository import Gtk
    from app_core.about import show_about
    from app_core.dialogs import SettingsDialog
    from app_core.localization import tr

    dialog = SettingsDialog(None, normalize_settings({}))
    try:
        stack = dialog.get_content_area().get_children()[1]
        assert "license" not in [child_name for child_name in (stack.child_get_property(c, "name")
                                                               for c in stack.get_children())]
        assert dialog.telegram_connect_button.get_label() == tr('telegram_connect')
        assert not dialog.groups_expander.get_expanded()
        # Без флажка «Присылать состояние» интервал недоступен: по каналу идут только оповещения.
        dialog.telegram_send_status_check.set_active(False)
        assert not dialog.interval_spin.get_sensitive()
    finally:
        dialog.destroy()
    about = show_about(lambda: None)
    try:
        assert isinstance(about, Gtk.AboutDialog) and about.get_version()
    finally:
        about.destroy()


def test_menu_order_groups_readings_before_actions():
    from app_core.settings import normalize_menu_order
    # Старый порядок: действие между показателями, «Обзора» ещё нет.
    order = normalize_menu_order(['ram', 'show_lock', 'cpu', 'swap', 'disk', 'net', 'keyboard_clicks', 'mouse_clicks',
                                  'uptime', 'battery', 'gpu', 'show_power_off', 'show_reboot', 'show_timer',
                                  'ping_network', 'show_system_info'])
    assert order[:2] == ['ram', 'cpu'] and order.index('gpu') < order.index('show_lock')
    # Новый пункт встаёт на своё место по умолчанию — первым среди действий, а не в конец.
    assert order[order.index('gpu') + 1] == 'show_overview'


def test_menu_tab_history_presets_and_advanced_tab():
    from app_core.dialogs import SettingsDialog
    from app_core.localization import format_duration

    assert format_duration(5) == "5 min" and format_duration(120) == "2 h" and format_duration(90) == "90 min"
    dialog = SettingsDialog(None, normalize_settings({"graph_history_minutes": 45, "show_reboot": False}))
    try:
        stack = dialog.get_content_area().get_children()[1]
        assert [stack.child_get_property(c, "name") for c in stack.get_children()] == \
            ["display", "menu", "poll_interval", "notify", "graphs", "advanced"]
        # Порядок — кнопками ▲▼; флажок отвечает за показ пункта.
        assert dialog.metrics_order.keys()[:2] == ['cpu', 'ram']
        dialog.metrics_order.move(0, 1)
        dialog.metrics_order.move(0, -1)              # первый пункт выше не поднимается
        assert dialog.get_menu_order()[:2] == ['ram', 'cpu']
        assert dialog.get_menu_visibility()['show_reboot'] is False
        assert all(key not in dialog.metrics_order.keys() for key in dialog.actions_order.keys())
        # Значение не из готовых вариантов (из старой версии) сохраняется.
        assert dialog.get_graph_history_minutes() == 45
        dialog.graph_history_combo.set_active_id("480")
        assert dialog.get_graph_history_minutes() == 480
    finally:
        dialog.destroy()
