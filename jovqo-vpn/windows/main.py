"""JOVQO VPN v4.0 客户端入口（作者：JOVQO）。

安全与退出保障：
- 主密码解锁流程（当本地节点配置启用 AES-256-GCM 主密码加密时）
- Windows 单实例命名互斥锁 + `--minimized` 静默入托盘
- 五重退出/崩溃钩子确保退出必关 Windows 系统代理、必解除 Kill Switch 防火墙规则、必终止核心与 TUN 子进程
"""

from __future__ import annotations
import pathlib

import argparse
import atexit
import ctypes
from pathlib import Path
import signal
import sys
import traceback
from typing import Callable

from core.backup import BackupManager
from core.crypto_store import CryptoStorageError
from core.kill_switch import KillSwitchManager
from core.log_store import LogStore
from core.models import APP_AUTHOR, APP_NAME, APP_VERSION
from core.paths import resolve_app_paths
from core.storage import LocalConfigStore
from core.system_proxy import SystemProxyManager


ERROR_ALREADY_EXISTS = 183


def _acquire_single_instance_mutex() -> tuple[bool, int | None]:
    if sys.platform != "win32":
        return True, None
    try:
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.CreateMutexW(None, False, "Local\\JOVQO_VPN_SingleInstance_Mutex_v4")
        if not handle:
            return True, None
        if kernel32.GetLastError() == ERROR_ALREADY_EXISTS:
            kernel32.CloseHandle(handle)
            return False, None
        return True, int(handle)
    except Exception:
        return True, None


def _release_mutex(handle: int | None) -> None:
    if handle is None or sys.platform != "win32":
        return
    try:
        ctypes.windll.kernel32.CloseHandle(handle)
    except Exception:
        pass


def _install_windows_console_handler(cleanup_fn: Callable[[], None]) -> object | None:
    if sys.platform != "win32":
        return None
    try:
        handler_type = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_uint)

        @handler_type
        def _handler(_ctrl_type: int) -> bool:
            cleanup_fn()
            return False

        ctypes.windll.kernel32.SetConsoleCtrlHandler(_handler, True)
        return _handler
    except Exception:
        return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog=APP_NAME, add_help=False)
    parser.add_argument("--minimized", action="store_true", help="启动时静默最小化到系统托盘")
    args, _unknown = parser.parse_known_args(argv)

    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtGui import QFont, QGuiApplication
    from PySide6.QtWidgets import QApplication, QInputDialog, QLineEdit, QMessageBox

    from ui.main_window import MainWindow

    # 高 DPI 精确缩放（Qt6 默认启用高 DPI；PassThrough 使 125%/150% 不取整发虚）+ 全局清晰字体
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    _font = QFont()
    _font.setFamilies(["Segoe UI", "Microsoft YaHei UI", "PingFang SC"])
    _font.setPixelSize(15)
    _font.setWeight(QFont.Weight.DemiBold)
    _font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
    _font.setHintingPreference(QFont.HintingPreference.PreferFullHinting)
    app.setFont(_font)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName(f"{APP_NAME}-{APP_AUTHOR}")

    acquired, mutex_handle = _acquire_single_instance_mutex()
    if not acquired:
        QMessageBox.information(None, f"{APP_NAME} 已在运行", f"{APP_NAME} v{APP_VERSION} 已在后台运行，请查看系统托盘。")
        return 0

    paths = resolve_app_paths(Path(__file__))
    store = LocalConfigStore(paths.config_dir)
    settings = store.load_settings()

    # 若本地节点配置采用主密码 AES-256-GCM 加密，启动时安全解锁
    if store.has_encrypted_nodes_file():
        if settings.encrypt_mode == "password":
            for _attempt in range(3):
                pwd, ok = QInputDialog.getText(
                    None,
                    f"{APP_NAME} 配置解锁",
                    "本地节点与订阅已使用 AES-256-GCM 加密，请输入主密码解锁：",
                    QLineEdit.EchoMode.Password,
                )
                if not ok:
                    _release_mutex(mutex_handle)
                    return 0
                store.configure_encryption(enabled=True, mode="password", master_password=pwd)
                try:
                    store.load_nodes()
                    break
                except CryptoStorageError as exc:
                    QMessageBox.warning(None, "解锁失败", str(exc))
            else:
                _release_mutex(mutex_handle)
                return 1
        else:
            store.configure_encryption(enabled=True, mode=settings.encrypt_mode)

    proxy_manager = SystemProxyManager(state_file=paths.config_dir / ".proxy_state.json")
    kill_switch = KillSwitchManager(state_file=paths.config_dir / ".killswitch_state.json")
    backup_manager = BackupManager(config_dir=paths.config_dir, max_backups=settings.max_backups)
    log_store = LogStore(max_entries=2000)

    window = MainWindow(
        paths=paths,
        store=store,
        proxy_manager=proxy_manager,
        kill_switch=kill_switch,
        backup_manager=backup_manager,
        log_store=log_store,
    )

    def emergency_cleanup() -> None:
        try:
            window.shutdown()
        except Exception:
            for fn in (kill_switch.disarm, proxy_manager.disable):
                try:
                    fn()
                except Exception:
                    pass
        _release_mutex(mutex_handle)

    app.aboutToQuit.connect(emergency_cleanup)
    atexit.register(emergency_cleanup)
    _win_handler_ref = _install_windows_console_handler(emergency_cleanup)  # noqa: F841

    def _signal_handler(_signum: int, _frame: object) -> None:
        emergency_cleanup()
        app.quit()

    for sig_name in ("SIGINT", "SIGTERM", "SIGBREAK"):
        sig = getattr(signal, sig_name, None)
        if sig is not None:
            try:
                signal.signal(sig, _signal_handler)
            except (ValueError, OSError):
                pass

    prev_excepthook = sys.excepthook

    def _safe_excepthook(exc_type, exc_value, exc_tb) -> None:
        try:
            import datetime
            crash_path = pathlib.Path.home() / 'Desktop' / 'jovqo_crash.log'
            with crash_path.open('a', encoding='utf-8') as f:
                f.write(f"\n=== {datetime.datetime.now().isoformat()} ===\n")
                traceback.print_exception(exc_type, exc_value, exc_tb, file=f)
        except Exception:
            pass
        emergency_cleanup()
        traceback.print_exception(exc_type, exc_value, exc_tb)
        prev_excepthook(exc_type, exc_value, exc_tb)

    sys.excepthook = _safe_excepthook

    sig_timer = QTimer()
    sig_timer.start(300)
    sig_timer.timeout.connect(lambda: None)

    if args.minimized:
        window.hide()
    else:
        window.show()

    exit_code = app.exec()
    emergency_cleanup()
    return int(exit_code)


if __name__ == "__main__":
    raise SystemExit(main())
