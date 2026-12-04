import logging
import os
import stat

from app_core.logging_utils import MetricsLogWriter, _PrivateRotatingFileHandler


def mode(path):
    return stat.S_IMODE(os.stat(path).st_mode)


def test_metrics_log_is_private_and_tightens_old_files(tmp_path):
    path = tmp_path / "metrics.txt"
    backup = tmp_path / "metrics.txt.1"
    # Файлы прежних версий создавались с правами по umask.
    path.write_text("old\n")
    backup.write_text("older\n")
    os.chmod(path, 0o664)
    os.chmod(backup, 0o664)
    writer = MetricsLogWriter(path)
    # Даже если запись метрик выключена и файл не открывается.
    assert mode(path) == 0o600 and mode(backup) == 0o600
    os.chmod(backup, 0o664)
    writer.write("line\n", max_bytes=1_000_000)
    assert mode(path) == 0o600 and mode(backup) == 0o600
    assert path.read_text() == "old\nline\n"
    writer.rotate()
    writer.write("new\n", max_bytes=1_000_000)
    writer.close()
    assert mode(path) == 0o600 and mode(backup) == 0o600


def test_metrics_log_created_private(tmp_path):
    writer = MetricsLogWriter(tmp_path / "m.txt")
    writer.ensure_exists()
    assert mode(tmp_path / "m.txt") == 0o600


def test_app_log_is_private_across_rollover(tmp_path):
    path = tmp_path / "app.log"
    handler = _PrivateRotatingFileHandler(path, maxBytes=50, backupCount=1, encoding="utf-8")
    try:
        for i in range(5):
            handler.emit(logging.LogRecord("t", logging.INFO, __file__, 1, "message %s", (i,), None))
    finally:
        handler.close()
    assert mode(path) == 0o600 and mode(f"{path}.1") == 0o600
