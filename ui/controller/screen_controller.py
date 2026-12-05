import sys

import cv2
from PySide6.QtCore import QByteArray, QBuffer, QIODevice, Qt, QThread, Signal
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import QMessageBox, QWidget

from utils.ScreenSelector import ScreenSelector

if getattr(sys, "frozen", False):
    from ui_screen_popup import Ui_screen_translate_form
else:
    from ui.ui_screen_popup import Ui_screen_translate_form


class ScreenTranslationWorker(QThread):
    translation_complete = Signal(QImage)
    error = Signal(str)

    def __init__(self, image, backend_service):
        super().__init__()
        self.image = image.copy()
        self.backend_service = backend_service

    def run(self):
        try:
            if (
                self.image.isNull()
                or self.image.width() <= 1
                or self.image.height() <= 1
            ):
                raise ValueError("Screen capture image is empty")

            byte_array = QByteArray()
            buffer = QBuffer(byte_array)
            if not buffer.open(QIODevice.WriteOnly):
                raise OSError("Unable to prepare the cropped image")

            image_saved = self.image.save(buffer, "PNG")
            buffer.close()
            if not image_saved:
                raise OSError("Unable to encode the cropped image")

            translated = self.backend_service.translate_comic(byte_array.data())
            success, encoded = cv2.imencode(".png", translated)
            if not success:
                raise OSError("Unable to encode the translated image")

            result = QImage.fromData(encoded.tobytes())
            if result.isNull():
                raise ValueError("Backend returned an invalid translated image")

            self.translation_complete.emit(result)
        except Exception as exc:
            self.error.emit(str(exc))


class ScreenModeController(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.main_window = parent
        self._screen_selector = None
        self._worker = None

        self.popup = QWidget()
        self.popup.setWindowTitle("Dịch màn hình")
        self.popup.setWindowFlags(Qt.Tool | Qt.WindowStaysOnTopHint)
        self.popup.resize(760, 560)

        self.ui = Ui_screen_translate_form()
        self.ui.setupUi(self.popup)
        self.ui.status_label.setText("Chọn vùng màn hình để dịch")
        self.popup.closeEvent = self._handle_popup_close
        self.popup.hide()

    def _handle_popup_close(self, event):
        if self.main_window is not None and hasattr(
            self.main_window,
            "reset_to_default_mode",
        ):
            self.main_window.reset_to_default_mode()
        event.accept()

    def show(self):
        self.popup.show()
        self.popup.raise_()

    def hide(self):
        self.popup.hide()
        if self._screen_selector is not None and self._screen_selector.isVisible():
            self._screen_selector.cancel()

    def start_screen_selection(self):
        if self._screen_selector is None:
            self._screen_selector = ScreenSelector()
            self._screen_selector.area_selected.connect(
                self._on_screen_region_selected
            )

        self.ui.status_label.setText("Chọn vùng màn hình để dịch")
        self.ui.result_label.clear()
        self.popup.hide()
        self._screen_selector.start_capture()

    def _on_screen_region_selected(self, rect, image):
        del rect
        self.popup.show()
        self.popup.raise_()

        if image is None or image.isNull() or image.width() <= 1 or image.height() <= 1:
            self.ui.status_label.setText("Không thể chụp vùng màn hình đã chọn")
            return

        if self._worker is not None and self._worker.isRunning():
            return

        self.ui.status_label.setText("Đang dịch vùng màn hình...")
        self._worker = ScreenTranslationWorker(
            image,
            self.main_window.backend_service,
        )
        self._worker.translation_complete.connect(self._on_translation_complete)
        self._worker.error.connect(self._on_translation_error)
        self._worker.finished.connect(self._on_worker_finished)
        self._worker.start()

    def _on_translation_complete(self, image):
        pixmap = QPixmap.fromImage(image)
        if pixmap.isNull():
            self._on_translation_error("Backend returned an invalid translated image")
            return

        self.ui.result_label.setPixmap(
            pixmap.scaled(
                self.ui.result_label.size(),
                Qt.KeepAspectRatio,
                Qt.SmoothTransformation,
            )
        )
        self.ui.status_label.setText("Đã dịch xong")

    def _on_translation_error(self, message):
        self.ui.status_label.setText("Dịch màn hình thất bại")
        QMessageBox.warning(
            self.popup,
            "Lỗi dịch màn hình",
            message,
        )

    def _on_worker_finished(self):
        worker = self.sender()
        if worker is self._worker:
            self._worker = None
            worker.deleteLater()
