# main.py
"""
Точка входа в симулятор криптобиржи.
Запускает приложение с графическим интерфейсом.
"""

import sys
from PyQt5.QtWidgets import QApplication
from ui import MainWindow

if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    window = MainWindow()
    window.show()
    sys.exit(app.exec_())