"""KineCaps entry point:  python -m kinecaps.app [--hub project.json]"""
import getpass
import sys

from PySide6.QtCore import QTimer
from PySide6.QtGui import QPalette, QColor
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication


def _dark(app: QApplication):
    app.setStyle("Fusion")
    p = QPalette()
    for role, c in ((QPalette.Window, "#232327"), (QPalette.WindowText, "#e8e8ea"),
                    (QPalette.Base, "#1a1a1d"), (QPalette.AlternateBase, "#2a2a2f"),
                    (QPalette.Text, "#e8e8ea"), (QPalette.Button, "#2e2e34"),
                    (QPalette.ButtonText, "#e8e8ea"), (QPalette.Highlight, "#e0533d"),
                    (QPalette.HighlightedText, "#ffffff"), (QPalette.ToolTipBase, "#2e2e34"),
                    (QPalette.ToolTipText, "#e8e8ea"), (QPalette.PlaceholderText, "#808088")):
        p.setColor(role, QColor(c))
    app.setPalette(p)


CHANNEL = f"kinecaps-{getpass.getuser()}"


def hand_over(path: str) -> bool:
    """Give a project to a KineCaps window that is already open."""
    s = QLocalSocket()
    s.connectToServer(CHANNEL)
    if not s.waitForConnected(400):
        return False
    s.write((path + "\n").encode("utf-8"))
    s.waitForBytesWritten(1000)
    ok = s.waitForReadyRead(2000)  # the window answers once it has the message
    s.disconnectFromServer()
    return ok


def listen(window) -> QLocalServer:
    server = QLocalServer(window)
    server.setSocketOptions(QLocalServer.UserAccessOption)

    def incoming():
        sock = server.nextPendingConnection()

        def read():
            if sock.canReadLine():
                path = bytes(sock.readLine()).decode("utf-8").strip()
                sock.write(b"ok\n")
                sock.flush()
                QTimer.singleShot(0, lambda: window.open_from_hub(path))
        sock.readyRead.connect(read)
        sock.disconnected.connect(sock.deleteLater)
        read()
    server.newConnection.connect(incoming)
    if not server.listen(CHANNEL):  # left behind by a crash
        QLocalServer.removeServer(CHANNEL)
        server.listen(CHANNEL)
    return server


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("KineCaps")
    app.setOrganizationName("KineCaps")
    hub = sys.argv[sys.argv.index("--hub") + 1] if "--hub" in sys.argv[:-1] else None
    if hub and hand_over(hub):
        return
    from .ui import theme
    theme.apply(app)
    from .core.fonts import load_bundled_fonts
    load_bundled_fonts()
    from .ui.main_window import MainWindow
    w = MainWindow()
    w.show()
    server = listen(w)  # noqa: F841  (kept alive by the window)
    if hub:
        QTimer.singleShot(0, lambda: w.open_from_hub(hub))
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
