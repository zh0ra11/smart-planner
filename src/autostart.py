"""
autostart.py — автозагрузка через Планировщик заданий Windows.

Задача создаётся из XML-описания: триггер «при входе пользователя»,
интерактивный токен без прав администратора. При каждом включении путь к
текущему .exe (или pythonw + main.py в исходниках) подставляется заново.
Выключение удаляет задачу. Ни реестр, ни папка «Автозагрузка» не используются.

Почему XML, а не `schtasks /Create /SC ONLOGON`: на этой машине последний
возвращает «Отказано в доступе» даже для текущего пользователя, а XML с
LogonTrigger + InteractiveToken регистрируется без elevation.
"""

from __future__ import annotations

import getpass
import os
import subprocess
import sys
import tempfile
from typing import List, Tuple
from xml.sax.saxutils import escape

TASK_NAME = "SmartPlanner"
LEGACY_TASK_NAME = "SmartCalendar"
_DELAY = "PT10S"  # 10 секунд после входа в систему

from .i18n import tr



def launch_parts() -> Tuple[str, str]:
    """Команда и аргументы запуска текущего экземпляра приложения."""
    if getattr(sys, "frozen", False):
        return sys.executable, ""
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    main_py = os.path.join(root, "main.py")
    python = sys.executable
    pythonw = os.path.join(os.path.dirname(python), "pythonw.exe")
    if os.path.exists(pythonw):
        python = pythonw
    return python, f'"{main_py}"'


def launch_command() -> str:
    command, arguments = launch_parts()
    return f'"{command}" {arguments}'.strip()


def _user_id() -> str:
    return os.environ.get("USERNAME") or getpass.getuser()


def task_xml(command: str | None = None, arguments: str | None = None) -> str:
    """XML задачи Планировщика для текущего пользователя."""
    if command is None:
        command, arguments = launch_parts()
    arguments = arguments or ""
    user = escape(_user_id())
    return f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo>
    <Description>SmartPlanner: запуск при входе в систему</Description>
  </RegistrationInfo>
  <Triggers>
    <LogonTrigger>
      <Enabled>true</Enabled>
      <UserId>{user}</UserId>
      <Delay>{_DELAY}</Delay>
    </LogonTrigger>
  </Triggers>
  <Principals>
    <Principal id="Author">
      <UserId>{user}</UserId>
      <LogonType>InteractiveToken</LogonType>
      <RunLevel>LeastPrivilege</RunLevel>
    </Principal>
  </Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <AllowHardTerminate>true</AllowHardTerminate>
    <StartWhenAvailable>false</StartWhenAvailable>
    <RunOnlyIfNetworkAvailable>false</RunOnlyIfNetworkAvailable>
    <IdleSettings>
      <StopOnIdleEnd>false</StopOnIdleEnd>
      <RestartOnIdle>false</RestartOnIdle>
    </IdleSettings>
    <AllowStartOnDemand>true</AllowStartOnDemand>
    <Enabled>true</Enabled>
    <Hidden>false</Hidden>
    <RunOnlyIfIdle>false</RunOnlyIfIdle>
    <WakeToRun>false</WakeToRun>
    <ExecutionTimeLimit>PT0S</ExecutionTimeLimit>
    <Priority>7</Priority>
  </Settings>
  <Actions Context="Author">
    <Exec>
      <Command>{escape(command)}</Command>
      <Arguments>{escape(arguments)}</Arguments>
    </Exec>
  </Actions>
</Task>
"""


def create_args(xml_path: str) -> List[str]:
    """Аргументы schtasks для создания/перезаписи задачи из XML."""
    return ["/Create", "/TN", TASK_NAME, "/XML", xml_path, "/F"]


def _run(args: List[str]) -> subprocess.CompletedProcess:
    kwargs = {}
    if os.name == "nt":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return subprocess.run(
        ["schtasks.exe", *args],
        capture_output=True,
        text=True,
        errors="replace",
        timeout=20,
        **kwargs,
    )


def is_supported() -> bool:
    return os.name == "nt"


def is_enabled() -> bool:
    if not is_supported():
        return False
    try:
        result = _run(["/Query", "/TN", TASK_NAME])
    except (OSError, subprocess.SubprocessError):
        return False
    return result.returncode == 0


def enable() -> tuple[bool, str]:
    """Создаёт задачу заново с актуальным путём. Возвращает (успех, текст)."""
    if not is_supported():
        return False, tr("Автозагрузка через Планировщик доступна только в Windows")

    command, arguments = launch_parts()
    if not os.path.isfile(command):
        return False, tr("Не найден исполняемый файл: {command}").format(command=command)
    if arguments:
        main_py = arguments.strip('"')
        if not os.path.isfile(main_py):
            return False, tr("Не найден main.py: {main_py}").format(main_py=main_py)

    path = ""
    try:
        with tempfile.NamedTemporaryFile(
            "w", suffix=".xml", prefix="smartplanner-task-",
            delete=False, encoding="utf-16",
        ) as fh:
            path = fh.name
            fh.write(task_xml(command, arguments))
        result = _run(create_args(path))
    except (OSError, subprocess.SubprocessError) as exc:
        return False, tr("Не удалось создать задачу: {error}").format(error=exc)
    finally:
        if path:
            try:
                os.unlink(path)
            except OSError:
                pass

    if result.returncode == 0:
        # Старая задача Smart Calendar больше не нужна.
        try:
            _run(["/Delete", "/TN", LEGACY_TASK_NAME, "/F"])
        except (OSError, subprocess.SubprocessError):
            pass
        return True, tr("Автозагрузка включена")
    detail = (result.stderr or result.stdout or "").strip()
    return False, detail or tr("schtasks вернул код {code}").format(code=result.returncode)


def disable() -> tuple[bool, str]:
    if not is_supported():
        return False, tr("Автозагрузка через Планировщик доступна только в Windows")
    try:
        result = _run(["/Delete", "/TN", TASK_NAME, "/F"])
    except (OSError, subprocess.SubprocessError) as exc:
        return False, tr("Не удалось удалить задачу: {error}").format(error=exc)
    if result.returncode == 0:
        return True, tr("Автозагрузка выключена")
    detail = (result.stderr or result.stdout or "").strip()
    return False, detail or tr("schtasks вернул код {code}").format(code=result.returncode)
