"""Delete all top-level Qt widgets after a test module: leaked windows (each with menus,
popups and timers) slow the event loop of later modules and make timer tests flaky."""


def dispose_all() -> None:
    from PySide6.QtCore import QCoreApplication, QEvent
    from PySide6.QtWidgets import QApplication

    if QApplication.instance() is None:
        return
    for w in QApplication.topLevelWidgets():
        w.close()
        w.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
