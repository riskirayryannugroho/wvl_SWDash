"""Colours and shared look. One light theme, so that figures look the same on every computer."""
import numpy as np
import pyqtgraph as pg
from PySide6.QtGui import QColor, QPalette

INK, SOFT, GRID, BG, PANEL = "#191919", "#666666", "#e7e7e7", "#ffffff", "#f6f6f6"
BLUE, ORANGE, AQUA, RED = "#257de0", "#f47230", "#00b894", "#dc3c3d"
METHOD = {"zone": BLUE, "cmpcc": ORANGE}
RAMP = ["#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"]
VS = pg.ColorMap(np.linspace(0, 1, len(RAMP)), [QColor(c) for c in RAMP])
IMAGE = pg.ColorMap(np.linspace(0, 1, 6), [QColor(c) for c in ("#ffffff", "#e6effa", "#b6d5f8", "#6aabf1", "#1b64be", "#0b2f63")])


def apply(app):
    app.setStyle("Fusion")
    p = QPalette()
    for role, c in ((QPalette.Window, PANEL), (QPalette.Base, BG), (QPalette.AlternateBase, PANEL),
                    (QPalette.Button, "#ffffff"), (QPalette.Text, INK), (QPalette.WindowText, INK),
                    (QPalette.ButtonText, INK), (QPalette.Highlight, BLUE), (QPalette.HighlightedText, BG),
                    (QPalette.ToolTipBase, BG), (QPalette.ToolTipText, INK), (QPalette.PlaceholderText, SOFT)):
        p.setColor(role, QColor(c))
    for role in (QPalette.Text, QPalette.ButtonText, QPalette.WindowText):
        p.setColor(QPalette.Disabled, role, QColor("#a5a5a5"))
    app.setPalette(p)
    app.setStyleSheet(f"""
        QGroupBox {{ font-weight: 600; border: none; margin-top: 20px; }}
        QGroupBox::title {{ subcontrol-origin: margin; left: 0; }}
        QTabBar::tab {{ padding: 8px 18px; }}
        QPushButton {{ padding: 5px 12px; }}
        QPushButton[main="true"] {{ background: {BLUE}; color: white; border: none; border-radius: 4px; padding: 7px 14px; }}
        QPushButton[main="true"]:disabled {{ background: #b9c4d0; }}
        QLabel[soft="true"] {{ color: {SOFT}; }}
        QLabel[notice="true"] {{ background: #fff4d6; padding: 7px; border-radius: 4px; }}
    """)
    pg.setConfigOptions(background=BG, foreground=SOFT, antialias=True, imageAxisOrder="row-major")


def plot(title="", x="", y="", view=None):
    w = pg.PlotWidget(viewBox=view) if view else pg.PlotWidget()
    if title:
        w.setTitle(title, color=INK, size="10pt", bold=True)
    w.setLabel("bottom", x)
    w.setLabel("left", y)
    w.setMenuEnabled(False)
    w.hideButtons()
    # units stay as written: no automatic switch to km or ms
    for side in ("bottom", "left"):
        w.getAxis(side).enableAutoSIPrefix(False)
    return w
