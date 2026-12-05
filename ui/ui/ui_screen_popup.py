# -*- coding: utf-8 -*-

from PySide6.QtCore import QCoreApplication, QMetaObject, Qt
from PySide6.QtWidgets import QLabel, QSizePolicy, QVBoxLayout, QWidget


class Ui_screen_translate_form(object):
    def setupUi(self, screen_translate_form):
        if not screen_translate_form.objectName():
            screen_translate_form.setObjectName("screen_translate_form")
        screen_translate_form.resize(760, 560)

        self.verticalLayout = QVBoxLayout(screen_translate_form)
        self.status_label = QLabel(screen_translate_form)
        self.status_label.setAlignment(Qt.AlignCenter)
        self.verticalLayout.addWidget(self.status_label)

        self.result_label = QLabel(screen_translate_form)
        size_policy = QSizePolicy(
            QSizePolicy.Expanding,
            QSizePolicy.Expanding,
        )
        self.result_label.setSizePolicy(size_policy)
        self.result_label.setMinimumSize(640, 460)
        self.result_label.setAlignment(Qt.AlignCenter)
        self.verticalLayout.addWidget(self.result_label)

        self.retranslateUi(screen_translate_form)
        QMetaObject.connectSlotsByName(screen_translate_form)

    def retranslateUi(self, screen_translate_form):
        screen_translate_form.setWindowTitle(
            QCoreApplication.translate(
                "screen_translate_form",
                "Dịch màn hình",
                None,
            )
        )
        self.status_label.setText(
            QCoreApplication.translate(
                "screen_translate_form",
                "Chọn vùng màn hình để dịch",
                None,
            )
        )
        self.result_label.setText("")
