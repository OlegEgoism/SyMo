import cairo

from app_core.graph_render import build_graph_specs
from app_core.overview import OverviewWindow, range_choices, samples_since


def test_samples_since_and_range_choices():
    samples = [(1000.0 + i, 1.0, None) for i in range(600)]
    assert len(samples_since(samples, 60)) == 61 and samples_since(samples, None) == samples
    assert samples_since([], 60) == []
    assert range_choices(480) == [5, 60, 480] and range_choices(120) == [5, 60, 120] and range_choices(5) == [5]


def test_overview_window_shows_graphs_and_opens_them():
    history = {key: [] for key in ('cpu', 'ram', 'net', 'disk', 'swap', 'gpu', 'battery', 'keyboard', 'mouse')}
    history['cpu'] = [(1000.0 + i, 10.0, 50.0) for i in range(120)]
    opened = []
    window = OverviewWindow(build_graph_specs(), lambda key: history[key], lambda _key: (1.0, 0.0, 0.0),
                            history_minutes=lambda: 60, open_graph=opened.append, on_destroy=lambda _w: None)
    try:
        # Без данных батареи, GPU и счётчиков их графиков нет; появились данные — появился график.
        assert list(window.areas) == ['cpu', 'ram', 'net', 'disk', 'swap']
        history['gpu'] = [(1000.0, 30.0), (1001.0, 35.0)]
        window.queue_draw()
        assert 'gpu' in window.areas
        surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, 460, 220)
        window.range_minutes = 5
        window._on_draw(window.areas['cpu'], cairo.Context(surface), 'cpu')
        window._on_click(None, type("Event", (), {"button": 1})(), 'cpu')
        assert opened == ['cpu']
        assert [b.get_label() for b in window._range_box.get_children()] == ["5 min", "1 h"]
    finally:
        window.destroy()
