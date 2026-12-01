import re
import sys

try:
    import tomllib
    from PyQt6.QtCore import QProcess, QRectF, QSize, Qt, QTimer, pyqtSignal
    from PyQt6.QtGui import QColor, QFont, QIcon, QPainter, QPen, QPixmap
    from PyQt6.QtWidgets import (
        QApplication, QButtonGroup, QCheckBox, QColorDialog, QComboBox, QDialog, QFrame,
        QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QSlider, QSpinBox,
        QVBoxLayout, QWidget,
    )
except ImportError as error:
    sys.exit(f"L’interface requiert Python 3.11+ et PyQt6 (python3-pyqt6). {error}")


MODES = {
    "solid": "Couleur unie",
    "rainbow": "Arc-en-ciel",
    "per-zone": "Par zone",
    "off": "Éteint",
}
ZONE_LABELS = {
    "esc-row": "Échap · F1–F6",
    "number-row": "Chiffres · F7–F12",
    "tab-row": "Tabulation",
    "caps-row": "Verr. maj.",
    "shift-row": "Majuscule",
    "ctrl-row": "Ctrl · Espace",
    "nav-cluster": "Navigation",
    "arrows": "Flèches",
    "numpad-upper": "Pavé haut",
    "numpad-lower": "Pavé bas",
}
OFF = "#000000"
DEFAULT_COLOR = "#b482ff"
FULL_BRIGHTNESS = 100
LAST_LED = 127

# Expected LED numbers by physical row. The diagnostic can correct these positions.
MINITKL_ISO_LEDS = (
    (*range(13), 15, 13, 14, 115),
    (*range(16, 29), 30, 46, 126),
    (*range(32, 45), 61, 62, 104),
    (*range(48, 61), 47, 99),
    (*range(64, 76), 77, 78, 105),
    (80, 81, 82, 85, 89, 90, 92, 93, 94, 110),
)

STYLE = """
QWidget { color: #f0edf8; font-size: 13px; }
QWidget#window, QDialog { background: #101016; }
QFrame#panel { background: #191922; border: 1px solid #2c2a38; border-radius: 17px; }
QFrame#board { background: #121219; border: 1px solid #262432; border-radius: 13px; }
QFrame#line { background: #302d3d; border: none; }
QLabel#title { font-size: 28px; font-weight: 700; }
QLabel#heading { font-size: 19px; font-weight: 700; }
QLabel#muted { color: #b7b2c8; }
QLabel#connection { color: #c8c0d8; background: #21202c; border-radius: 12px;
                    padding: 8px 12px; }
QPushButton, QLineEdit, QComboBox, QSpinBox {
    background: #23222e; border: 1px solid #393648; border-radius: 8px;
    min-height: 34px; padding: 0 11px;
}
QPushButton:hover { background: #302a41; border-color: #786399; }
QPushButton:checked { background: #36294b; border-color: #b895fe; color: #efe5ff; }
QPushButton:focus, QLineEdit:focus, QComboBox:focus, QSpinBox:focus { border-color: #cfb7ff; }
QPushButton:disabled { background: #21202a; border-color: #302d3a; color: #9a93aa; }
QPushButton#apply { min-height: 43px; background: #c4a4ff; border: 1px solid #c4a4ff;
                    color: #211533; font-weight: 700; }
QPushButton#apply:hover { background: #d3baff; }
QPushButton#apply:focus { border: 2px solid #fff3ff; }
QPushButton#apply:disabled { background: #2d2839; border-color: #383044; color: #a49bb4; }
QPushButton#zone { text-align: left; padding: 0 7px; }
QPushButton#swatch { padding: 0; min-height: 0; }
QSlider { min-height: 22px; }
QSlider::groove:horizontal { height: 5px; background: #393648; border-radius: 2px; }
QSlider::sub-page:horizontal { background: #b895fe; border-radius: 2px; }
QSlider::handle:horizontal { background: #c4a4ff; border: 1px solid #c4a4ff;
                             border-radius: 7px; width: 13px; margin: -5px 0; }
QSlider::handle:horizontal:focus { border-color: #fff3ff; }
QSlider::sub-page:horizontal:disabled, QSlider::handle:horizontal:disabled {
    background: #60576f; border-color: #60576f;
}
QCheckBox { spacing: 8px; }
QComboBox QAbstractItemView {
    background: #23222e; selection-background-color: #4a3864; border: 1px solid #393648;
}
"""


def label(text, style=""):
    widget = QLabel(text)
    widget.setTextFormat(Qt.TextFormat.PlainText)
    widget.setObjectName(style)
    return widget


def swatch_icon(color):
    pixmap = QPixmap(12, 12)
    pixmap.fill(QColor(color) if color != OFF else QColor("#444052"))
    return QIcon(pixmap)


class Keyboard(QWidget):
    zone_selected = pyqtSignal(str)
    key_selected = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self.setMinimumHeight(190)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.keys = []
        self.colors = {}
        self.selected = None
        self.selected_key = None
        self.key_assignments = {}
        self.led_hints = {}
        self.led_zones = []
        self.led_labels = None
        self.layout = "standard"
        self.hit_areas = []

    @staticmethod
    def position(rect):
        return f"{rect.x():g}/{rect.y():g}"

    def set_zones(self, zones, layout):
        self.keys = []
        self.led_hints = {}
        self.layout = layout
        if layout in ("minitkl-ansi", "minitkl-iso"):
            self.set_minitkl(layout == "minitkl-iso")
            if layout == "minitkl-iso":
                for y, indices in enumerate(MINITKL_ISO_LEDS):
                    row = sorted((rect.x(), self.position(rect)) for _, rect, _ in self.keys
                                 if rect.y() == y)
                    for (_, position), led in zip(row, indices, strict=True):
                        if led is not None:
                            self.led_hints[position] = led
            self.update()
            return

        def row(zone, x, y, captions):
            for key in captions:
                caption, width = (key, 1) if isinstance(key, str) else key
                self.keys.append((zone, QRectF(x, y, width, 1), caption))
                x += width + 0.13

        row("esc-row", 0, 0, ["Esc"])
        row("esc-row", 1.65, 0, [f"F{i}" for i in range(1, 7)])
        row("number-row", 8.67, 0, [f"F{i}" for i in range(7, 13)])
        row("number-row", 0, 1.42, list("~1234567890-=") + [("⌫", 2)])
        row("tab-row", 0, 2.55, [("Tab", 1.5)] + list("QWERTYUIOP[]") + [("\\", 1.5)])
        row("caps-row", 0, 3.68, [("Caps", 1.75)] + list("ASDFGHJKL;'") + [("Enter", 2.75)])
        row("shift-row", 0, 4.81, [("Shift", 2.25)] + list("ZXCVBNM,./") + [("Shift", 3.25)])
        row("ctrl-row", 0, 5.94, [("Ctrl", 1.25), ("◆", 1.25), ("Alt", 1.25), ("", 6.25),
                                  ("Alt", 1.25), ("◆", 1.25), ("Menu", 1.25), ("Ctrl", 1.25)])
        row("nav-cluster", 17.15, 1.42, ["Ins", "Home", "PgUp"])
        row("nav-cluster", 17.15, 2.55, ["Del", "End", "PgDn"])
        row("arrows", 18.28, 4.81, ["↑"])
        row("arrows", 17.15, 5.94, ["←", "↓", "→"])

        if "numpad-upper" in zones:
            row("numpad-upper", 20.86, 1.42, ["Num", "/", "*", "−"])
            row("numpad-upper", 20.86, 2.55, ["7", "8", "9", "+"])
            row("numpad-upper", 20.86, 3.68, ["4", "5", "6", ""])
            row("numpad-lower", 20.86, 4.81, ["1", "2", "3", "↵"])
            row("numpad-lower", 20.86, 5.94, [("0", 2.13), ".", ""])
        self.update()

    def set_minitkl(self, iso):
        def row(zone, x, y, captions):
            for key in captions:
                caption, width = (key, 1) if isinstance(key, str) else key
                self.keys.append((zone, QRectF(x, y, width - 0.10, 0.90), caption))
                x += width

        row("esc-row", 0, 0, ["Esc"] + [f"F{i}" for i in range(1, 7)])
        row("number-row", 7, 0, [f"F{i}" for i in range(7, 13)])
        row("nav-cluster", 13, 0, ["F13", "Impr.", "Arrêt", "Pause"])
        numbers = "²1234567890°+" if iso else "~1234567890-="
        row("number-row", 0, 1, list(numbers) + [("⌫", 2)])
        row("nav-cluster", 15, 1, ["Ins", "Home"])
        row("tab-row", 0, 2, [("Tab", 1.5)] + list("AZERTYUIOP^$" if iso else "QWERTYUIOP[]"))
        row("nav-cluster", 15, 2, ["Del", "End"])
        row("caps-row", 0, 3, [("Caps", 1.75)] + list("QSDFGHJKLMù" if iso else "ASDFGHJKL;'"))
        row("nav-cluster", 15, 3, ["NZXT", "PgUp"])

        if iso:
            row("caps-row", 12.75, 3, ["*"])
            self.keys.append(("caps-row", QRectF(13.75, 2, 1.15, 1.90), "Enter"))
            shift = [("Shift", 1.25), "<"]
        else:
            row("tab-row", 13.5, 2, [("\\", 1.5)])
            row("caps-row", 12.75, 3, [("Enter", 2.25)])
            shift = [("Shift", 2.25)]

        row("shift-row", 0, 4, shift + list("WXCVBN,;:!" if iso else "ZXCVBNM,./")
            + [("Shift", 2.75)])
        row("arrows", 15, 4, ["↑"])
        row("nav-cluster", 16, 4, ["PgDn"])
        row("ctrl-row", 0, 5, [("Ctrl", 1.25), ("◆", 1.25), ("Alt", 1.25), ("", 6.25),
                               ("Alt Gr" if iso else "Alt", 1.25), ("Fn", 1.25), ("Ctrl", 1.25)])
        row("arrows", 14, 5, ["←", "↓", "→"])

    def effective_zone(self, zone, position, caption):
        assignment = self.key_assignments.get(position)
        if assignment and assignment.get("zone"):
            return assignment["zone"]
        if self.layout != "minitkl-iso" or not self.led_zones:
            return zone
        led = assignment["led"] if assignment else self.led_hints.get(position)
        if led is not None:
            if not assignment and any(saved["led"] == led for saved in self.key_assignments.values()):
                return ""
            return self.led_zones[led]
        return "nav-cluster" if caption in ("F13", "NZXT") else ""

    def key_color(self, zone, position):
        if self.selected_key is not None:
            if position == self.selected_key:
                return "#c4a4ff"
            if zone and zone == self.selected:
                return "#60c7ff"
        if self.key_assignments.get(position, {}).get("off"):
            return OFF
        return self.colors.get(zone, OFF)

    def paintEvent(self, event):
        if not self.keys:
            return

        width = max(rect.right() for _, rect, _ in self.keys)
        height = max(rect.bottom() for _, rect, _ in self.keys)
        scale = min((self.width() - 38) / width, (self.height() - 42) / height)
        x = (self.width() - scale * width) / 2
        y = (self.height() - scale * height) / 2
        self.hit_areas = []

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        font = QFont(self.font())
        font.setPixelSize(max(8, round(scale * 0.31)))
        painter.setFont(font)
        for zone, rect, caption in self.keys:
            position = self.position(rect)
            zone = self.effective_zone(zone, position, caption)
            area = QRectF(x + rect.x() * scale, y + rect.y() * scale,
                          rect.width() * scale, rect.height() * scale)
            self.hit_areas.append((area, zone))
            color = QColor(self.key_color(zone, position))
            selected = zone == self.selected or position == self.selected_key
            fill = color_for_key(color, 0.21 if selected else 0.13)
            border = color_for_key(color, 0.86 if selected else 0.39)
            if position == self.selected_key:
                border = color
            painter.setBrush(fill)
            painter.setPen(QPen(border, 1.5 if selected else 1))
            painter.drawRoundedRect(area, 4, 4)
            if color != QColor(OFF):
                painter.setPen(QPen(color_for_key(color, 0.75), 1.25))
                line = QRectF(area.x() + 4, area.bottom() - 3, area.width() - 8, 1)
                painter.drawLine(line.topLeft(), line.topRight())
            painter.setPen(QColor("#e2dcea") if color != QColor(OFF) else QColor("#b7b2c8"))
            legend = caption if self.led_labels is None else self.led_labels.get(position, "?")
            painter.drawText(area, Qt.AlignmentFlag.AlignCenter, legend)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            for index, (rect, zone) in enumerate(self.hit_areas):
                if rect.contains(event.position()):
                    self.key_selected.emit(self.position(self.keys[index][1]))
                    self.zone_selected.emit(zone)
                    return
        super().mouseReleaseEvent(event)


def color_for_key(color, strength):
    base = (43, 40, 56) if color == QColor(OFF) else (31, 29, 42)
    return QColor(*(round(a + (b - a) * strength) for a, b in zip(base, color.getRgb()[:3])))


class LightingWindow(QWidget):
    def __init__(self, binary):
        super().__init__()
        self.setObjectName("window")
        self.setWindowTitle("NZXT Lightctl")
        self.setMinimumSize(900, 640)
        self.resize(1100, 700)

        self.binary = binary
        self.zones = {}
        self.zone_buttons = {}
        self.mode = "solid"
        self.solid = DEFAULT_COLOR
        self.zone_colors = None
        self.saved = None
        self.brightness_supported = None
        self.brightness_level = None
        self.brightness_pending = False
        self.pid = None
        self.layout = "standard"
        self.mapping = {}
        self.mapping_error = None
        self.can_apply = False
        self.finished = None
        self.process = QProcess(self)
        self.process.finished.connect(self.process_finished)
        self.process.errorOccurred.connect(self.process_error)

        root = QVBoxLayout(self)
        root.setContentsMargins(26, 22, 26, 20)
        root.setSpacing(16)
        header = QHBoxLayout()
        heading = QVBoxLayout()
        heading.setSpacing(2)
        heading.addWidget(label("NZXT Lightctl", "title"))
        heading.addWidget(label("Éclairage du clavier", "muted"))
        header.addLayout(heading)
        header.addStretch()
        self.connection = label("Recherche du clavier…", "connection")
        header.addWidget(self.connection, alignment=Qt.AlignmentFlag.AlignVCenter)
        self.refresh_button = QPushButton("Actualiser")
        self.refresh_button.clicked.connect(self.refresh)
        header.addWidget(self.refresh_button)
        self.diagnostic_button = QPushButton("Diagnostic LED…")
        self.diagnostic_button.clicked.connect(self.open_diagnostic)
        header.addWidget(self.diagnostic_button)
        root.addLayout(header)

        workbench = QHBoxLayout()
        workbench.setSpacing(16)
        root.addLayout(workbench, 1)

        preview, preview_layout = self.panel()
        preview_layout.addWidget(label("Schéma des zones", "heading"))
        self.device_details = label("Détection en cours…", "muted")
        preview_layout.addWidget(self.device_details)
        board = QFrame(objectName="board")
        board_layout = QVBoxLayout(board)
        board_layout.setContentsMargins(0, 0, 0, 0)
        self.keyboard = Keyboard()
        self.keyboard.zone_selected.connect(self.select_zone)
        board_layout.addWidget(self.keyboard)
        preview_layout.addWidget(board, 1)
        preview_layout.addWidget(label("Sélectionnez une zone pour modifier sa couleur.", "muted"))
        self.legend = QGridLayout()
        self.legend.setSpacing(6)
        preview_layout.addLayout(self.legend)
        workbench.addWidget(preview, 1)

        controls, control_layout = self.panel()
        controls.setFixedWidth(310)
        control_layout.addWidget(label("Éclairage", "heading"))
        modes = QGridLayout()
        modes.setSpacing(7)
        self.mode_buttons = {}
        group = QButtonGroup(self)
        for index, (mode, name) in enumerate(MODES.items()):
            button = QPushButton(name, checkable=True)
            button.clicked.connect(lambda checked, mode=mode: self.change_mode(mode))
            group.addButton(button)
            self.mode_buttons[mode] = button
            modes.addWidget(button, index // 2, index % 2)
        control_layout.addLayout(modes)

        brightness_row = QHBoxLayout()
        brightness_label = label("Luminosité", "muted")
        self.brightness_slider = QSlider(Qt.Orientation.Horizontal)
        self.brightness_slider.setAccessibleName(brightness_label.text())
        self.brightness_slider.setRange(0, FULL_BRIGHTNESS)
        self.brightness_slider.setValue(FULL_BRIGHTNESS)
        self.brightness_value = label(f"{FULL_BRIGHTNESS} %")
        self.brightness_value.setMinimumWidth(self.brightness_value.sizeHint().width())
        self.brightness_value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.brightness_slider.valueChanged.connect(self.update_brightness)
        brightness_row.addWidget(brightness_label)
        brightness_row.addWidget(self.brightness_slider, 1)
        brightness_row.addWidget(self.brightness_value)
        control_layout.addLayout(brightness_row)

        self.editor = QWidget()
        editor = QVBoxLayout(self.editor)
        editor.setContentsMargins(0, 0, 0, 0)
        editor.setSpacing(7)
        self.zone_picker = QComboBox()
        self.zone_picker.setAccessibleName("Zone à modifier")
        self.zone_picker.currentIndexChanged.connect(self.sync)
        editor.addWidget(self.zone_picker)
        editor.addWidget(label("Couleur", "muted"))
        color_row = QHBoxLayout()
        self.color_entry = QLineEdit()
        self.color_entry.setAccessibleName("Couleur hexadécimale")
        self.color_entry.setPlaceholderText("#RRGGBB")
        self.color_entry.setMaxLength(7)
        self.color_entry.textEdited.connect(self.edit_color)
        self.color_entry.editingFinished.connect(self.normalize_color_entry)
        color_row.addWidget(self.color_entry)
        self.color_button = QPushButton("Choisir…")
        self.color_button.clicked.connect(self.choose_color)
        color_row.addWidget(self.color_button)
        editor.addLayout(color_row)
        self.palette = QGridLayout()
        self.palette.setSpacing(6)
        editor.addLayout(self.palette)
        self.zone_off_button = QPushButton("Éteindre la zone")
        self.zone_off_button.setIcon(swatch_icon(OFF))
        self.zone_off_button.clicked.connect(lambda: self.set_color(OFF))
        editor.addWidget(self.zone_off_button)
        control_layout.addWidget(self.editor)

        self.mode_hint = label("", "muted")
        self.mode_hint.setWordWrap(True)
        control_layout.addWidget(self.mode_hint)
        control_layout.addStretch()

        divider = QFrame(objectName="line")
        divider.setFixedHeight(1)
        control_layout.addWidget(divider)
        self.remember = QCheckBox("Mémoriser ce réglage")
        self.remember.setToolTip("Le service peut réappliquer ce réglage au branchement.")
        control_layout.addWidget(self.remember)
        self.apply_button = QPushButton("Appliquer au clavier", objectName="apply")
        self.apply_button.clicked.connect(self.apply_lighting)
        control_layout.addWidget(self.apply_button)
        self.restore_button = QPushButton("Charger le réglage enregistré")
        self.restore_button.clicked.connect(self.restore)
        control_layout.addWidget(self.restore_button)
        workbench.addWidget(controls)

        self.feedback = label("Recherche d’un clavier NZXT Function…", "muted")
        self.feedback.setWordWrap(True)
        self.feedback.setMinimumHeight(22)
        self.feedback.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        root.addWidget(self.feedback)
        self.sync()
        QTimer.singleShot(0, self.refresh)

    def panel(self):
        frame = QFrame(objectName="panel")
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(17, 16, 17, 16)
        layout.setSpacing(11)
        return frame, layout

    def refresh(self):
        self.run(["gui", "--state"], self.receive_state)

    def closeEvent(self, event):
        if self.finished is not None:
            event.ignore()
        else:
            super().closeEvent(event)

    def run(self, args, finished):
        if self.finished is not None:
            return
        self.finished = finished
        self.sync_actions()
        self.process.start(self.binary, args)

    def process_finished(self, exit_code, exit_status):
        stdout = bytes(self.process.readAllStandardOutput()).decode("utf-8", errors="replace")
        stderr = bytes(self.process.readAllStandardError()).decode("utf-8", errors="replace").strip()
        self.complete(exit_status == QProcess.ExitStatus.NormalExit and exit_code == 0,
                      stdout, stderr or "La commande a échoué.")

    def process_error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self.complete(False, "", self.process.errorString())

    def complete(self, success, stdout, stderr):
        finished, self.finished = self.finished, None
        if finished is not None:
            finished(success, stdout, stderr)
        self.sync_actions()

    def receive_state(self, success, stdout, stderr):
        if success:
            try:
                state = tomllib.loads(stdout)
            except ValueError as error:
                success, stderr = False, str(error)
        if not success:
            self.can_apply = False
            self.connection.setText("Détection indisponible")
            self.feedback.setText(stderr)
            return

        first_load = not self.zones
        device = state.get("device")
        device_error = state.get("device_error")
        self.can_apply = device is not None and device_error is None
        self.connection.setText(
            "●  Clavier connecté" if self.can_apply
            else "○  Accès au clavier indisponible" if device_error
            else "○  Clavier non détecté"
        )
        self.connection.setToolTip(device_error or "")
        self.zones = {zone["name"]: zone["color"] for zone in state["zones"]}
        self.device_details.setText(f"{device or 'Aperçu hors connexion'}  ·  {len(self.zones)} zones")
        self.pid = state.get("pid")
        self.brightness_supported = state.get("brightness_supported")
        self.brightness_slider.setEnabled(self.brightness_supported is not False)
        self.brightness_slider.setToolTip("Disponible sur le NZXT Function MiniTKL."
                                          if self.brightness_supported is False else "")
        self.layout = state["layout"]
        self.mapping = state["mapping"]["keys"]
        self.mapping_error = state.get("mapping_error")
        self.keyboard.led_zones = state["led_zones"]
        self.keyboard.set_zones(self.zones, self.layout)
        self.rebuild_zones(self.layout)
        if first_load:
            self.build_palette(state["palette"])
        saved = state.get("saved")
        self.saved = (saved["mode"], dict(zip(self.zones, saved["colors"])),
                      saved.get("brightness")) if saved else None
        if first_load and self.saved:
            self.load_saved()
        else:
            self.sync()
        self.feedback.setText(
            device_error
            or self.mapping_error
            or (f"Réglage enregistré illisible. {state['config_error']}" if "config_error" in state
                else "Branchez un clavier NZXT Function puis cliquez sur Actualiser." if not device
                else "Réglage enregistré disponible." if self.saved else "Aucun réglage enregistré.")
        )

    def rebuild_zones(self, layout):
        selected = self.zone_picker.currentData()
        self.zone_picker.blockSignals(True)
        self.zone_picker.clear()
        for button in self.zone_buttons.values():
            self.legend.removeWidget(button)
            button.deleteLater()
        self.zone_buttons.clear()
        minitkl = layout in ("minitkl-ansi", "minitkl-iso")
        for index, zone in enumerate(self.zones):
            name = ZONE_LABELS.get(zone, zone)
            if layout == "minitkl-iso" and index < 6:
                name = f"Zone {index + 1}"
            picker_name = f"{name} · F13 · NZXT" if minitkl and zone == "nav-cluster" else name
            self.zone_picker.addItem(picker_name, zone)
            button = QPushButton(name, checkable=True, objectName="zone")
            if picker_name != name:
                button.setToolTip(picker_name)
                button.setAccessibleName(picker_name)
            button.clicked.connect(lambda checked, zone=zone: self.select_zone(zone))
            self.legend.addWidget(button, index // 4, index % 4)
            self.zone_buttons[zone] = button
        self.zone_picker.setCurrentIndex(max(0, self.zone_picker.findData(selected)))
        self.zone_picker.blockSignals(False)

    def build_palette(self, colors):
        for index, swatch in enumerate(colors):
            color = swatch["color"]
            button = QPushButton(objectName="swatch")
            button.setFixedSize(QSize(26, 23))
            button.setAccessibleName(f"Couleur {swatch['name']} {color}")
            button.setToolTip(color.upper())
            button.setStyleSheet(f"QPushButton {{ background: {color}; }}")
            button.clicked.connect(lambda checked, color=color: self.set_color(color))
            self.palette.addWidget(button, index // 8, index % 8)

    def colors(self):
        if self.mode == "rainbow":
            return self.zones
        if self.mode == "per-zone":
            return {zone: self.zone_colors.get(zone, self.solid) for zone in self.zones}
        return dict.fromkeys(self.zones, self.solid if self.mode == "solid" else OFF)

    def change_mode(self, mode):
        if mode == "per-zone" and self.mode != "per-zone":
            self.zone_colors = self.colors().copy()
        self.mode = mode
        self.sync()

    def select_zone(self, zone):
        index = self.zone_picker.findData(zone)
        if index != -1:
            self.zone_picker.setCurrentIndex(index)
            self.change_mode("per-zone")
        elif self.can_apply:
            self.feedback.setText("Identifiez cette touche dans Diagnostic LED.")

    def current_color(self):
        if self.mode == "per-zone" and self.zone_colors is not None:
            return self.zone_colors.get(self.zone_picker.currentData(), self.solid)
        return self.solid

    def set_color(self, color):
        self.color_entry.setText(color.upper())
        self.edit_color(color)

    def choose_color(self):
        color = QColorDialog.getColor(QColor(self.current_color()), self, "Choisir une couleur")
        if color.isValid():
            self.set_color(color.name())

    def valid_color(self, text):
        return re.fullmatch(r"#?[0-9a-fA-F]{6}", text) is not None

    def edit_color(self, text):
        if self.valid_color(text):
            color = "#" + text.lstrip("#").lower()
            if self.mode == "per-zone":
                self.zone_colors[self.zone_picker.currentData()] = color
            else:
                self.solid = color
        self.sync_preview()
        self.sync_actions()

    def normalize_color_entry(self):
        if self.valid_color(self.color_entry.text()):
            self.color_entry.setText(self.current_color().upper())

    def update_brightness(self, level):
        self.brightness_level = level
        self.brightness_pending = True
        self.brightness_value.setText(f"{level} %")
        self.sync_preview()

    def sync(self):
        self.mode_buttons[self.mode].setChecked(True)
        editable = self.mode in ("solid", "per-zone")
        self.editor.setVisible(editable)
        self.zone_picker.setVisible(self.mode == "per-zone")
        self.zone_off_button.setVisible(self.mode == "per-zone")
        self.color_entry.setText(self.current_color().upper())
        self.sync_preview()
        self.sync_actions()

    def sync_preview(self):
        colors = self.colors()
        selected = self.zone_picker.currentData() if self.mode == "per-zone" else None
        level = self.brightness_slider.value()
        if self.brightness_supported is False or level == FULL_BRIGHTNESS:
            self.keyboard.colors = colors
        else:
            scale = level / FULL_BRIGHTNESS
            self.keyboard.colors = {
                zone: QColor.fromRgb(*(round(channel * scale)
                                       for channel in QColor(color).getRgb()[:3])).name()
                for zone, color in colors.items()
            }
        self.keyboard.key_assignments = self.mapping
        self.keyboard.selected = selected
        self.keyboard.update()
        for zone, button in self.zone_buttons.items():
            button.setIcon(swatch_icon(colors[zone]))
            button.setChecked(zone == selected)
        self.color_button.setIcon(swatch_icon(self.current_color()))

    def sync_actions(self):
        idle = self.finished is None
        editing = self.mode in ("solid", "per-zone")
        invalid = editing and not self.valid_color(self.color_entry.text())
        hint = "Saisissez une couleur hexadécimale à six chiffres." if invalid else {
            "rainbow": "Le dégradé suit l’ordre des zones du clavier.",
            "off": "Toutes les zones seront éteintes après application.",
        }.get(self.mode, "")
        self.mode_hint.setText(hint)
        self.mode_hint.setVisible(bool(hint))
        self.refresh_button.setEnabled(idle)
        self.diagnostic_button.setEnabled(idle and self.can_apply)
        self.restore_button.setEnabled(idle and self.saved is not None)
        self.apply_button.setEnabled(idle and self.can_apply and not invalid and not self.mapping_error)

    def load_saved(self):
        self.mode, colors, self.brightness_level = self.saved
        self.zone_colors = colors.copy() if self.mode == "per-zone" else None
        self.solid = next(iter(colors.values())) if self.mode == "solid" else DEFAULT_COLOR
        level = FULL_BRIGHTNESS if self.brightness_level is None else self.brightness_level
        self.brightness_slider.blockSignals(True)
        self.brightness_slider.setValue(level)
        self.brightness_slider.blockSignals(False)
        self.brightness_value.setText(f"{level} %")
        self.sync()

    def restore(self):
        self.load_saved()
        self.brightness_pending = self.brightness_level is not None
        self.feedback.setText("Réglage enregistré chargé dans l’aperçu.")

    def apply_lighting(self):
        self.send_lighting(self.remember.isChecked(), self.brightness_pending)

    def send_lighting(self, remember, apply_brightness=False):
        colors = self.colors()
        mode = self.mode
        brightness = self.brightness_level if self.brightness_supported else None
        send_brightness = apply_brightness and brightness is not None
        match mode:
            case "solid":
                args = ["set", "--color", self.solid]
            case "rainbow":
                args = ["set", "--rainbow"]
            case "per-zone":
                args = ["set"]
                for zone, color in colors.items():
                    args.extend(["--zone", zone, color])
            case "off":
                args = ["off"]
        if send_brightness:
            args.extend(["--brightness", str(brightness)])
        elif remember and brightness is not None:
            args.extend(["--save-brightness", str(brightness)])
        if remember:
            args.append("--save")

        def applied(success, stdout, stderr):
            if success:
                if send_brightness and self.brightness_level == brightness:
                    self.brightness_pending = False
                if remember:
                    self.saved = (mode, colors.copy(), brightness)
                self.feedback.setText("Réglage appliqué et enregistré." if remember
                                      else "Réglage appliqué au clavier.")
            else:
                self.feedback.setText(stderr)

        self.feedback.setText("Application au clavier…")
        self.run(args, applied)

    def open_diagnostic(self):
        dialog = LedDiagnostic(self)
        dialog.exec()
        if dialog.restore_on_close:
            self.send_lighting(False)
        dialog.deleteLater()


class LedDiagnostic(QDialog):
    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.bindings = window.mapping
        self.restore_on_close = False
        self.color = "#ff0000"
        self.setWindowTitle("Diagnostic LED et mappage")
        self.resize(1050, 545)

        root = QVBoxLayout(self)
        root.setContentsMargins(21, 19, 21, 18)
        root.setSpacing(12)
        header = QHBoxLayout()
        header.addWidget(label("Diagnostic LED et mappage", "heading"), 1)
        self.led_ids_checkbox = QCheckBox("Afficher les numéros LED")
        self.led_ids_checkbox.setToolTip("Le signe ? indique une touche encore à identifier.")
        self.led_ids_checkbox.toggled.connect(self.update_key_labels)
        header.addWidget(self.led_ids_checkbox)
        root.addLayout(header)
        instructions = label(
            "Choisissez une touche, puis testez un numéro de LED. Quand la bonne touche "
            "s’allume, choisissez sa zone et enregistrez l’affectation.", "muted"
        )
        instructions.setWordWrap(True)
        root.addWidget(instructions)
        columns = QHBoxLayout()
        columns.setSpacing(14)
        root.addLayout(columns, 1)

        board = QFrame(objectName="board")
        board_layout = QVBoxLayout(board)
        board_layout.setContentsMargins(0, 0, 0, 0)
        self.keyboard = Keyboard()
        self.keyboard.led_zones = window.keyboard.led_zones
        self.keyboard.key_assignments = self.bindings
        self.keyboard.set_zones(window.zones, window.layout)
        self.keyboard.key_selected.connect(self.select_key)
        board_layout.addWidget(self.keyboard)
        columns.addWidget(board, 1)

        panel, controls = window.panel()
        panel.setFixedWidth(310)
        columns.addWidget(panel)
        controls.addWidget(label("Touche à identifier"))
        self.key = QComboBox()
        self.key.setAccessibleName("Touche à identifier")
        labels = [caption for _, _, caption in self.keyboard.keys]
        self.keys = {}
        for zone, rect, caption in sorted(self.keyboard.keys, key=lambda key: (key[1].y(), key[1].x())):
            position = self.keyboard.position(rect)
            name = caption or ("Espace" if rect.width() > 5 else "Touche")
            if labels.count(caption) > 1:
                name = f"{name} · rangée {rect.y():.0f}, position {rect.x():g}"
            self.key.addItem(name, position)
            self.keys[position] = (zone, caption)
        controls.addWidget(self.key)

        controls.addWidget(label("Numéro de LED"))
        test_options = QHBoxLayout()
        self.led = QSpinBox()
        self.led.setAccessibleName("Numéro de LED à tester")
        self.led.setRange(0, LAST_LED)
        test_options.addWidget(self.led, 1)
        self.color_button = QPushButton("Couleur…")
        self.color_button.setIcon(swatch_icon(self.color))
        self.color_button.clicked.connect(self.choose_color)
        test_options.addWidget(self.color_button)
        controls.addLayout(test_options)

        self.test_button = QPushButton("Tester la LED", objectName="apply")
        self.test_button.clicked.connect(lambda: self.test_led())
        controls.addWidget(self.test_button)
        steps = QHBoxLayout()
        self.previous_button = QPushButton("Tester −1")
        self.previous_button.clicked.connect(lambda: self.test_led(-1))
        steps.addWidget(self.previous_button)
        self.next_button = QPushButton("Tester +1")
        self.next_button.clicked.connect(lambda: self.test_led(1))
        steps.addWidget(self.next_button)
        controls.addLayout(steps)

        controls.addWidget(label("Zone de destination"))
        self.zone = QComboBox()
        self.zone.setAccessibleName("Zone de destination")
        self.zone.setPlaceholderText("Choisir une zone")
        for index in range(window.zone_picker.count()):
            self.zone.addItem(window.zone_picker.itemText(index), window.zone_picker.itemData(index))
        controls.addWidget(self.zone)
        mapping_actions = QHBoxLayout()
        self.save_button = QPushButton("Enregistrer l’affectation")
        self.save_button.clicked.connect(self.save_assignment)
        mapping_actions.addWidget(self.save_button, 1)
        self.swap_button = QPushButton("Échanger")
        self.swap_button.setAccessibleName("Échanger les identifiants LED")
        self.swap_button.clicked.connect(self.swap_assignments)
        mapping_actions.addWidget(self.swap_button)
        controls.addLayout(mapping_actions)
        self.key_power_button = QPushButton()
        self.key_power_button.clicked.connect(self.toggle_key_power)
        controls.addWidget(self.key_power_button)
        self.reset_button = QPushButton("Rétablir l’affectation d’origine")
        self.reset_button.clicked.connect(self.reset_assignment)
        controls.addWidget(self.reset_button)

        footer = QHBoxLayout()
        self.status = label("", "muted")
        self.status.setWordWrap(True)
        footer.addWidget(self.status, 1)
        close = QPushButton("Fermer")
        close.clicked.connect(self.accept)
        footer.addWidget(close)
        root.addLayout(footer)

        self.key.currentIndexChanged.connect(self.update_selection)
        self.led.valueChanged.connect(self.update_actions)
        self.zone.currentIndexChanged.connect(self.update_actions)
        if window.pid == 0x2108:
            self.select_key("14/5")
        self.update_selection()

    def select_key(self, position):
        index = self.key.findData(position)
        if index != -1:
            self.key.setCurrentIndex(index)

    def position_for_led(self, led):
        for position, binding in self.bindings.items():
            if binding["led"] == led:
                return position
        return next((position for position, hint in self.keyboard.led_hints.items()
                     if hint == led and position not in self.bindings), None)

    def led_for_position(self, position):
        binding = self.bindings.get(position)
        if binding:
            return binding["led"]
        hint = self.keyboard.led_hints.get(position)
        if hint is not None and self.position_for_led(hint) == position:
            return hint
        return None

    def update_key_labels(self):
        labels = None
        if self.led_ids_checkbox.isChecked():
            labels = {position: str(led) for position in self.keys
                      if (led := self.led_for_position(position)) is not None}
        self.keyboard.led_labels = labels
        self.keyboard.update()

    def swap_pair(self):
        position = self.key.currentData()
        led = self.led_for_position(position)
        other_led = self.led.value()
        if led is None or led == other_led:
            return None
        other_position = self.position_for_led(other_led)
        if other_position in self.keys and other_position != position:
            return (position, led), (other_position, other_led)
        return None

    def update_selection(self):
        position = self.key.currentData()
        assignment = self.bindings.get(position)
        if assignment:
            self.led.setValue(assignment["led"])
            state = "éteinte" if assignment.get("off") else "associée"
            self.status.setText(f"LED {assignment['led']} {state}.")
        else:
            hint = self.led_for_position(position)
            if hint is not None:
                self.led.setValue(hint)
            self.status.setText(f"LED proposée {hint}. Vérifiez la touche qui s’allume."
                                if hint is not None else "Parcourez les numéros pour trouver la LED.")
        zone, caption = self.keys[position]
        effective_zone = self.keyboard.effective_zone(zone, position, caption)
        self.zone.setCurrentIndex(self.zone.findData(effective_zone))
        self.keyboard.selected = effective_zone or None
        self.keyboard.selected_key = position
        self.keyboard.update()
        self.update_actions()

    def update_actions(self):
        number = self.led.value()
        self.previous_button.setEnabled(number > 0)
        self.next_button.setEnabled(number < LAST_LED)
        self.save_button.setEnabled(self.zone.currentData() is not None)
        pair = self.swap_pair()
        self.swap_button.setEnabled(pair is not None)
        if pair:
            other_position = pair[1][0]
            name = self.key.itemText(self.key.findData(other_position))
            self.swap_button.setToolTip(f"Échanger les identifiants avec {name}.")
        else:
            self.swap_button.setToolTip("Saisissez le numéro LED d’une autre touche identifiée.")
        assignment = self.bindings.get(self.key.currentData(), {})
        self.key_power_button.setText("Rallumer cette touche" if assignment.get("off")
                                      else "Éteindre cette touche")
        self.reset_button.setEnabled(bool(assignment))

    def choose_color(self):
        color = QColorDialog.getColor(QColor(self.color), self, "Couleur de test")
        if color.isValid():
            self.color = color.name()
            self.color_button.setIcon(swatch_icon(self.color))

    def test_led(self, step=0):
        number = self.led.value() + step
        self.led.setValue(number)
        self.restore_on_close = True
        self.run(["gui-led", "--pid", str(self.window.pid), "--led", str(number), "--color", self.color],
                 f"LED {number} testée. L’éclairage de l’aperçu reviendra à la fermeture.")

    def save_assignment(self):
        assignment = {"led": self.led.value(), "zone": self.zone.currentData()}
        if self.bindings.get(self.key.currentData(), {}).get("off"):
            assignment["off"] = True
        self.change_assignment(assignment)

    def swap_assignments(self):
        pair = self.swap_pair()
        if pair is None:
            return
        (position, led), (other_position, other_led) = pair
        args = ["gui-swap", "--pid", str(self.window.pid), "--key", position, "--led", str(led),
                "--other-key", other_position, "--other-led", str(other_led)]

        def update(output):
            try:
                bindings = tomllib.loads(output)["keys"]
            except (ValueError, KeyError):
                return "Mappage enregistré. Fermez le diagnostic et cliquez sur Actualiser."
            self.bindings.clear()
            self.bindings.update(bindings)
            self.refresh_after_mapping_change()

        self.run(args, f"Identifiants LED {led} et {other_led} échangés.", update)

    def toggle_key_power(self):
        saved = self.bindings.get(self.key.currentData(), {})
        if saved.get("off"):
            active = {name: value for name, value in saved.items() if name != "off"}
            self.change_assignment(active, "La touche reprend la couleur de sa zone à la fermeture.")
        else:
            muted = {"led": saved.get("led", self.led.value()), "off": True}
            if saved.get("zone"):
                muted["zone"] = saved["zone"]
            self.change_assignment(muted, "La touche sera éteinte à la fermeture.")

    def reset_assignment(self):
        self.change_assignment(None)

    def change_assignment(self, assignment, status=None):
        position = self.key.currentData()
        args = ["gui-map", "--pid", str(self.window.pid), "--key", position]
        if assignment:
            args.extend(["--led", str(assignment["led"])])
            if assignment.get("zone"):
                args.extend(["--zone", assignment["zone"]])
            if assignment.get("off"):
                args.append("--off")

        def update(_output):
            if assignment:
                self.bindings[position] = assignment
            else:
                self.bindings.pop(position, None)
            self.refresh_after_mapping_change()

        if status is None:
            status = "Affectation enregistrée." if assignment else "Affectation d’origine rétablie."
        self.run(args, status, update)

    def refresh_after_mapping_change(self):
        self.restore_on_close = True
        self.window.sync_preview()
        self.update_selection()
        self.update_key_labels()

    def run(self, args, status, update=None):
        self.setEnabled(False)

        def completed(success, stdout, stderr):
            self.setEnabled(True)
            message = (update(stdout) or status) if success and update else status
            self.status.setText(message if success else stderr)

        self.window.run(args, completed)

    def done(self, result):
        if self.window.finished is None:
            super().done(result)


def main():
    app = QApplication(["nzxt-lightctl"])
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)
    window = LightingWindow(sys.argv[1])
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
