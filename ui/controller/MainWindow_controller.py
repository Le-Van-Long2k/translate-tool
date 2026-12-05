import logging
import sys
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QMessageBox, QProgressDialog, QWidget

from controller.box_chat_controller import BoxChatModeController
from controller.comic_controller import ComicModeController
from controller.screen_controller import ScreenModeController
if getattr(sys, "frozen", False):
    from ui_MainWindow import Ui_Form
else:
    from ui.ui_MainWindow import Ui_Form

logger = logging.getLogger(__name__)


def _create_backend_service():
    project_root = Path(__file__).resolve().parents[2]
    project_root_string = str(project_root)
    if project_root_string not in sys.path:
        sys.path.insert(0, project_root_string)

    from backend.main import TranslationBackend

    return TranslationBackend()


class MainWindowController(QWidget):
    """Main window controller for choosing a translate mode."""

    def __init__(self, backend_service=None):
        super().__init__()

        self.backend_service = (
            _create_backend_service() if backend_service is None else backend_service
        )
        self.ui = Ui_Form()
        self.ui.setupUi(self)
        self.setFixedSize(self.size())

        self.is_running = False
        self.backend_is_running = True
        self._closing = False
        self._closing_dialog = None
        self.popup_map = {
            "Dịch màn hình": ScreenModeController(self),
            "Dịch chat game": BoxChatModeController(self),
            "Dịch truyện tranh": ComicModeController(self),
        }
        self.ui.comboBox_mode.currentIndexChanged.connect(self.on_mode_changed)
        self.reset_to_default_mode()
        self._set_backend_status(True)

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

        self._show_closing_dialog()

        if self._closing_dialog is not None:
            self._closing_dialog.close()
            self._closing_dialog.deleteLater()
            self._closing_dialog = None

        try:
            self.backend_service.close()
        except Exception:
            logger.exception("Failed to close the translation backend")
            QMessageBox.warning(
                self,
                "Đóng ứng dụng",
                "Không thể giải phóng hoàn toàn tài nguyên của backend.",
            )

        event.accept()

    def _set_backend_status(self, is_running):
        self.backend_is_running = is_running
        color = "#22c55e" if is_running else "#dc2626"
        dot_text = "●"
        status_text = (
            "Backend tích hợp sẵn"
            if is_running
            else "Backend chưa sẵn sàng"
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

        is_screen_mode = mode_name == "Dịch màn hình"
        if is_screen_mode:
            answer = QMessageBox.question(
                self,
                "Xác nhận",
                "Bạn muốn chọn vùng màn hình để dịch một lần?",
                QMessageBox.StandardButton.Ok | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Cancel,
            )
            if answer != QMessageBox.StandardButton.Ok:
                self.reset_to_default_mode()
                return

        elif mode_name == "Dịch chat game":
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
            if is_screen_mode and isinstance(popup, ScreenModeController):
                popup.start_screen_selection()
            else:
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
