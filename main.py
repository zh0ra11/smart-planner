#!/usr/bin/env python3
"""
main.py — Точка входа Smart Planner 1.0
by z.h.0.r.a

Запуск:
    python main.py
    python main.py --theme dark     # совместимость; тема выбирается в меню
    python main.py --country RU
    python main.py --smoke-test   # автозапуск + выход через ~1.5 с (код 0)
"""

import sys
import os
import argparse


def _run_cli(args) -> int:
    """Небольшой CLI для скриптов: add / today / search, без Qt."""
    import json
    from datetime import date

    from src.data_lock import DataLockError
    from src.i18n import tr
    from src.models import Event
    from src.parser import format_duration, parse_input
    from src.storage import EventStorage

    try:
        storage = EventStorage(lock=bool(args.add), lock_timeout=0.0)
    except DataLockError:
        print(tr("Smart Planner уже запущен. Закройте его и повторите."))
        return 2
    if storage.load_error:
        print(
            tr("Не удалось прочитать данные: {error}").format(
                error=storage.load_error
            )
        )
        return 1

    if args.add:
        text = args.add.strip()
        parsed = parse_input(text)
        event = Event(
            title=parsed.title or text,
            date=parsed.date,
            time=parsed.time,
            recurrence=parsed.recurrence,
            duration_minutes=parsed.duration_minutes or 0,
            location=parsed.location or "",
            tags=list(parsed.tags),
        )
        if not event.title:
            print(tr("Не удалось разобрать название"))
            return 2
        storage.add(event)
        if args.as_json:
            print(json.dumps(event.to_dict(), ensure_ascii=False, indent=2))
        else:
            details = [event.title]
            if event.date:
                details.append(event.date)
            if event.time_span:
                details.append(event.time_span)
            elif event.duration_minutes:
                details.append(format_duration(event.duration_minutes))
            if event.tags:
                details.append(" ".join(f"#{tag}" for tag in event.tags))
            print(tr("Добавлено: ") + " · ".join(details))
        return 0

    if args.today:
        events = storage.for_date(date.today().isoformat())
        if args.as_json:
            print(json.dumps(
                [event.to_dict() for event in events],
                ensure_ascii=False, indent=2,
            ))
        else:
            if not events:
                print(tr("На сегодня событий нет"))
            for event in events:
                prefix = event.time_span or "—"
                print(f"{prefix:>11}  {event.title}")
        return 0

    if args.search:
        results = storage.search(args.search)
        if args.as_json:
            print(json.dumps(
                [
                    {"date": display, "event": event.to_dict()}
                    for display, event in results
                ],
                ensure_ascii=False, indent=2,
            ))
        else:
            if not results:
                print(tr("Ничего не найдено"))
            for display, event in results:
                prefix = display or tr("без даты")
                print(f"{prefix:>12}  {event.time or '—':>5}  {event.title}")
        return 0

    return 0


def main():
    from src.i18n import resolve_language, set_language, tr
    from src.win_exit import hard_exit, suppress_windows_error_dialogs

    # Диалог «Ошибка приложения» при выгрузке Qt DLL не должен появляться.
    suppress_windows_error_dialogs()

    # ── Парсинг аргументов ────────────────────────────────────────────────
    parser = argparse.ArgumentParser(
        description="Smart Planner 1.0 by z.h.0.r.a"
    )
    parser.add_argument(
        "--theme", choices=["dark", "light"], default=None,
        help="Совместимость: оттенок выбирается в меню «Оттенки и точки…»"
    )
    parser.add_argument(
        "--country", choices=["BY", "RU"], default=None,
        help="Страна для праздников (BY/RU)"
    )
    parser.add_argument(
        "--language", choices=["en", "ru", "system"], default=None,
        help="UI language: en, ru or system (saved to settings)"
    )
    parser.add_argument(
        "--smoke-test", action="store_true", dest="smoke_test",
        help=tr("Запустить, обработать события ~1.5 с, выйти с кодом 0 (для CI)")
    )
    parser.add_argument(
        "--add", metavar="TEXT",
        help=tr("Добавить событие без запуска окна: --add \"встреча завтра в 14:00\"")
    )
    parser.add_argument(
        "--today", action="store_true",
        help=tr("Показать события на сегодня без запуска окна")
    )
    parser.add_argument(
        "--search", metavar="QUERY",
        help=tr("Найти события без запуска окна")
    )
    parser.add_argument(
        "--json", action="store_true", dest="as_json",
        help=tr("Вывод CLI в JSON")
    )
    args, _ = parser.parse_known_args()

    if args.add or args.today or args.search:
        from src.storage import Settings as _CliSettings

        cli_settings = _CliSettings()
        cli_choice = (
            args.language
            or os.environ.get("SMARTPLANNER_LANGUAGE")
            or cli_settings.get("language", "en")
        )
        set_language(resolve_language(cli_choice))
        sys.exit(_run_cli(args))

    # ── Настройки и масштаб до создания QApplication ──────────────────────
    from src.storage import EventStorage, Settings
    from src.scaling import apply_ui_scale

    # Smoke-test не должен трогать живые data/: окно закрывается и сохраняет
    # геометрию, вкладку и другие настройки.
    if args.smoke_test and not os.environ.get("SMARTPLANNER_DATA_DIR"):
        import tempfile

        os.environ["SMARTPLANNER_DATA_DIR"] = tempfile.mkdtemp(
            prefix="smartplanner-smoke-"
        )

    settings = Settings()
    apply_ui_scale(settings)

    language_setting = (
        args.language
        or os.environ.get("SMARTPLANNER_LANGUAGE")
        or settings.get("language", "en")
    )
    active_language = set_language(resolve_language(language_setting))
    if args.language and not getattr(settings, "load_error", None):
        settings.set("language", args.language)

    # ── PySide6 ───────────────────────────────────────────────────────────
    from src.config import APP_NAME, APP_VERSION, get_icon_path
    from PySide6.QtWidgets import QApplication, QMessageBox
    from PySide6.QtCore import QLocale, Qt, QTimer
    from PySide6.QtGui import QIcon

    # Locale for calendar widgets, dates and standard Qt dialogs.
    if active_language == "ru":
        QLocale.setDefault(QLocale(QLocale.Language.Russian, QLocale.Country.Russia))
    else:
        QLocale.setDefault(QLocale(QLocale.Language.English, QLocale.Country.UnitedStates))

    # Для корректного отображения на HiDPI экранах
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )

    # В smoke-test режиме отключаем аппаратное ускорение для headless/CI
    if args.smoke_test:
        os.environ.setdefault("QT_OPENGL", "software")
        os.environ.setdefault("LIBGL_ALWAYS_SOFTWARE", "1")

    # В собранном .exe Qt-плагины лежат внутри _MEIPASS/PySide6/plugins.
    if getattr(sys, "frozen", False):
        _meipass = getattr(sys, "_MEIPASS", "")
        _qt_plugins = os.path.join(_meipass, "PySide6", "plugins")
        if os.path.isdir(_qt_plugins):
            os.environ.setdefault("QT_PLUGIN_PATH", _qt_plugins)
            os.environ.setdefault(
                "QT_QPA_PLATFORM_PLUGIN_PATH",
                os.path.join(_qt_plugins, "platforms"),
            )

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_NAME)
    app.setOrganizationName("zhora")
    app.setApplicationVersion(APP_VERSION)

    _icon = get_icon_path("app_icon.png")
    if os.path.exists(_icon):
        app.setWindowIcon(QIcon(_icon))

    # ── Загрузка данных ───────────────────────────────────────────────────
    from src.data_lock import DataLockError

    if getattr(settings, "load_error", None):
        QMessageBox.critical(
            None,
            APP_NAME,
            tr(
                "Не удалось прочитать настройки Smart Planner:\n{error}\n\n"
                "Файл не изменён. Проверьте доступ к папке data/ и повторите."
            ).format(error=settings.load_error),
        )
        return
    try:
        storage = EventStorage(lock=True, lock_timeout=3.0)
    except DataLockError:
        QMessageBox.information(
            None,
            APP_NAME,
            tr("Smart Planner уже запущен. Закройте другое окно приложения."),
        )
        return
    if storage.load_error:
        QMessageBox.critical(
            None,
            APP_NAME,
            tr(
                "Не удалось прочитать данные Smart Planner:\n{error}\n\n"
                "Файл не изменён. Проверьте доступ к папке data/ и повторите."
            ).format(error=storage.load_error),
        )
        storage.close()
        return

    # Восход/закат теперь вычисляются, а не хранятся событиями. Один раз
    # убираем старые служебные записи; рядом остаётся резервная копия.
    purged_solar = 0
    if not args.smoke_test:
        purged_solar = storage.purge_solar_events()

    # Применить аргументы командной строки
    # Тема всегда тёмная; --theme light принимается для совместимости, но игнорируется
    if args.theme:
        settings.set("theme", "dark")  # always dark
    if args.country:
        settings.set("country", args.country)

    # ── Применение темы ───────────────────────────────────────────────────
    # Оттенок, акцент и точки берутся из настроек; --theme оставлен для
    # совместимости со старыми скриптами.
    from src.theme import apply_theme, configure_theme
    settings.set("theme", "dark")
    configure_theme(
        preset=str(settings.get("theme_preset", "graphite") or "graphite"),
        accent=str(settings.get("accent_color", "") or ""),
        dot_color=str(settings.get("event_dot_color", "") or ""),
        dots=bool(settings.get("event_dots", True)),
    )
    apply_theme(app, "dark")

    # ── Главное окно ──────────────────────────────────────────────────────
    from src.main_window import MainWindow
    window = MainWindow(storage=storage, settings=settings,
                        smoke_test=args.smoke_test)
    window.show()

    if purged_solar and not args.smoke_test:
        QTimer.singleShot(
            500,
            lambda: window._toast(
                tr("Солнце теперь вычисляется: убрано {count} старых событий").format(
                    count=purged_solar
                )
            ),
        )

    # ── Smoke-test: выйти после ~1500 мс ──────────────────────────────────
    if args.smoke_test:
        def _smoke_exit():
            # Принудительно обрабатываем все отложенные события перед выходом
            app.processEvents()
            # В windowed-сборке PyInstaller (console=False) sys.stdout может быть None
            out = getattr(sys, "stdout", None)
            if out is not None:
                out.write("smoke-test: OK\n")
                out.flush()
            app.exit(0)

        QTimer.singleShot(1500, _smoke_exit)

    hard_exit(app.exec())


if __name__ == "__main__":
    main()
