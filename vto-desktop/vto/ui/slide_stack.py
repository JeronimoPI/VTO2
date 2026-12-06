"""Bottom area under the video: the Live block, with the Review + Uitslag block sliding over it.

Always the same height, so the video never changes size when switching Live <-> Review.
"""
from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QPoint, QPropertyAnimation, QSize
from PySide6.QtWidgets import QWidget

SLIDE_MS = 200


class SlideStack(QWidget):
    def __init__(self, live: QWidget, review: QWidget, parent=None):
        super().__init__(parent)
        self.setObjectName("bottom-stack")
        self.live, self.review = live, review
        live.setParent(self)
        review.setParent(self)
        review.setVisible(False)
        self._on = False
        self._anim = QPropertyAnimation(review, b"pos", self)
        self._anim.setDuration(SLIDE_MS)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self._anim.finished.connect(self._settle)

    def fit(self) -> None:
        """Fixed height = the taller of the two blocks."""
        self.setFixedHeight(max(self.live.sizeHint().height(), self.review.sizeHint().height()))

    def sizeHint(self) -> QSize:
        return QSize(max(self.live.sizeHint().width(), self.review.sizeHint().width()), self.height())

    def minimumSizeHint(self) -> QSize:
        return QSize(0, self.height())

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        w, h = self.width(), self.height()
        self.live.setGeometry(0, 0, w, h)
        self.review.setGeometry(0, 0 if self._on else h, w, h)

    def is_review(self) -> bool:
        return self._on

    def show_review(self, on: bool, animate: bool = True) -> None:
        if on == self._on:
            return
        self._on = on
        h = self.height()
        self._anim.stop()
        if on:
            self.review.setGeometry(0, h, self.width(), h)
            self.review.setVisible(True)
            self.review.raise_()
        else:
            self.live.setVisible(True)
        start, end = (QPoint(0, h), QPoint(0, 0)) if on else (QPoint(0, self.review.y()), QPoint(0, h))
        if not animate or not self.isVisible():
            self.review.move(end)
            self._settle()
            return
        self._anim.setStartValue(start)
        self._anim.setEndValue(end)
        self._anim.start()

    def _settle(self) -> None:
        """After the slide: only the block in front stays visible (and clickable)."""
        self.live.setVisible(not self._on)
        self.review.setVisible(self._on)
        self.review.move(0, 0 if self._on else self.height())
