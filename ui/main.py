import sys
from pathlib import Path

import resources_rc
from PySide6.QtWidgets import QApplication

from controller.MainWindow_controller import MainWindowController

def load_qss_theme():
    qss_path = Path(__file__).resolve().parent / "styles.qss"
    if qss_path.exists():
        return qss_path.read_text(encoding="utf-8")
    return ""


def main():
    app = QApplication(sys.argv)
    app.setStyleSheet(load_qss_theme())

    window = MainWindowController()
    window.show()

    return app.exec()


if __name__ == "__main__":
    sys.exit(main())