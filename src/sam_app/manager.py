"""Per-game achievement/stat editor window.

Launched as `python -m sam_app.manager <appid>` by the picker (a fresh
process per game -- see picker.py for why). Mirrors SAM.Game/Manager.cs:
connect, RequestUserStats, wait for the UserStatsReceived callback, load the
cached schema, populate achievements/stats, let the user toggle/edit, then
SetAchievement/SetStatValue + StoreStats on "Store".
"""

from __future__ import annotations

import os
import sys

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from sam_bridge import USER_STATS_RECEIVED, Client, ClientInitializeError, parse_user_stats_received
from sam_bridge.native import default_steam_install_path
from sam_data.models import AchievementItem, FloatStatItem, IntStatItem, StatIsProtectedError
from sam_data.schema import FloatStatDefinition, IntegerStatDefinition, load_user_game_stats_schema

_SRC_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

ACHIEVEMENT_ROLE = Qt.UserRole
STAT_ROLE = Qt.UserRole


class Manager(QMainWindow):
    def __init__(self, client: Client, app_id: int):
        super().__init__()
        self.client = client
        self.app_id = app_id
        self.achievements: list[AchievementItem] = []
        self.stats: list = []  # IntStatItem | FloatStatItem
        self._schema_loaded = False

        name = client.steam_apps001.get_app_data(app_id, "name") or f"App {app_id}"
        self.setWindowTitle(f"SAM - {name}")
        self.resize(720, 560)

        self._build_ui()

        self._timer = QTimer(self)
        self._timer.setInterval(100)
        self._timer.timeout.connect(self._on_timer)
        self._timer.start()

        self.refresh_stats()

    # -- UI construction -----------------------------------------------

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)

        toolbar = QHBoxLayout()
        self.refresh_button = QPushButton("Refresh")
        self.refresh_button.clicked.connect(self.refresh_stats)
        self.store_button = QPushButton("Store")
        self.store_button.clicked.connect(self._on_store)
        toolbar.addWidget(self.refresh_button)
        toolbar.addWidget(self.store_button)
        toolbar.addStretch()
        root.addLayout(toolbar)

        self.tabs = QTabWidget()
        root.addWidget(self.tabs)

        # Achievements tab
        ach_tab = QWidget()
        ach_layout = QVBoxLayout(ach_tab)

        ach_toolbar = QHBoxLayout()
        self.filter_box = QLineEdit()
        self.filter_box.setPlaceholderText("Filter achievements...")
        self.filter_box.textChanged.connect(self._refresh_achievement_list)
        lock_all = QPushButton("Lock All")
        lock_all.clicked.connect(self._on_lock_all)
        unlock_all = QPushButton("Unlock All")
        unlock_all.clicked.connect(self._on_unlock_all)
        invert_all = QPushButton("Invert All")
        invert_all.clicked.connect(self._on_invert_all)
        ach_toolbar.addWidget(self.filter_box)
        ach_toolbar.addWidget(lock_all)
        ach_toolbar.addWidget(unlock_all)
        ach_toolbar.addWidget(invert_all)
        ach_layout.addLayout(ach_toolbar)

        self.achievement_list = QListWidget()
        self.achievement_list.itemChanged.connect(self._on_achievement_item_changed)
        ach_layout.addWidget(self.achievement_list)
        self.tabs.addTab(ach_tab, "Achievements")

        # Statistics tab
        stats_tab = QWidget()
        stats_layout = QVBoxLayout(stats_tab)

        self.enable_stats_editing = QCheckBox("Enable stats editing (I understand the risk)")
        self.enable_stats_editing.stateChanged.connect(self._on_stats_editing_toggled)
        stats_layout.addWidget(self.enable_stats_editing)

        self.stats_table = QTableWidget(0, 3)
        self.stats_table.setHorizontalHeaderLabels(["Name", "Value", "Extra"])
        self.stats_table.horizontalHeader().setStretchLastSection(True)
        self.stats_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.stats_table.itemChanged.connect(self._on_stat_item_changed)
        stats_layout.addWidget(self.stats_table)
        self.tabs.addTab(stats_tab, "Statistics")

        self.status_label = QLabel("Connecting...")
        root.addWidget(self.status_label)

        self._set_input_enabled(False)

    def _set_input_enabled(self, enabled: bool) -> None:
        self.refresh_button.setEnabled(enabled)
        self.store_button.setEnabled(enabled)

    # -- Steam connection lifecycle -------------------------------------

    def _on_timer(self) -> None:
        for callback_id, data in self.client.run_callbacks():
            if callback_id == USER_STATS_RECEIVED:
                self._on_user_stats_received(parse_user_stats_received(data))

    def refresh_stats(self) -> None:
        self.achievement_list.clear()
        self.stats_table.setRowCount(0)
        steam_id = self.client.steam_user.get_steam_id()
        self.client.steam_user_stats.request_user_stats(steam_id)
        self.status_label.setText("Retrieving stat information...")
        self._set_input_enabled(False)

    def _on_user_stats_received(self, msg) -> None:
        if msg.result != 1:
            self.status_label.setText(f"Error while retrieving stats (result={msg.result}).")
            self._set_input_enabled(True)
            return

        if not self._schema_loaded:
            self.schema = load_user_game_stats_schema(default_steam_install_path(), self.app_id)
            if self.schema is None:
                self.status_label.setText(
                    "Failed to load stats schema (no cached UserGameStatsSchema for this app)."
                )
                self._set_input_enabled(True)
                return
            self._schema_loaded = True

        self._load_achievements()
        self._load_statistics()
        self.status_label.setText(
            f"Retrieved {len(self.achievements)} achievements and {len(self.stats)} statistics."
        )
        self._set_input_enabled(True)

    # -- Achievements -----------------------------------------------------

    def _load_achievements(self) -> None:
        self.achievements = []
        for definition in self.schema.achievements:
            if not definition.id:
                continue
            ok, is_achieved, unlock_time = self.client.steam_user_stats.get_achievement_and_unlock_time(
                definition.id
            )
            if not ok:
                continue
            self.achievements.append(
                AchievementItem(
                    id=definition.id,
                    name=definition.name,
                    description=definition.description,
                    permission=definition.permission,
                    is_achieved=is_achieved,
                    unlock_time=unlock_time,
                    original_achieved=is_achieved,
                )
            )
        self._refresh_achievement_list()

    def _refresh_achievement_list(self) -> None:
        query = self.filter_box.text().strip().lower()
        self.achievement_list.blockSignals(True)
        self.achievement_list.clear()
        for ach in self.achievements:
            if query and query not in ach.name.lower() and query not in ach.description.lower():
                continue
            text = f"{ach.name} -- {ach.description}" if ach.description else ach.name
            if ach.is_protected:
                text += "  [protected]"
            item = QListWidgetItem(text)
            item.setData(ACHIEVEMENT_ROLE, ach)
            flags = Qt.ItemIsEnabled | Qt.ItemIsSelectable
            if not ach.is_protected:
                flags |= Qt.ItemIsUserCheckable
            item.setFlags(flags)
            item.setCheckState(Qt.Checked if ach.is_achieved else Qt.Unchecked)
            self.achievement_list.addItem(item)
        self.achievement_list.blockSignals(False)

    def _on_achievement_item_changed(self, item: QListWidgetItem) -> None:
        ach: AchievementItem = item.data(ACHIEVEMENT_ROLE)
        ach.is_achieved = item.checkState() == Qt.Checked

    def _on_lock_all(self) -> None:
        self._set_all_achievements(False)

    def _on_unlock_all(self) -> None:
        self._set_all_achievements(True)

    def _on_invert_all(self) -> None:
        for ach in self.achievements:
            if not ach.is_protected:
                ach.is_achieved = not ach.is_achieved
        self._refresh_achievement_list()

    def _set_all_achievements(self, value: bool) -> None:
        for ach in self.achievements:
            if not ach.is_protected:
                ach.is_achieved = value
        self._refresh_achievement_list()

    # -- Statistics ---------------------------------------------------

    def _load_statistics(self) -> None:
        self.stats = []
        for definition in self.schema.stats:
            if not definition.id:
                continue
            if isinstance(definition, IntegerStatDefinition):
                ok, value = self.client.steam_user_stats.get_stat_int(definition.id)
                if not ok:
                    continue
                self.stats.append(
                    IntStatItem(
                        id=definition.id,
                        display_name=definition.display_name,
                        value=value,
                        original_value=value,
                        increment_only=definition.increment_only,
                        permission=definition.permission,
                    )
                )
            elif isinstance(definition, FloatStatDefinition):
                ok, value = self.client.steam_user_stats.get_stat_float(definition.id)
                if not ok:
                    continue
                self.stats.append(
                    FloatStatItem(
                        id=definition.id,
                        display_name=definition.display_name,
                        value=value,
                        original_value=value,
                        increment_only=definition.increment_only,
                        permission=definition.permission,
                    )
                )
        self._refresh_stats_table()

    def _refresh_stats_table(self) -> None:
        self.stats_table.blockSignals(True)
        self.stats_table.setRowCount(len(self.stats))
        editable = self.enable_stats_editing.isChecked()
        for row, stat in enumerate(self.stats):
            name_item = QTableWidgetItem(stat.display_name)
            name_item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            self.stats_table.setItem(row, 0, name_item)

            value_item = QTableWidgetItem(str(stat.value))
            value_item.setData(STAT_ROLE, stat)
            flags = Qt.ItemIsEnabled | Qt.ItemIsSelectable
            if editable and not stat.is_protected:
                flags |= Qt.ItemIsEditable
            value_item.setFlags(flags)
            self.stats_table.setItem(row, 1, value_item)

            extra_bits = []
            if stat.increment_only:
                extra_bits.append("IncrementOnly")
            if stat.is_protected:
                extra_bits.append("Protected")
            extra_item = QTableWidgetItem(", ".join(extra_bits))
            extra_item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            self.stats_table.setItem(row, 2, extra_item)
        self.stats_table.blockSignals(False)

    def _on_stats_editing_toggled(self) -> None:
        self._refresh_stats_table()

    def _on_stat_item_changed(self, item: QTableWidgetItem) -> None:
        if item.column() != 1:
            return
        stat = item.data(STAT_ROLE)
        if stat is None:
            return
        try:
            if isinstance(stat, IntStatItem):
                stat.set_value(int(item.text()))
            else:
                stat.set_value(float(item.text()))
        except (ValueError, StatIsProtectedError) as e:
            reason = "protected" if isinstance(e, StatIsProtectedError) else "invalid value"
            self.status_label.setText(f"Could not set {stat.id}: {reason}")
            self.stats_table.blockSignals(True)
            item.setText(str(stat.value))
            self.stats_table.blockSignals(False)

    # -- Store ----------------------------------------------------------

    def _on_store(self) -> None:
        changed_achievements = [a for a in self.achievements if a.is_modified]
        changed_stats = [s for s in self.stats if s.is_modified]

        for ach in changed_achievements:
            if not self.client.steam_user_stats.set_achievement(ach.id, ach.is_achieved):
                QMessageBox.critical(
                    self, "Error", f"Failed to set achievement state for {ach.id}, aborting store."
                )
                self.refresh_stats()
                return

        for stat in changed_stats:
            if isinstance(stat, IntStatItem):
                ok = self.client.steam_user_stats.set_stat_int(stat.id, stat.value)
            else:
                ok = self.client.steam_user_stats.set_stat_float(stat.id, stat.value)
            if not ok:
                QMessageBox.critical(
                    self, "Error", f"Failed to set stat value for {stat.id}, aborting store."
                )
                self.refresh_stats()
                return

        if not changed_achievements and not changed_stats:
            self.status_label.setText("Nothing to store.")
            return

        if not self.client.steam_user_stats.store_stats():
            QMessageBox.critical(self, "Error", "StoreStats failed.")
            self.refresh_stats()
            return

        QMessageBox.information(
            self,
            "Stored",
            f"Stored {len(changed_achievements)} achievements and {len(changed_stats)} statistics.",
        )
        self.refresh_stats()

    def closeEvent(self, event) -> None:
        self._timer.stop()
        self.client.close()
        super().closeEvent(event)


def main() -> None:
    sys.path.insert(0, _SRC_DIR)
    if len(sys.argv) != 2 or not sys.argv[1].isdigit():
        print("usage: python -m sam_app.manager <appid>")
        sys.exit(1)
    app_id = int(sys.argv[1])

    app = QApplication(sys.argv)

    client = Client()
    try:
        client.initialize(app_id)
    except ClientInitializeError as e:
        QMessageBox.critical(
            None, "Error", f"Failed to connect to Steam ({e.failure}):\n{e}"
        )
        sys.exit(1)

    window = Manager(client, app_id)
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
