"""Start the app: python -m maswapp [project.swd]"""
import multiprocessing
import sys


def main():
    # Qt is imported here, not at the top, so that calculation processes start without it
    from PySide6.QtWidgets import QApplication

    from maswapp.ui import style
    from maswapp.ui.main import MainWindow
    app = QApplication(sys.argv)
    style.apply(app)
    w = MainWindow()
    w.show()
    if len(sys.argv) > 1:
        w.open_path(sys.argv[1])
    sys.exit(app.exec())


if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()
