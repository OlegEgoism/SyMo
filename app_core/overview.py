"""Окно «Обзор»: все графики сразу за выбранный промежуток. Нажатие на график открывает
его отдельное окно с зумом и подсказкой под курсором."""
from __future__ import annotations

import bisect
from typing import Callable, Dict, Optional, Sequence

from gi.repository import Gdk, Gtk

from .constants import APP_NAME
from .graph_math import decimate_samples
from .graph_render import RGB, GraphSpec, Sample, render_graph
from .localization import format_duration, tr

# Основные показатели видны всегда, остальные — когда у них есть данные: батарея,
# GPU, счётчики клавиш и кликов (на Wayland и при выключенном счётчике их нет).
ALWAYS_SHOWN = ('cpu', 'ram', 'net', 'disk', 'swap')
OPTIONAL = ('gpu', 'battery', 'keyboard', 'mouse')
RANGE_PRESETS_MIN = (5, 60, 480)
COLUMNS = 2
CELL_WIDTH, CELL_HEIGHT = 460, 220


def samples_since(samples: Sequence[Sample], seconds: Optional[float]) -> list[Sample]:
    """Точки за последние ``seconds`` секунд от последней; None — все."""
    if seconds is None or not samples:
        return list(samples)
    start = bisect.bisect_left(samples, samples[-1][0] - seconds, key=lambda sample: sample[0])
    return list(samples[start:])


def range_choices(history_minutes: int) -> list[int]:
    """Промежутки переключателя: готовые, что короче истории, и вся история."""
    return [minutes for minutes in RANGE_PRESETS_MIN if minutes < history_minutes] + [history_minutes]


class OverviewWindow:
    def __init__(
            self,
            specs: Dict[str, GraphSpec],
            get_samples: Callable[[str], list[Sample]],
            get_color: Callable[[str], RGB],
            history_minutes: Callable[[], int],
            open_graph: Callable[[str], None],
            on_destroy: Callable[["OverviewWindow"], None],
    ) -> None:
        self._specs = specs
        self._get_samples = get_samples
        self._get_color = get_color
        self._history_minutes = history_minutes
        self._open_graph = open_graph
        self.range_minutes = history_minutes()
        self._shown_keys: tuple[str, ...] = ()
        self.areas: Dict[str, Gtk.DrawingArea] = {}

        self.window = Gtk.Window()
        self.window.set_default_size(COLUMNS * CELL_WIDTH + 40, 3 * CELL_HEIGHT + 90)
        self.window.set_border_width(10)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self._range_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        self._range_box.get_style_context().add_class("linked")
        self._range_box.set_halign(Gtk.Align.END)
        box.pack_start(self._range_box, False, False, 0)
        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self._grid = Gtk.Grid(column_spacing=8, row_spacing=8, column_homogeneous=True)
        scroller.add(self._grid)
        box.pack_start(scroller, True, True, 0)
        self.window.add(box)
        self.window.connect("destroy", lambda *_: on_destroy(self))
        self.window.show_all()
        self.refresh_texts()

    def present(self) -> None:
        self.window.present()

    def is_visible(self) -> bool:
        return self.window.get_visible()

    def destroy(self) -> None:
        self.window.destroy()

    def refresh_texts(self) -> None:
        """Заголовок, подписи и переключатель: язык или длина истории могли смениться."""
        self.window.set_title(f"{tr('overview')} — {APP_NAME}")
        for child in self._range_box.get_children():
            child.destroy()
        choices = range_choices(self._history_minutes())
        if self.range_minutes not in choices:
            self.range_minutes = choices[-1]
        group = None
        for minutes in choices:
            button = Gtk.RadioButton.new_with_label_from_widget(group, format_duration(minutes))
            button.set_mode(False)  # вид обычной кнопки, а не кружка
            group = group or button
            button.set_active(minutes == self.range_minutes)
            button.connect("toggled", self._on_range_toggled, minutes)
            self._range_box.pack_start(button, False, False, 0)
        self._range_box.show_all()
        # Одна кнопка (история короче 5 минут) ничего не переключает.
        self._range_box.set_visible(len(choices) > 1)
        self._rebuild_grid(force=True)

    def queue_draw(self) -> None:
        self._rebuild_grid()
        for area in self.areas.values():
            area.queue_draw()

    def _on_range_toggled(self, button: Gtk.RadioButton, minutes: int) -> None:
        if button.get_active():
            self.range_minutes = minutes
            self.queue_draw()

    def _keys_with_data(self) -> tuple[str, ...]:
        return ALWAYS_SHOWN + tuple(key for key in OPTIONAL if self._get_samples(key))

    def _rebuild_grid(self, force: bool = False) -> None:
        keys = self._keys_with_data()
        if keys == self._shown_keys and not force:
            return
        self._shown_keys = keys
        for child in self._grid.get_children():
            child.destroy()
        self.areas = {}
        for index, key in enumerate(keys):
            area = Gtk.DrawingArea()
            area.set_size_request(CELL_WIDTH, CELL_HEIGHT)
            area.set_hexpand(True)
            area.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
            area.set_tooltip_text(tr('overview_open_hint'))
            area.connect("draw", self._on_draw, key)
            area.connect("button-press-event", self._on_click, key)
            self._grid.attach(area, index % COLUMNS, index // COLUMNS, 1, 1)
            self.areas[key] = area
        self._grid.show_all()

    def _on_click(self, _widget, event, key: str) -> bool:
        if event.button != Gdk.BUTTON_PRIMARY:
            return False
        self._open_graph(key)
        return True

    def _on_draw(self, widget: Gtk.DrawingArea, cr, key: str) -> None:
        width, height = widget.get_allocated_width(), widget.get_allocated_height()
        spec = self._specs[key]
        samples = samples_since(self._get_samples(key), self.range_minutes * 60)
        render_graph(cr, spec, decimate_samples(samples, max(100, width * 2)), width, height, self._get_color,
                     title=spec.title().strip())
