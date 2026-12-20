"""
plugins.py — локальные плагины-источники и небольшие расширения меню.

Плагин — обычный .py-файл в ``data/plugins`` с функцией ``register(ctx)``.
Он может добавить пункт меню и читать события/настройки. Загрузка выключена
по умолчанию: это исполняемый код, пользователь включает её сам.
"""

from __future__ import annotations

import importlib.util
import os
import sys
from dataclasses import dataclass, field
from typing import Callable, List

from PySide6.QtCore import QObject

from .config import get_data_dir

from .i18n import tr



@dataclass
class PluginAction:
    label: str
    callback: Callable
    plugin: str = ""


@dataclass
class PluginContext:
    """То, что видит плагин: данные, настройки и добавление пунктов меню."""

    storage: object
    settings: object
    window: object = None
    actions: List[PluginAction] = field(default_factory=list)

    def add_action(self, label: str, callback: Callable) -> None:
        if not label or not callable(callback):
            return
        self.actions.append(PluginAction(label=str(label), callback=callback))


class PluginManager(QObject):
    """Загружает плагины и отдаёт главному окну готовые действия."""

    def __init__(self, storage, settings, window=None, parent=None):
        super().__init__(parent)
        self.storage = storage
        self.settings = settings
        self.window = window
        self.actions: List[PluginAction] = []
        self.errors: List[str] = []
        self.loaded: List[str] = []

    @property
    def directory(self) -> str:
        path = os.path.join(get_data_dir(), "plugins")
        try:
            os.makedirs(path, exist_ok=True)
        except OSError:
            pass
        return path

    @property
    def enabled(self) -> bool:
        return bool(self.settings.get("plugins_enabled", False))

    def load(self) -> List[PluginAction]:
        self.actions = []
        self.errors = []
        self.loaded = []
        if not self.enabled:
            return []
        directory = self.directory
        try:
            names = sorted(os.listdir(directory))
        except OSError as error:
            self.errors.append(str(error))
            return []

        for name in names:
            if not name.endswith(".py") or name.startswith("_"):
                continue
            path = os.path.join(directory, name)
            module_name = f"smartplanner_plugin_{name[:-3]}"
            try:
                spec = importlib.util.spec_from_file_location(module_name, path)
                if spec is None or spec.loader is None:
                    continue
                module = importlib.util.module_from_spec(spec)
                sys.modules[module_name] = module
                spec.loader.exec_module(module)
                register = getattr(module, "register", None)
                if not callable(register):
                    self.errors.append(tr("{name}: нет функции register(ctx)").format(name=name))
                    continue
                context = PluginContext(
                    storage=self.storage,
                    settings=self.settings,
                    window=self.window,
                )
                result = register(context)
                if isinstance(result, list):
                    for item in result:
                        if (
                            isinstance(item, (tuple, list))
                            and len(item) == 2
                            and callable(item[1])
                        ):
                            context.add_action(str(item[0]), item[1])
                for action in context.actions:
                    action.plugin = name
                self.actions.extend(context.actions)
                self.loaded.append(name)
            except Exception as error:  # noqa: BLE001 — плагин не должен ронять app
                self.errors.append(f"{name}: {error}")

        return self.actions
