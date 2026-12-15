import os

from PySide6.QtWidgets import (
    QApplication,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QStyle,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from buddy_widget import Buddy
from sprite_loader import load_all_sprites, load_config

# Pets live here so they survive even if the launcher window is destroyed.
_live_pets: list[Buddy] = []


class Launcher(QWidget):
    def __init__(self):
        super().__init__()
        self.pet = None

        self.setWindowTitle("Desktop Buddy — Launcher")
        self.setMinimumWidth(440)

        self._build_ui()
        self._build_tray()

        self.folder_edit.setText("assets/default")
        self._load_folder_config("assets/default")

    # ------------------------------------------------------------------
    # UI
    # ------------------------------------------------------------------

    def _build_ui(self):
        self.folder_edit = QLineEdit()
        browse_btn = QPushButton("Browse…")
        browse_btn.clicked.connect(self._browse)

        folder_row = QHBoxLayout()
        folder_row.addWidget(QLabel("Assets folder"))
        folder_row.addWidget(self.folder_edit, 1)
        folder_row.addWidget(browse_btn)

        self.scale_spin = QDoubleSpinBox()
        self.scale_spin.setRange(0.01, 6.0)
        self.scale_spin.setSingleStep(0.1)
        self.scale_spin.setDecimals(2)

        self.fps_spin = QSpinBox()
        self.fps_spin.setRange(1, 30)

        self.walk_spin = QDoubleSpinBox()
        self.walk_spin.setRange(0.5, 12.0)
        self.walk_spin.setSingleStep(0.5)
        self.walk_spin.setDecimals(1)

        self.gravity_spin = QDoubleSpinBox()
        self.gravity_spin.setRange(0.1, 3.0)
        self.gravity_spin.setSingleStep(0.1)
        self.gravity_spin.setDecimals(2)

        form = QFormLayout()
        form.addRow("Scale (display size ×)", self.scale_spin)
        form.addRow("Animation FPS", self.fps_spin)
        form.addRow("Walk speed", self.walk_spin)
        form.addRow("Gravity", self.gravity_spin)

        settings_box = QGroupBox("Character settings")
        settings_box.setLayout(form)

        self.launch_btn = QPushButton("Launch / Update Pet")
        self.launch_btn.clicked.connect(self._launch)

        self.stop_btn = QPushButton("Stop Pet")
        self.stop_btn.clicked.connect(self._stop)
        self.stop_btn.setEnabled(False)

        self.status = QLabel("")
        self.status.setWordWrap(True)

        layout = QVBoxLayout(self)
        layout.addLayout(folder_row)
        layout.addWidget(settings_box)
        layout.addWidget(self.launch_btn)
        layout.addWidget(self.stop_btn)
        layout.addWidget(self.status)

    def _build_tray(self):
        icon = self.style().standardIcon(QStyle.StandardPixmap.SP_ComputerIcon)
        self.tray = QSystemTrayIcon(icon, self)
        self.tray.setToolTip("Desktop Buddy")

        menu = QMenu()
        open_act = menu.addAction("Open Launcher")
        open_act.triggered.connect(self._show_launcher)
        quit_act = menu.addAction("Quit")
        quit_act.triggered.connect(QApplication.quit)
        self.tray.setContextMenu(menu)

        self.tray.activated.connect(self._on_tray_activated)
        self.tray.show()

    # ------------------------------------------------------------------
    # Behaviour
    # ------------------------------------------------------------------

    def _browse(self):
        start = self.folder_edit.text() or "."
        folder = QFileDialog.getExistingDirectory(
            self, "Select Character Folder", start
        )
        if folder:
            self.folder_edit.setText(folder)
            self._load_folder_config(folder)

    def _load_folder_config(self, folder):
        cfg = load_config(folder)
        self.scale_spin.setValue(float(cfg.get("scale", 1.0)))
        self.fps_spin.setValue(int(cfg.get("fps", 12)))
        self.walk_spin.setValue(float(cfg.get("walk_speed", 2)))
        self.gravity_spin.setValue(float(cfg.get("gravity", 0.5)))

        sprites = load_all_sprites(folder)
        if sprites:
            self.status.setText("Detected: " + ", ".join(sorted(sprites)))
        else:
            self.status.setText(
                "No sprites found — placeholder assets will be generated on launch."
            )

    def _launch(self):
        folder = self.folder_edit.text().strip()
        if not folder or not os.path.isdir(folder):
            QMessageBox.warning(
                self, "Invalid folder", "Please choose a valid character folder."
            )
            return

        overrides = {
            "scale": self.scale_spin.value(),
            "fps": self.fps_spin.value(),
            "walk_speed": self.walk_spin.value(),
            "gravity": self.gravity_spin.value(),
        }

        # Replace any running pet with the freshly configured one.
        self._stop()

        pet = Buddy(character_folder=folder, config_overrides=overrides)
        pet.show()

        _live_pets.append(pet)
        self.pet = pet
        self.stop_btn.setEnabled(True)
        self.status.setText(f"Pet running from: {folder}")

    def _stop(self):
        if self.pet is not None:
            if self.pet in _live_pets:
                _live_pets.remove(self.pet)
            self.pet.close()
            self.pet = None
        self.stop_btn.setEnabled(False)

    def _show_launcher(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def _on_tray_activated(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self._show_launcher()

    # ------------------------------------------------------------------
    # Keeping the pet alive when the launcher closes
    # ------------------------------------------------------------------

    def closeEvent(self, event):
        # If a pet is running, hide the launcher instead of quitting so the
        # pet stays on screen. Reopen later from the tray icon.
        if _live_pets:
            event.ignore()
            self.hide()
            return
        # No pet -> closing the launcher ends the app.
        QApplication.quit()
        super().closeEvent(event)
