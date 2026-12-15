import sys

from PySide6.QtWidgets import QApplication

from launcher import Launcher


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("Desktop Buddy")
    # The pet (a Qt.Tool window) must keep the app alive even when the
    # launcher window is closed, so don't quit on last window closed.
    app.setQuitOnLastWindowClosed(False)

    launcher = Launcher()
    launcher.show()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
