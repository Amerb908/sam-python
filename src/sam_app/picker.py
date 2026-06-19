"""Game picker window -- lists owned games with achievements/stats via the
Steam Web API, and launches the per-game Manager window as a subprocess.

A subprocess (not an in-process window switch) is required: steamclient.dylib
registers the impersonated AppID once, at load time, for the life of the
process (see sam_bridge.Client and the project notes on steam_appid.txt
timing) -- exactly why the original SAM splits into SAM.Picker.exe and
SAM.Game.exe rather than reusing one process for every game.
"""

from __future__ import annotations

import os
import subprocess
import sys

from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from sam_data.webapi import OwnedGame, SteamWebApiClient, WebApiError

_SRC_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class _LoadGamesThread(QThread):
    loaded = Signal(list)
    failed = Signal(str)

    def run(self) -> None:
        try:
            client = SteamWebApiClient()
            games = client.get_owned_games()
        except WebApiError as e:
            self.failed.emit(str(e))
            return
        except Exception as e:
            self.failed.emit(f"Failed to fetch owned games: {e}")
            return
        games = [g for g in games if g.has_community_visible_stats]
        games.sort(key=lambda g: g.name.lower())
        self.loaded.emit(games)


class GamePicker(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("SAM - Game Picker")
        self.resize(640, 480)

        self._games: list[OwnedGame] = []
        self._filtered: list[OwnedGame] = []

        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)

        search_row = QHBoxLayout()
        self.search_box = QLineEdit()
        self.search_box.setPlaceholderText("Search your library...")
        self.search_box.textChanged.connect(self._apply_filter)
        search_row.addWidget(self.search_box)
        layout.addLayout(search_row)

        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels(["AppID", "Name"])
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.doubleClicked.connect(self._open_selected)
        layout.addWidget(self.table)

        manual_row = QHBoxLayout()
        self.manual_appid = QLineEdit()
        self.manual_appid.setPlaceholderText("Or enter an AppID directly...")
        open_button = QPushButton("Open")
        open_button.clicked.connect(self._open_manual)
        manual_row.addWidget(self.manual_appid)
        manual_row.addWidget(open_button)
        layout.addLayout(manual_row)

        self.status_label = QLabel("Loading your library...")
        layout.addWidget(self.status_label)

        self._load_thread = _LoadGamesThread()
        self._load_thread.loaded.connect(self._on_loaded)
        self._load_thread.failed.connect(self._on_load_failed)
        self._load_thread.start()

    def _on_loaded(self, games: list[OwnedGame]) -> None:
        self._games = games
        self.status_label.setText(f"{len(games)} games with achievements/stats")
        self._apply_filter()

    def _on_load_failed(self, message: str) -> None:
        self.status_label.setText(f"Failed to load library: {message}")
        QMessageBox.warning(self, "Error", message)

    def _apply_filter(self) -> None:
        query = self.search_box.text().strip().lower()
        self._filtered = [g for g in self._games if query in g.name.lower()] if query else list(
            self._games
        )

        self.table.setRowCount(len(self._filtered))
        for row, game in enumerate(self._filtered):
            self.table.setItem(row, 0, QTableWidgetItem(str(game.app_id)))
            self.table.setItem(row, 1, QTableWidgetItem(game.name))

    def _open_selected(self) -> None:
        row = self.table.currentRow()
        if row < 0 or row >= len(self._filtered):
            return
        self._launch_manager(self._filtered[row].app_id)

    def _open_manual(self) -> None:
        text = self.manual_appid.text().strip()
        if not text.isdigit():
            QMessageBox.warning(self, "Error", "Please enter a valid numeric AppID.")
            return
        self._launch_manager(int(text))

    def _launch_manager(self, app_id: int) -> None:
        subprocess.Popen([sys.executable, "-m", "sam_app.manager", str(app_id)], cwd=_SRC_DIR)


def main() -> None:
    sys.path.insert(0, _SRC_DIR)
    app = QApplication(sys.argv)
    window = GamePicker()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
