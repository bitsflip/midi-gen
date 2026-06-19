"""Entry point for Math MIDI Studio.

Run with:

    python3 main.py

A QT_QPA_PLATFORM=offscreen environment variable can be set for headless
testing (no on-screen window will appear, but the application still runs).
"""

import sys

from PySide6 import QtWidgets

from main_window import MainWindow


def main() -> int:
    app = QtWidgets.QApplication(sys.argv)
    app.setApplicationName("Math MIDI Studio")
    app.setOrganizationName("Math MIDI Studio")

    window = MainWindow()
    window.show()

    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
