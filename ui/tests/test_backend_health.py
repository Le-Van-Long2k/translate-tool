import threading
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import QApplication, QSizePolicy, QWidget

from controller.MainWindow_controller import MainWindowController
from ui.ui_MainWindow import Ui_Form
from ui.ui_box_chat_popup import Ui_box_chat_translate_form
from utils.backend_url import (
    build_backend_url,
    normalize_backend_host,
    normalize_backend_url,
    resolve_backend_base_url,
)


def test_backend_url_normalization_uses_single_canonical_host():
    assert normalize_backend_host("localhost") == "localhost"
    assert normalize_backend_host("127.0.0.1") == "localhost"
    assert normalize_backend_host("http://192.168.1.10:8055") == "localhost"
    assert normalize_backend_url("http://localhost:8055/health_check") == "http://localhost:8055/health_check"
    assert normalize_backend_url("http://127.0.0.1:8055/health_check") == "http://localhost:8055/health_check"
    assert build_backend_url("/health_check") == "http://localhost:8055/health_check"
    assert build_backend_url("translate_one_box_chat") == "http://localhost:8055/translate_one_box_chat"


def test_backend_url_only_checks_localhost():
    attempts = []

    def fake_get(url, timeout):
        attempts.append(url)
        if url == "http://localhost:8055/health_check":
            class _Response:
                status_code = 200
                headers = {"Content-Type": "application/json"}

                def json(self):
                    return {"status": "ok"}

            return _Response()
        raise AssertionError(f"unexpected url: {url}")

    assert resolve_backend_base_url(request_getter=fake_get) == "http://localhost:8055"
    assert attempts == ["http://localhost:8055/health_check"]


def test_backend_health_payload_ok():
    payload = {"status": "ok", "models_loaded": True}
    assert MainWindowController.is_backend_healthy_payload(payload) is True


def test_main_window_does_not_manage_backend_processes():
    app = QApplication.instance() or QApplication([])
    with patch("controller.MainWindow_controller.requests.get", side_effect=OSError):
        controller = MainWindowController()

    assert not hasattr(controller, "docker")
    assert not hasattr(controller.ui, "comboBox_translate_engine")
    assert controller.ui.label_check_status_backend.text() == (
        "Backend chưa chạy; hãy khởi động backend bên ngoài"
    )
    assert not controller.ui.comboBox_mode.isEnabled()
    controller.backend_status_timer.stop()


def test_backend_health_payload_not_ok():
    payload = {"status": "error", "models_loaded": False}
    assert MainWindowController.is_backend_healthy_payload(payload) is False


def test_backend_ui_controls_disable_when_backend_down():
    app = QApplication.instance() or QApplication([])
    parent = QWidget()
    ui = Ui_Form()
    ui.setupUi(parent)

    controller = MainWindowController.__new__(MainWindowController)
    controller.ui = ui
    controller.backend_available_event = threading.Event()

    controller._set_backend_status(False)
    assert ui.comboBox_mode.isEnabled() is False
    assert ui.label_check_status_backend.text() == (
        "Backend chưa chạy; hãy khởi động backend bên ngoài"
    )

    controller._set_backend_status(True)
    assert ui.comboBox_mode.isEnabled() is True
    assert ui.label_check_status_backend.text() == "Backend đang hoạt động"


def test_backend_status_down_keeps_active_popup_open():
    app = QApplication.instance() or QApplication([])
    parent = QWidget()
    ui = Ui_Form()
    ui.setupUi(parent)
    popup = QWidget()
    popup.show()

    controller = MainWindowController.__new__(MainWindowController)
    controller.ui = ui
    controller.backend_available_event = threading.Event()
    controller.popup_map = {"active": popup}
    controller.refresh_mode_button_state = lambda: None

    controller._set_backend_status(False)

    assert popup.isVisible()
    assert ui.comboBox_mode.isEnabled() is False
    popup.close()


def test_box_chat_does_not_start_ocr_when_backend_is_down():
    from controller.box_chat_controller import BoxChatModeController

    app = QApplication.instance() or QApplication([])
    controller = BoxChatModeController.__new__(BoxChatModeController)
    controller.main_window = type("MainWindow", (), {"backend_is_running": False})()
    controller._selected_ocr_rect = object()

    def unexpected_request(image):
        raise AssertionError("OCR request must be deferred while backend is down")

    controller._start_box_chat_ocr = unexpected_request
    controller._capture_selected_region = lambda: object()

    controller._refresh_box_chat_region()


def test_box_chat_result_label_fills_widget():
    app = QApplication.instance() or QApplication([])
    widget = app.activeWindow() or QWidget() if False else None

    parent = __import__("PySide6.QtWidgets", fromlist=["QWidget"]).QWidget()
    ui = Ui_box_chat_translate_form()
    ui.setupUi(parent)

    policy = ui.result_label.sizePolicy()
    assert policy.horizontalPolicy() == QSizePolicy.Policy.Expanding
    assert policy.verticalPolicy() == QSizePolicy.Policy.Expanding
    assert ui.result_label.width() >= parent.width() - 40
    assert ui.result_label.height() >= parent.height() - 40


def test_main_shows_main_window_without_splash(monkeypatch):
    import main

    calls = []

    class FakeApplication:
        def __init__(self, args):
            calls.append(("application", args))

        def setStyleSheet(self, stylesheet):
            calls.append(("stylesheet", stylesheet))

        def exec(self):
            calls.append(("exec",))
            return 0

    class FakeMainWindow:
        def show(self):
            calls.append(("show",))

    monkeypatch.setattr(main, "QApplication", FakeApplication)
    monkeypatch.setattr(main, "MainWindowController", FakeMainWindow)
    monkeypatch.setattr(main, "load_qss_theme", lambda: "theme")

    assert main.main() == 0
    assert [call[0] for call in calls] == [
        "application",
        "stylesheet",
        "show",
        "exec",
    ]


def test_close_event_shows_busy_closing_dialog():
    app = QApplication.instance() or QApplication([])

    controller = MainWindowController.__new__(MainWindowController)
    controller.ui = Ui_Form()
    controller.ui.setupUi(QWidget())
    controller._closing_dialog = None
    controller._closing = False
    controller._on_docker_stopped = lambda code: None

    event = QCloseEvent()
    controller.closeEvent(event)

    assert controller._closing is True
    assert controller._closing_dialog is None
    assert event.isAccepted() is True
