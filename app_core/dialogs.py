from __future__ import annotations

import json
import logging
import threading
from typing import Callable, Dict, Optional

from gi.repository import Gdk, GLib, GObject, Gtk

from . import autostart
from .constants import (
    ALERT_DEFAULTS,
    APP_LOG_FILE,
    LOG_INTERVAL_DEFAULT_SEC,
    LOG_INTERVAL_MAX_SEC,
    LOG_INTERVAL_MIN_SEC,
    PING_HOST_DEFAULT,
    LOG_FILE,
    TELEGRAM_CONFIG_FILE,
    DISCORD_CONFIG_FILE,
    GRAPH_HISTORY_MINUTES_DEFAULT,
    GRAPH_HISTORY_PRESETS,
    GRAPH_LINE_COLOR_FALLBACK,
    LOG_MAX_MB_MAX,
    LOG_MAX_MB_MIN,
    POLL_INTERVAL_DEFAULT_SEC,
    POLL_INTERVAL_MAX_SEC,
    POLL_INTERVAL_MIN_SEC,
    METRIC_MENU_KEYS,
)
from .input_counters import InputCounters, is_wayland_session
from .localization import format_duration, tr
from .settings import (
    atomic_write_json,
    default_settings,
    normalize_menu_order,
    normalize_settings,
    read_json,
    sanitize_graph_history_minutes,
    sanitize_poll_interval,
)
from .system_usage import list_disk_mounts
from .ui import show_message
from notifications import TelegramNotifier, DiscordNotifier
from notifications.telegram import is_valid_chat_id

logger = logging.getLogger(__name__)

# Пункт меню → ключ перевода его подписи на вкладке «Меню».
MENU_LABEL_KEYS = {
    'cpu': 'cpu_info', 'ram': 'ram_loading', 'swap': 'swap_loading', 'disk': 'disk_loading', 'net': 'lan_speed',
    'keyboard_clicks': 'keyboard_clicks', 'mouse_clicks': 'mouse_clicks', 'uptime': 'uptime_label',
    'battery': 'battery_label', 'gpu': 'gpu_label', 'show_overview': 'overview', 'show_power_off': 'power_off',
    'show_reboot': 'reboot', 'show_lock': 'lock', 'show_timer': 'scheduler', 'ping_network': 'ping_network',
    'show_system_info': 'system_info',
}


class _OrderList(Gtk.Box):
    """Пункты меню одной группы: флажок «показывать» и кнопки ▲▼ вместо перетаскивания,
    о котором никто не догадывался."""

    def __init__(self, items: list[tuple[str, str, bool]]) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        self._items = [list(item) for item in items]
        self._rebuild()

    def keys(self) -> list[str]:
        return [key for key, _label, _shown in self._items]

    def visibility(self) -> Dict[str, bool]:
        return {key: bool(shown) for key, _label, shown in self._items}

    def move(self, index: int, step: int) -> None:
        target = index + step
        if 0 <= target < len(self._items):
            self._items[index], self._items[target] = self._items[target], self._items[index]
            self._rebuild()

    def _rebuild(self) -> None:
        for child in self.get_children():
            child.destroy()
        last = len(self._items) - 1
        for index, (_key, label, shown) in enumerate(self._items):
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
            check = Gtk.CheckButton(label=label)
            check.set_active(shown)
            check.connect("toggled", lambda button, i=index: self._items[i].__setitem__(2, button.get_active()))
            row.pack_start(check, True, True, 0)
            # pack_end кладёт справа налево: сначала ▼, потом ▲.
            for symbol, tooltip_key, step, allowed in (("▼", 'move_down', 1, index < last),
                                                       ("▲", 'move_up', -1, index > 0)):
                button = Gtk.Button(label=symbol)
                button.set_relief(Gtk.ReliefStyle.NONE)
                button.set_tooltip_text(tr(tooltip_key))
                button.set_sensitive(allowed)
                button.connect("clicked", lambda _button, i=index, s=step: self.move(i, s))
                row.pack_end(button, False, False, 0)
            self.add(row)
        self.show_all()


class SettingsDialog(Gtk.Dialog):
    _css_installed = False

    def __init__(self, parent: Optional[Gtk.Widget], visibility: Dict,
                 on_replace_settings: Optional[Callable[[Dict, str], None]] = None,
                 pause_telegram_bot: Optional[Callable[[], None]] = None):
        super().__init__(title=tr('settings_label'),
                         transient_for=parent if (parent and parent.get_mapped()) else None,
                         flags=0)
        # Не модальное: модальное окно забирает весь ввод приложения, и в окнах поверх него
        # (ошибка проверки Telegram, сохранение лога, подтверждение выключения) не нажимались кнопки.
        self.set_destroy_with_parent(True)
        self.set_default_size(760, 600)
        self.add_buttons(tr('cancel_label'), Gtk.ResponseType.CANCEL,
                         tr('apply_label'), Gtk.ResponseType.OK)
        self.visibility_settings = visibility
        # Сброс и импорт заменяют все настройки сразу, минуя «Применить».
        self._on_replace_settings = on_replace_settings
        # «Подключить бота» ждёт сообщение боту; работающий бот SyMo забрал бы его себе.
        self._pause_telegram_bot = pause_telegram_bot
        self._connect_stop: Optional[threading.Event] = None
        self._connect_dialog: Optional[Gtk.Dialog] = None
        self._destroyed = False
        self.connect("destroy", self._on_destroy)

        box = self.get_content_area()
        box.set_border_width(10)
        self._apply_styles()

        switcher = Gtk.StackSwitcher()
        switcher.set_halign(Gtk.Align.CENTER)
        switcher.set_margin_bottom(8)
        box.pack_start(switcher, False, False, 0)

        stack = Gtk.Stack()
        stack.set_transition_type(Gtk.StackTransitionType.SLIDE_LEFT_RIGHT)
        stack.set_transition_duration(250)
        switcher.set_stack(stack)
        box.pack_start(stack, True, True, 0)

        def build_page() -> Gtk.Box:
            scroller = Gtk.ScrolledWindow()
            scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
            scroller.set_shadow_type(Gtk.ShadowType.NONE)
            page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
            page.set_border_width(4)
            scroller.add(page)
            return scroller, page

        general_scroller, general_content = build_page()
        menu_scroller, menu_content = build_page()
        interval_scroller, interval_content = build_page()
        notification_scroller, notification_content = build_page()
        graphs_scroller, graphs_content = build_page()
        advanced_scroller, advanced_content = build_page()
        stack.add_titled(general_scroller, "display", tr('display_tab'))
        stack.add_titled(menu_scroller, "menu", tr('menu_tab'))
        stack.add_titled(interval_scroller, "poll_interval", tr('poll_interval_tab'))
        stack.add_titled(notification_scroller, "notify", tr('notification_section'))
        stack.add_titled(graphs_scroller, "graphs", tr('graphs_tab'))
        stack.add_titled(advanced_scroller, "advanced", tr('advanced_tab'))

        def card(title: str) -> Gtk.Box:
            frame = Gtk.Frame(label=title)
            frame.get_style_context().add_class("settings-card")
            frame.set_margin_bottom(4)
            content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            content.set_border_width(10)
            frame.add(content)
            return frame, content

        visibility_card, visibility_content = card(tr('display_section'))
        general_content.add(visibility_card)

        def add_check(label_key: str, key: str):
            chk = Gtk.CheckButton(label=tr(label_key))
            chk.set_active(self.visibility_settings.get(key, True))
            visibility_content.add(chk)
            return chk

        self.tray_cpu_check = add_check('cpu_tray', 'tray_cpu')
        self.tray_ram_check = add_check('ram_tray', 'tray_ram')

        tray_icon_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        tray_icon_label = Gtk.Label(label=tr('tray_icon_label'))
        tray_icon_label.set_xalign(0)
        self.tray_icon_combo = Gtk.ComboBoxText()
        self.tray_icon_combo.append('logo', tr('tray_icon_logo'))
        self.tray_icon_combo.append('meter', tr('tray_icon_meter'))
        self.tray_icon_combo.set_active_id(self.visibility_settings.get('tray_icon', 'logo'))
        self.tray_icon_combo.set_tooltip_text(tr('tray_icon_hint'))
        tray_icon_box.pack_start(tray_icon_label, False, False, 0)
        tray_icon_box.pack_start(self.tray_icon_combo, False, False, 0)
        visibility_content.add(tray_icon_box)

        # «Дополнительно»: диск и хост для пинга, журнал, затем сброс/экспорт/импорт.
        metrics_card, metrics_content = card(tr('metrics_section'))
        advanced_content.add(metrics_card)

        def labeled_row(content: Gtk.Box, label_text: str, widget: Gtk.Widget, width_chars: int = 28) -> None:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            label = Gtk.Label(label=label_text)
            label.set_xalign(0)
            label.set_width_chars(width_chars)
            row.pack_start(label, False, False, 0)
            row.pack_start(widget, False, False, 0)
            content.add(row)

        self.disk_combo = Gtk.ComboBoxText()
        current_disk = self.visibility_settings.get('disk_path', '/')
        mounts = list_disk_mounts()
        if current_disk not in mounts:
            mounts.append(current_disk)
        for mount in mounts:
            self.disk_combo.append(mount, mount)
        self.disk_combo.set_active_id(current_disk)
        labeled_row(metrics_content, tr('disk_path_label'), self.disk_combo)

        self.ping_host_entry = Gtk.Entry()
        self.ping_host_entry.set_text(self.visibility_settings.get('ping_host', PING_HOST_DEFAULT))
        self.ping_host_entry.set_placeholder_text(PING_HOST_DEFAULT)
        self.ping_host_entry.set_width_chars(24)
        labeled_row(metrics_content, tr('ping_host_label'), self.ping_host_entry)

        manage_card, manage_content = card(tr('settings_manage_section'))
        manage_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        for label_key, handler in (('settings_reset', self._reset_settings),
                                   ('settings_export', self._export_settings),
                                   ('settings_import', self._import_settings)):
            button = Gtk.Button(label=tr(label_key))
            button.connect("clicked", handler)
            manage_box.pack_start(button, False, False, 0)
        manage_content.add(manage_box)

        startup_card, startup_content = card(tr('startup_section'))
        general_content.add(startup_card)
        self.autostart_check = Gtk.CheckButton(label=tr('autostart_on_login'))
        self.autostart_check.set_active(autostart.is_enabled())
        startup_content.add(self.autostart_check)
        self.check_updates_check = Gtk.CheckButton(label=tr('check_updates_label'))
        self.check_updates_check.set_active(bool(self.visibility_settings.get('check_updates', True)))
        startup_content.add(self.check_updates_check)

        intervals_card, intervals_content = card(tr('poll_interval_section'))
        interval_content.add(intervals_card)

        def add_interval_row(label: str, setting_key: str):
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            row_label = Gtk.Label(label=label)
            row_label.set_xalign(0)
            row_label.set_width_chars(26)
            spin = Gtk.SpinButton.new_with_range(POLL_INTERVAL_MIN_SEC, POLL_INTERVAL_MAX_SEC, 1)
            spin.set_width_chars(8)
            spin.set_value(sanitize_poll_interval(self.visibility_settings.get(setting_key, POLL_INTERVAL_DEFAULT_SEC)))
            row.pack_start(row_label, False, False, 0)
            row.pack_start(spin, False, False, 0)
            intervals_content.add(row)
            return spin

        self.tray_cpu_interval_spin = add_interval_row(tr('cpu_tray'), 'tray_cpu_interval_sec')
        self.tray_ram_interval_spin = add_interval_row(tr('ram_tray'), 'tray_ram_interval_sec')
        self.cpu_interval_spin = add_interval_row(tr('cpu_info').strip(), 'cpu_interval_sec')
        self.ram_interval_spin = add_interval_row(tr('ram_loading'), 'ram_interval_sec')
        self.net_interval_spin = add_interval_row(tr('lan_speed'), 'net_interval_sec')
        self.disk_interval_spin = add_interval_row(tr('disk_loading'), 'disk_interval_sec')
        self.swap_interval_spin = add_interval_row(tr('swap_loading'), 'swap_interval_sec')

        menu_hint = Gtk.Label(label=tr('menu_tab_hint'))
        menu_hint.set_xalign(0)
        menu_hint.set_line_wrap(True)
        menu_content.add(menu_hint)

        def order_items(keys: list[str]) -> list[tuple[str, str, bool]]:
            items = []
            for key in keys:
                label_key = MENU_LABEL_KEYS[key]
                label = tr(label_key).strip()
                # Подпись как в самом меню: на Wayland счётчики не работают.
                if key in ('keyboard_clicks', 'mouse_clicks') and is_wayland_session():
                    label = InputCounters.unavailable_text(label_key)
                items.append((key, label, bool(self.visibility_settings.get(key, True))))
            return items

        current_order = normalize_menu_order(self.visibility_settings.get('menu_order'))
        self.metrics_order = _OrderList(order_items([key for key in current_order if key in METRIC_MENU_KEYS]))
        self.actions_order = _OrderList(order_items([key for key in current_order if key not in METRIC_MENU_KEYS]))
        for title_key, order_list in (('menu_metrics_group', self.metrics_order),
                                      ('menu_actions_group', self.actions_order)):
            group_card, group_content = card(tr(title_key))
            group_content.add(order_list)
            menu_content.add(group_card)

        logging_card, logging_card_content = card(tr('logging_tab'))
        advanced_content.add(logging_card)

        logging_box = Gtk.Box(spacing=6)
        logging_box.set_margin_bottom(2)
        self.logging_check = Gtk.CheckButton(label=tr('enable_logging'))
        self.logging_check.set_active(self.visibility_settings.get('logging_enabled', True))
        self.logging_check.set_margin_bottom(2)
        logging_box.pack_start(self.logging_check, False, False, 0)

        self.download_button = Gtk.Button(label=tr('download_log'))
        self.download_button.connect("clicked", self.download_log_file)
        self.download_button.set_margin_bottom(2)
        logging_box.pack_end(self.download_button, False, False, 0)
        logging_card_content.add(logging_box)

        logsize_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        logsize_label = Gtk.Label(label=tr('max_log_size_mb'))
        logsize_label.set_xalign(0)
        logsize_label.set_width_chars(28)
        self.logsize_spin = Gtk.SpinButton.new_with_range(LOG_MAX_MB_MIN, LOG_MAX_MB_MAX, 1)
        self.logsize_spin.set_value(int(self.visibility_settings.get('max_log_mb', 5)))
        self.logsize_spin.set_width_chars(8)
        logsize_box.pack_start(logsize_label, False, False, 0)
        logsize_box.pack_start(self.logsize_spin, False, False, 0)
        logging_card_content.add(logsize_box)

        self.log_interval_spin = Gtk.SpinButton.new_with_range(LOG_INTERVAL_MIN_SEC, LOG_INTERVAL_MAX_SEC, 1)
        self.log_interval_spin.set_value(int(self.visibility_settings.get('log_interval_sec', LOG_INTERVAL_DEFAULT_SEC)))
        self.log_interval_spin.set_width_chars(8)
        labeled_row(logging_card_content, tr('log_interval_label'), self.log_interval_spin)
        advanced_content.add(manage_card)

        graphs_card, graphs_card_content = card(tr('graphs_tab'))
        graphs_content.add(graphs_card)

        self.show_zoom_controls_check = Gtk.CheckButton(label=tr('show_graph_zoom_controls'))
        self.show_zoom_controls_check.set_active(self.visibility_settings.get('show_graph_zoom_controls', True))
        self.show_zoom_controls_check.set_margin_bottom(2)
        graphs_card_content.add(self.show_zoom_controls_check)

        # Готовые варианты; значение не из списка (из старых версий) остаётся выбранным.
        self.graph_history_combo = Gtk.ComboBoxText()
        current_history = sanitize_graph_history_minutes(self.visibility_settings.get('graph_history_minutes'))
        for minutes in sorted({*GRAPH_HISTORY_PRESETS, current_history}):
            self.graph_history_combo.append(str(minutes), format_duration(minutes))
        self.graph_history_combo.set_active_id(str(current_history))
        labeled_row(graphs_card_content, tr('graph_history_label'), self.graph_history_combo)

        graph_colors_card, graph_colors_content = card(tr('graph_colors_title'))
        graphs_content.add(graph_colors_card)

        graph_colors_info = Gtk.Label(label=tr('graph_colors_info'))
        graph_colors_info.set_xalign(0)
        graph_colors_info.set_line_wrap(True)
        graph_colors_content.add(graph_colors_info)

        graph_color_rows = [
            ('graph_line_color_cpu', f"{tr('cpu')}"),
            ('graph_line_color_temp', f"{tr('temperature_label')}"),
            ('graph_line_color_ram', f"{tr('ram')}"),
            ('graph_line_color_swap', f"{tr('swap')}"),
            ('graph_line_color_disk', f"{tr('disk')}"),
            ('graph_line_color_net_recv', f"{tr('network')} ↓"),
            ('graph_line_color_net_sent', f"{tr('network')} ↑"),
            ('graph_line_color_keyboard', f"{tr('keyboard_clicks')}"),
            ('graph_line_color_mouse', f"{tr('mouse_clicks')}"),
            ('graph_line_color_battery', f"{tr('battery_label')}"),
            ('graph_line_color_gpu', f"{tr('gpu_label')}"),
        ]
        self.graph_line_color_buttons: dict[str, Gtk.ColorButton] = {}
        for color_key, color_label_text in graph_color_rows:
            graph_color_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            graph_color_label = Gtk.Label(label=color_label_text)
            graph_color_label.set_xalign(0)
            graph_color_label.set_width_chars(28)
            color_button = Gtk.ColorButton()
            color_button.set_use_alpha(False)
            color_button.set_rgba(self._hex_to_rgba(self.visibility_settings.get(color_key, GRAPH_LINE_COLOR_FALLBACK)))
            self.graph_line_color_buttons[color_key] = color_button
            graph_color_box.pack_start(graph_color_label, False, False, 0)
            graph_color_box.pack_start(color_button, False, False, 0)
            graph_colors_content.add(graph_color_box)

        telegram_card, telegram_content = card("Telegram")
        notification_content.add(telegram_card)

        telegram_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        telegram_box.set_margin_bottom(2)
        self.telegram_enable_check = Gtk.CheckButton(label=tr('telegram_notification'))
        telegram_box.pack_start(self.telegram_enable_check, False, False, 0)
        self.telegram_test_button = Gtk.Button(label=tr('check_telegram'))
        self.telegram_test_button.set_halign(Gtk.Align.END)
        self.telegram_test_button.connect("clicked", self.test_telegram)
        telegram_box.pack_end(self.telegram_test_button, False, False, 0)
        self.telegram_connect_button = Gtk.Button(label=tr('telegram_connect'))
        self.telegram_connect_button.set_tooltip_text(tr('telegram_connect_hint'))
        self.telegram_connect_button.connect("clicked", self.connect_telegram)
        telegram_box.pack_end(self.telegram_connect_button, False, False, 0)
        telegram_content.add(telegram_box)

        token_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        token_label = Gtk.Label(label=tr('token_bot'))
        token_label.set_xalign(0)
        token_label.set_width_chars(20)
        self.token_entry = Gtk.Entry()
        self.token_entry.set_placeholder_text("123...:ABC...")
        self.token_entry.set_visibility(False)
        self.token_entry.set_hexpand(True)
        token_box.pack_start(token_label, False, False, 0)
        token_box.pack_start(self.token_entry, True, True, 0)
        token_toggle = Gtk.ToggleButton(label="👁")
        token_toggle.set_relief(Gtk.ReliefStyle.NONE)
        token_toggle.connect("toggled", lambda btn: self.token_entry.set_visibility(btn.get_active()))
        token_box.pack_end(token_toggle, False, False, 0)
        token_box.set_margin_bottom(2)
        telegram_content.add(token_box)

        chat_id_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        chat_id_label = Gtk.Label(label=tr('id_chat'))
        chat_id_label.set_xalign(0)
        chat_id_label.set_width_chars(20)
        self.chat_id_entry = Gtk.Entry()
        self.chat_id_entry.set_placeholder_text("123456789")
        self.chat_id_entry.set_visibility(False)
        self.chat_id_entry.set_hexpand(True)
        chat_id_box.pack_start(chat_id_label, False, False, 0)
        chat_id_box.pack_start(self.chat_id_entry, True, True, 0)
        chat_id_toggle = Gtk.ToggleButton(label="👁")
        chat_id_toggle.set_relief(Gtk.ReliefStyle.NONE)
        chat_id_toggle.connect("toggled", lambda btn: self.chat_id_entry.set_visibility(btn.get_active()))
        chat_id_box.pack_end(chat_id_toggle, False, False, 0)
        chat_id_box.set_margin_bottom(2)
        telegram_content.add(chat_id_box)

        interval_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.telegram_send_status_check, self.interval_spin = self._status_interval_row(interval_box)
        interval_box.set_margin_top(1)
        interval_box.set_margin_bottom(6)
        telegram_content.add(interval_box)

        screenshot_quality_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        screenshot_quality_label = Gtk.Label(label=tr('screenshot_quality'))
        screenshot_quality_label.set_xalign(0)
        screenshot_quality_label.set_width_chars(20)
        self.screenshot_quality_combo = Gtk.ComboBoxText()
        self.screenshot_quality_combo.append("low", tr('quality_low'))
        self.screenshot_quality_combo.append("medium", tr('quality_medium'))
        self.screenshot_quality_combo.append("max", tr('quality_max'))
        self.screenshot_quality_combo.set_active_id("medium")
        screenshot_quality_box.pack_start(screenshot_quality_label, False, False, 0)
        screenshot_quality_box.pack_start(self.screenshot_quality_combo, False, False, 0)
        screenshot_quality_box.set_margin_bottom(6)
        telegram_content.add(screenshot_quality_box)

        allowed_users_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        allowed_users_label = Gtk.Label(label=tr('telegram_allowed_users'))
        allowed_users_label.set_xalign(0)
        allowed_users_label.set_width_chars(20)
        self.allowed_users_entry = Gtk.Entry()
        self.allowed_users_entry.set_placeholder_text("123456789, 987654321")
        self.allowed_users_entry.set_hexpand(True)
        allowed_users_hint = tr('telegram_allowed_users_hint')
        allowed_users_label.set_tooltip_text(allowed_users_hint)
        self.allowed_users_entry.set_tooltip_text(allowed_users_hint)
        allowed_users_box.pack_start(allowed_users_label, False, False, 0)
        allowed_users_box.pack_start(self.allowed_users_entry, True, True, 0)
        allowed_users_box.set_margin_top(6)

        self.allow_remote_power_check = Gtk.CheckButton(label=tr('telegram_allow_power'))
        self.allow_remote_screenshot_check = Gtk.CheckButton(label=tr('telegram_allow_screenshot'))
        telegram_content.add(self.allow_remote_power_check)
        telegram_content.add(self.allow_remote_screenshot_check)
        # Разрешённые ID нужны только в группах: в личном чате команды выполняет его владелец.
        self.groups_expander = Gtk.Expander(label=tr('telegram_groups_section'))
        self.groups_expander.add(allowed_users_box)
        self.groups_expander.set_margin_bottom(8)
        telegram_content.add(self.groups_expander)

        discord_card, discord_content = card("Discord")
        notification_content.add(discord_card)

        discord_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        discord_box.set_margin_bottom(2)
        self.discord_enable_check = Gtk.CheckButton(label=tr('discord_notification'))
        discord_box.pack_start(self.discord_enable_check, False, False, 0)
        self.discord_test_button = Gtk.Button(label=tr('check_discord'))
        self.discord_test_button.set_halign(Gtk.Align.END)
        self.discord_test_button.connect("clicked", self.test_discord)
        discord_box.pack_end(self.discord_test_button, False, False, 0)
        discord_content.add(discord_box)

        webhook_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        webhook_label = Gtk.Label(label=tr('webhook_url'))
        webhook_label.set_xalign(0)
        webhook_label.set_width_chars(20)
        self.webhook_entry = Gtk.Entry()
        self.webhook_entry.set_placeholder_text("https://discord.com/api/webhooks/...")
        self.webhook_entry.set_visibility(False)
        self.webhook_entry.set_hexpand(True)
        webhook_box.pack_start(webhook_label, False, False, 0)
        webhook_box.pack_start(self.webhook_entry, True, True, 0)
        webhook_toggle = Gtk.ToggleButton(label="👁")
        webhook_toggle.set_relief(Gtk.ReliefStyle.NONE)
        webhook_toggle.connect("toggled", lambda btn: self.webhook_entry.set_visibility(btn.get_active()))
        webhook_box.pack_end(webhook_toggle, False, False, 0)
        webhook_box.set_margin_bottom(2)
        discord_content.add(webhook_box)

        discord_interval_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.discord_send_status_check, self.discord_interval_spin = self._status_interval_row(discord_interval_box)
        discord_interval_box.set_margin_top(1)
        discord_interval_box.set_margin_bottom(8)
        discord_content.add(discord_interval_box)

        alerts_card, alerts_content = card(tr('alerts_section'))
        notification_content.add(alerts_card)
        self.alerts_enable_check = Gtk.CheckButton(label=tr('alerts_enable'))
        self.alerts_enable_check.set_active(bool(self.visibility_settings.get('alerts_enabled', True)))
        alerts_content.add(self.alerts_enable_check)
        alerts_info = Gtk.Label(label=tr('alerts_info'))
        alerts_info.set_xalign(0)
        alerts_info.set_line_wrap(True)
        alerts_content.add(alerts_info)
        self.alert_spins: Dict[str, Gtk.SpinButton] = {}
        for key, label_key, upper in (('alert_cpu_temp_c', 'alert_cpu_temp', 150),
                                      ('alert_ram_percent', 'alert_ram', 100),
                                      ('alert_disk_percent', 'alert_disk', 100)):
            spin = Gtk.SpinButton.new_with_range(0, upper, 1)
            spin.set_value(int(self.visibility_settings.get(key, ALERT_DEFAULTS[key])))
            spin.set_width_chars(8)
            self.alert_spins[key] = spin
            labeled_row(alerts_content, tr(label_key), spin)
            # Пороги при выключении сохраняются, но менять их незачем.
            self.alerts_enable_check.bind_property('active', spin, 'sensitive', GObject.BindingFlags.SYNC_CREATE)

        self._prefill_configs()
        self.show_all()

    def _apply_styles(self) -> None:
        # Провайдер ставится на весь экран, поэтому достаточно одного раза за процесс.
        if SettingsDialog._css_installed:
            return
        css = b"""
        .settings-card {
            border-radius: 10px;
            padding: 4px;
            background: alpha(@theme_bg_color, 0.35);
        }
        """
        provider = Gtk.CssProvider()
        provider.load_from_data(css)
        screen = self.get_screen()
        if screen is not None:
            Gtk.StyleContext.add_provider_for_screen(
                screen,
                provider,
                Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
            )
            SettingsDialog._css_installed = True

    def get_menu_order(self) -> list[str]:
        return normalize_menu_order(self.metrics_order.keys() + self.actions_order.keys())

    def get_graph_history_minutes(self) -> int:
        return int(self.graph_history_combo.get_active_id() or GRAPH_HISTORY_MINUTES_DEFAULT)

    def poll_interval_spins(self) -> Dict[str, Gtk.SpinButton]:
        return {
            'tray_cpu_interval_sec': self.tray_cpu_interval_spin,
            'tray_ram_interval_sec': self.tray_ram_interval_spin,
            'cpu_interval_sec': self.cpu_interval_spin,
            'ram_interval_sec': self.ram_interval_spin,
            'net_interval_sec': self.net_interval_spin,
            'disk_interval_sec': self.disk_interval_spin,
            'swap_interval_sec': self.swap_interval_spin,
        }

    def get_menu_visibility(self) -> Dict[str, bool]:
        return {**self.metrics_order.visibility(), **self.actions_order.visibility()}

    def _prefill_configs(self):
        telegram = TelegramNotifier(autoload=False)
        if read_json(TELEGRAM_CONFIG_FILE):
            telegram.load_config()
            self.token_entry.set_text(telegram.token or '')
            if telegram.token_unreadable:
                self.token_entry.set_placeholder_text(tr('secret_missing'))
            self.chat_id_entry.set_text(telegram.chat_id or '')
            self.telegram_enable_check.set_active(telegram.enabled)
            self.interval_spin.set_value(telegram.notification_interval)
            self.screenshot_quality_combo.set_active_id(telegram.screenshot_quality)
            self.allowed_users_entry.set_text(", ".join(str(user_id) for user_id in telegram.allowed_user_ids))
            self.groups_expander.set_expanded(bool(telegram.allowed_user_ids))
            self.allow_remote_power_check.set_active(telegram.allow_remote_power)
            self.allow_remote_screenshot_check.set_active(telegram.allow_remote_screenshot)
            self.telegram_send_status_check.set_active(telegram.send_status)

        discord = DiscordNotifier(autoload=False)
        if read_json(DISCORD_CONFIG_FILE):
            discord.load_config()
            self.webhook_entry.set_text(discord.webhook_url or '')
            if discord.webhook_unreadable:
                self.webhook_entry.set_placeholder_text(tr('secret_missing'))
            self.discord_enable_check.set_active(discord.enabled)
            self.discord_interval_spin.set_value(discord.notification_interval)
            self.discord_send_status_check.set_active(discord.send_status)

    def _on_destroy(self, *_args) -> None:
        self._destroyed = True
        if self._connect_stop is not None:
            self._connect_stop.set()

    def connect_telegram(self, button: Gtk.Button) -> None:
        """Найти ID чата без сторонних ботов: пользователь нажимает «Запустить» у своего бота,
        и SyMo берёт ID из этого сообщения."""
        token = self.token_entry.get_text().strip()
        if not token:
            self._message(tr('error'), tr('telegram_connect_token_required'))
            return
        button.set_sensitive(False)
        notifier = TelegramNotifier(autoload=False)
        notifier.configure(token, "", False, 3600)
        stop = threading.Event()
        self._connect_stop = stop

        def worker():
            name = notifier.fetch_bot_name()
            if name is None:
                GLib.idle_add(self._connect_finished, button, None, None, stop, notifier.last_error)
                return
            GLib.idle_add(self._show_connect_wait, name, stop)
            if self._pause_telegram_bot is not None:
                self._pause_telegram_bot()
            chat_id = notifier.wait_for_private_chat(stop)
            if chat_id is not None:
                notifier.chat_id = chat_id
                notifier.send_message(tr('telegram_connected_message'), force=True)
            GLib.idle_add(self._connect_finished, button, name, chat_id, stop, None)

        threading.Thread(target=worker, name="telegram-connect", daemon=True).start()

    def _show_connect_wait(self, name: str, stop: threading.Event) -> bool:
        if self._destroyed or stop.is_set():
            return False
        dialog = Gtk.MessageDialog(transient_for=self, flags=0, message_type=Gtk.MessageType.INFO,
                                   buttons=Gtk.ButtonsType.CANCEL, text=tr('telegram_connect_wait').format(name))
        dialog.set_modal(True)
        area = dialog.get_message_area()
        area.add(Gtk.LinkButton(uri=f"https://t.me/{name}", label=tr('telegram_connect_open').format(name)))
        spinner = Gtk.Spinner()
        spinner.start()
        area.add(spinner)

        def on_response(d, _response):
            stop.set()
            if self._connect_dialog is d:
                self._connect_dialog = None
            d.destroy()

        dialog.connect("response", on_response)
        self._connect_dialog = dialog
        dialog.show_all()
        return False

    def _connect_finished(self, button: Gtk.Button, name: Optional[str], chat_id: Optional[str],
                          stop: threading.Event, error: Optional[str]) -> bool:
        if self._destroyed:
            return False
        button.set_sensitive(True)
        dialog, self._connect_dialog = self._connect_dialog, None
        if dialog is not None:
            dialog.destroy()
        if name is None:
            self._message(tr('error'), tr('telegram_connect_failed').format(error or "?"))
        elif chat_id is not None:
            self.chat_id_entry.set_text(chat_id)
            self.telegram_enable_check.set_active(True)
            self._message(tr('ok'), tr('telegram_connect_done').format(name))
        elif not stop.is_set():
            self._message(tr('error'), tr('telegram_connect_timeout'))
        return False

    @staticmethod
    def _status_interval_row(box: Gtk.Box) -> tuple[Gtk.CheckButton, Gtk.SpinButton]:
        """«Присылать состояние каждые … сек»: без флажка по каналу идут только оповещения."""
        check = Gtk.CheckButton(label=tr('send_status_every'))
        check.set_active(True)
        spin = Gtk.SpinButton.new_with_range(10, 86400, 1)
        spin.set_value(3600)
        spin.set_width_chars(8)
        check.connect("toggled", lambda button: spin.set_sensitive(button.get_active()))
        box.pack_start(check, False, False, 0)
        box.pack_start(spin, False, False, 0)
        return check, spin

    # Служебное состояние (проверка обновлений) не переносится и не сбрасывается.
    _STATE_PREFIX = 'update_'

    def _keep_state(self, settings: Dict) -> Dict:
        for key, value in self.visibility_settings.items():
            if key.startswith(self._STATE_PREFIX):
                settings[key] = value
        return settings

    def _reset_settings(self, _button) -> None:
        confirm = Gtk.MessageDialog(transient_for=self, flags=0, message_type=Gtk.MessageType.QUESTION,
                                    buttons=Gtk.ButtonsType.OK_CANCEL, text=tr('settings_reset_confirm'))
        response = confirm.run()
        confirm.destroy()
        if response != Gtk.ResponseType.OK or self._on_replace_settings is None:
            return
        settings = default_settings()
        settings['language'] = self.visibility_settings.get('language')
        self._on_replace_settings(self._keep_state(settings), tr('settings_reset_done'))

    def _choose_file(self, action: Gtk.FileChooserAction, button_key: str) -> Optional[str]:
        chooser = Gtk.FileChooserDialog(title=tr('settings_manage_section'), parent=self, action=action)
        chooser.add_buttons(tr('cancel_label'), Gtk.ResponseType.CANCEL, tr(button_key), Gtk.ResponseType.OK)
        json_filter = Gtk.FileFilter()
        json_filter.set_name("JSON")
        json_filter.add_pattern("*.json")
        chooser.add_filter(json_filter)
        if action == Gtk.FileChooserAction.SAVE:
            chooser.set_current_name("symo-settings.json")
            chooser.set_do_overwrite_confirmation(True)
        response = chooser.run()
        filename = chooser.get_filename() if response == Gtk.ResponseType.OK else None
        chooser.destroy()
        return filename

    def _export_settings(self, _button) -> None:
        filename = self._choose_file(Gtk.FileChooserAction.SAVE, 'save_label')
        if not filename:
            return
        settings = {key: value for key, value in self.visibility_settings.items()
                    if not key.startswith(self._STATE_PREFIX)}
        try:
            # Токенов здесь нет: они хранятся отдельно (связка ключей или ~/.symo_telegram.json).
            atomic_write_json(filename, settings)
        except OSError as e:
            self._message(tr('error'), str(e))
            return
        self._message(tr('ok'), tr('settings_export_done').format(filename))

    def _import_settings(self, _button) -> None:
        filename = self._choose_file(Gtk.FileChooserAction.OPEN, 'settings_import')
        if not filename or self._on_replace_settings is None:
            return
        try:
            with open(filename, encoding="utf-8") as fh:
                data = json.load(fh)
            if not isinstance(data, dict):
                raise ValueError("JSON object expected")
        except (OSError, ValueError) as e:
            self._message(tr('error'), tr('settings_import_error').format(e))
            return
        data = {key: value for key, value in data.items() if not key.startswith(self._STATE_PREFIX)}
        self._on_replace_settings(self._keep_state(normalize_settings(data)), tr('settings_import_done'))

    def _message(self, title: str, message: str):
        show_message(title, message, self)

    def _run_connection_test(self, button: Gtk.Button, send: Callable[[], bool],
                             error: Callable[[], Optional[str]] = lambda: None) -> None:
        """Отправить тестовое сообщение в фоне: сеть не блокирует интерфейс."""
        button.set_sensitive(False)

        def worker():
            try:
                ok = bool(send())
            except Exception as e:
                logger.exception("Ошибка тестовой отправки: %s", e)
                ok = False

            def finish():
                button.set_sensitive(True)
                detail = None if ok else error()
                text = tr('test_message_ok') if ok else tr('test_message_error')
                self._message(tr('ok') if ok else tr('error'), f"{text}\n\n{detail}" if detail else text)
                return False

            GLib.idle_add(finish)

        threading.Thread(target=worker, name="settings-test-send", daemon=True).start()

    def test_telegram(self, button):
        token = self.token_entry.get_text().strip()
        chat_id = self.chat_id_entry.get_text().strip()
        if not token or not chat_id:
            self._message(tr('error'), tr('bot_message'))
            return
        if not is_valid_chat_id(chat_id):
            self._message(tr('error'), tr('telegram_chat_id_invalid'))
            return
        # Проверка не сохраняет конфиг: он пишется только по кнопке «Применить».
        notifier = TelegramNotifier(autoload=False)
        notifier.configure(token, chat_id, self.telegram_enable_check.get_active(),
                           int(self.interval_spin.get_value()),
                           self.screenshot_quality_combo.get_active_id() or "medium")
        self._run_connection_test(button, lambda: notifier.send_message(tr('test_message'), force=True),
                                  lambda: notifier.last_error)

    def test_discord(self, button):
        webhook_url = self.webhook_entry.get_text().strip()
        if not webhook_url:
            self._message(tr('error'), tr('webhook_required'))
            return
        notifier = DiscordNotifier(autoload=False)
        notifier.configure(webhook_url, self.discord_enable_check.get_active(),
                           int(self.discord_interval_spin.get_value()))
        self._run_connection_test(button, lambda: notifier.send_message(tr('test_message'), force=True),
                                  lambda: notifier.last_error)

    def download_log_file(self, _w):
        dialog = Gtk.FileChooserDialog(
            title=tr('download_log'),
            parent=self if (self.get_mapped()) else None,
            action=Gtk.FileChooserAction.SAVE
        )
        dialog.add_buttons(tr('cancel_label'), Gtk.ResponseType.CANCEL,
                           tr('save_label'), Gtk.ResponseType.OK)
        dialog.set_current_name("info_log.txt")
        dialog.set_do_overwrite_confirmation(True)

        def on_response(d, response):
            filename = d.get_filename() if response == Gtk.ResponseType.OK else None
            d.destroy()
            if not filename:
                return
            try:
                # В один файл: журнал приложения (ошибки, предупреждения) и лог метрик.
                with open(filename, "w", encoding="utf-8") as out:
                    for title, path in (("SyMo app log", APP_LOG_FILE), ("SyMo metrics log", LOG_FILE)):
                        out.write(f"===== {title}: {path} =====\n")
                        if path.exists():
                            out.write(path.read_text(encoding="utf-8", errors="replace"))
                        out.write("\n")
            except Exception as e:
                logger.error("Ошибка сохранения лога: %s", e)
                self._message(tr('error'), str(e))

        dialog.connect("response", on_response)
        dialog.show()

    @staticmethod
    def _hex_to_rgba(value: object) -> Gdk.RGBA:
        rgba = Gdk.RGBA()
        if not rgba.parse(str(value or GRAPH_LINE_COLOR_FALLBACK)):
            rgba.parse(GRAPH_LINE_COLOR_FALLBACK)
        rgba.alpha = 1.0
        return rgba

    def get_graph_line_colors(self) -> Dict[str, str]:
        result: Dict[str, str] = {}
        for color_key, color_button in self.graph_line_color_buttons.items():
            rgba = color_button.get_rgba()
            result[color_key] = "#{:02x}{:02x}{:02x}".format(
                int(max(0.0, min(1.0, rgba.red)) * 255),
                int(max(0.0, min(1.0, rgba.green)) * 255),
                int(max(0.0, min(1.0, rgba.blue)) * 255),
            )
        return result
