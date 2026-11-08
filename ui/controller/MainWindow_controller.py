import io
import sys
import threading

import requests
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import QApplication, QMessageBox, QProgressDialog, QWidget

from controller.box_chat_controller import BoxChatModeController
from controller.comic_controller import ComicModeController
from controller.screen_controller import ScreenModeController
if getattr(sys, "frozen", False):
    from ui_MainWindow import Ui_Form
else:
    from ui.ui_MainWindow import Ui_Form
from utils.backend_url import (
    DEFAULT_BACKEND_HOST,
    DEFAULT_BACKEND_PORT,
    update_backend_host,
)

class MainWindowController(QWidget):
    """Main window controller for choosing a translate mode."""

    backend_health_checked = Signal(str, bool)

    def __init__(self):
        super().__init__()

        self.ui = Ui_Form()
        self.ui.setupUi(self)
        self.setFixedSize(self.size())

        self.is_running = False
        self.backend_is_running = False
        self.backend_available_event = threading.Event()
        self._backend_check_in_progress = False
        self.backend_host = DEFAULT_BACKEND_HOST
        self._closing = False
        self._closing_dialog = None
        self.popup_map = {
            "Dịch màn hình": ScreenModeController(self),
            "Dịch chat game": BoxChatModeController(self),
            "Dịch truyện tranh": ComicModeController(self),
        }
        self.ui.comboBox_mode.currentIndexChanged.connect(self.on_mode_changed)
        self.backend_health_checked.connect(self._on_backend_health_checked)

        self.backend_status_timer = QTimer(self)
        self.backend_status_timer.setInterval(1000)
        self.backend_status_timer.timeout.connect(self.check_backend_status)
        self.reset_to_default_mode()
        self._set_backend_status(False)
        self.check_backend_status()
        self.backend_status_timer.start()

    def _show_closing_dialog(self):
        if self._closing_dialog is not None:
            if self._closing_dialog.isVisible():
                return
            self._closing_dialog.deleteLater()

        try:
            self._closing_dialog = QProgressDialog(
                "Đang đóng ứng dụng...",
                "",
                0,
                0,
                self,
            )
            self._closing_dialog.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
            self._closing_dialog.setWindowFlag(Qt.WindowType.Tool, True)
            self._closing_dialog.setWindowModality(Qt.WindowModality.ApplicationModal)
            self._closing_dialog.setAutoClose(False)
            self._closing_dialog.setAutoReset(False)
            self._closing_dialog.setCancelButton(None)
            self._closing_dialog.setMinimumDuration(0)
            self._closing_dialog.setValue(0)
            self._closing_dialog.show()
            self._closing_dialog.raise_()
            self._closing_dialog.activateWindow()
            QApplication.processEvents()
        except RuntimeError:
            self._closing_dialog = None

    def closeEvent(self, event):
        print("Closing application...")

        if self._closing:
            event.accept()
            return

        self._closing = True

        backend_status_timer = getattr(self, "backend_status_timer", None)
        if backend_status_timer is not None and backend_status_timer.isActive():
            backend_status_timer.stop()

        self._show_closing_dialog()

        if self._closing_dialog is not None:
            self._closing_dialog.close()
            self._closing_dialog.deleteLater()
            self._closing_dialog = None

        event.accept()
        
    @staticmethod
    def is_backend_healthy_payload(payload):
        if payload.get("status") == "ok":
            return True
        return False

    def _set_backend_status(self, is_running):
        self.backend_is_running = is_running
        if is_running:
            self.backend_available_event.set()
        else:
            self.backend_available_event.clear()
        color = "#22c55e" if is_running else "#dc2626"
        dot_text = "●"
        status_text = (
            "Backend đang hoạt động"
            if is_running
            else "Backend chưa chạy; hãy khởi động backend bên ngoài"
        )

        font = self.ui.label_radio_check_backend.font()
        font.setPointSize(18)
        font.setBold(True)
        self.ui.label_radio_check_backend.setFont(font)
        self.ui.label_radio_check_backend.setText(dot_text)
        self.ui.label_radio_check_backend.setStyleSheet(f"color: {color};")

        self.ui.label_check_status_backend.setText(status_text)
        self.ui.label_check_status_backend.setStyleSheet(f"color: {color};")

        self.ui.comboBox_mode.setEnabled(is_running)

        if is_running:
            self.refresh_mode_button_state()

    def check_backend_status(self):
        if self._backend_check_in_progress:
            return

        host = self.backend_host
        self._backend_check_in_progress = True
        threading.Thread(
            target=self._check_backend_health,
            args=(host,),
            daemon=True,
        ).start()

    def _check_backend_health(self, host):
        health_url = f"http://{host}:{DEFAULT_BACKEND_PORT}/health_check"

        try:
            response = requests.get(health_url, timeout=5)
            response.raise_for_status()
            content_type = response.headers.get("Content-Type", "")
            payload = response.json() if "application/json" in content_type.lower() else {}
            is_healthy = self.is_backend_healthy_payload(payload)
        except (OSError, requests.RequestException, ValueError):
            is_healthy = False

        self.backend_health_checked.emit(host, is_healthy)

    def _on_backend_health_checked(self, host, is_healthy):
        self._backend_check_in_progress = False
        if is_healthy:
            update_backend_host(host)
            self.backend_host = host
            self.backend_status_timer.setInterval(5000)

        self._set_backend_status(is_healthy)

    def refresh_mode_button_state(self):
        mode_name = self.ui.comboBox_mode.currentText()

    def reset_to_default_mode(self):
        self.is_running = False
        self.ui.comboBox_mode.blockSignals(True)
        if self.ui.comboBox_mode.currentIndex() != 0:
            self.ui.comboBox_mode.setCurrentIndex(0)
        self.ui.comboBox_mode.blockSignals(False)
        self.refresh_mode_button_state()

        for popup in getattr(self, "popup_map", {}).values():
            popup.hide()

    def on_mode_changed(self, index):
        del index
        mode_name = self.ui.comboBox_mode.currentText()

        if mode_name == "Vui lòng chọn chế độ":
            self.refresh_mode_button_state()
            return

        if mode_name == "Dịch chat game":
            answer = QMessageBox.question(
                self,
                "Xác nhận",
                "Bạn muốn chọn vùng OCR để dịch chat game?",
                QMessageBox.StandardButton.Ok | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Cancel,
            )
            if answer != QMessageBox.StandardButton.Ok:
                self.reset_to_default_mode()
                return

            box_chat_popup = self.popup_map.get(mode_name)
            if isinstance(box_chat_popup, BoxChatModeController):
                box_chat_popup.start_box_chat_selection()

        self.refresh_mode_button_state()

        for popup_name, popup in self.popup_map.items():
            popup.hide()

        popup = self.popup_map.get(mode_name)
        if popup is not None:
            popup.show()
            popup.raise_()

    def on_start_stop_clicked(self):
        mode_name = self.ui.comboBox_mode.currentText()
        if mode_name in ("", "Vui lòng chọn chế độ"):
            return

        self.is_running = not self.is_running
        action = "Dừng" if self.is_running else "Bắt đầu"

    def _update_mode_state(self):
        self.on_mode_changed(0)
