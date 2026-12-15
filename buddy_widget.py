import math
import random
import typing

from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtGui import QAction, QColor, QCursor, QPainter, QPixmap, QTransform
from PySide6.QtWidgets import QApplication, QFileDialog, QMenu, QWidget

from sprite_loader import generate_fallback_assets, load_all_sprites, load_config


class Buddy(QWidget):
    """Frameless, translucent desktop pet with a physics-driven state machine."""

    # FSM states
    IDLE = "IDLE"
    WALK = "WALK"
    JUMP = "JUMP"
    DRAGGED = "DRAGGED"
    EMOTE = "EMOTE"

    EMOTES = ("happy", "cheerful", "angry", "annoyed")

    DEFAULTS: typing.ClassVar = {
        "scale": 1.0,
        "fps": 12,
        "walk_speed": 2,
        "gravity": 0.5,
    }

    def __init__(
        self,
        character_folder: str = "assets/default",
        config_overrides: dict | None = None,
    ):
        super().__init__()

        # ---- Window: frameless, always-on-top, no taskbar entry ----
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setMouseTracking(True)
        self.setCursor(QCursor(Qt.CursorShape.OpenHandCursor))

        self.character_folder = character_folder
        self.sprites = {}
        self.config = dict(self.DEFAULTS)
        self._overrides = dict(config_overrides or {})

        self._load_character(
            character_folder, generate_if_empty=True, overrides=self._overrides
        )

        # ---- Runtime / physics state ----
        self.state = self.IDLE
        self.previous_state = self.IDLE
        self.animation_name = "idle"  # which strip to draw
        self.frame_index = 0
        self.vx = 0.0  # horizontal velocity (px per frame)
        self.vy = 0.0  # vertical velocity (px per frame)
        self.walk_direction = 1  # 1 = right, -1 = left
        self.stay_on_ground = False  # free roam by default -> wanders on both axes
        self.rest_y = 0  # height the pet settles to
        self.landing_y = 0  # target height of the hop in progress
        self.land_state = self.IDLE  # state to resume once the hop lands
        self.stop_at_target = False  # True when hopping up onto a higher step

        # Drag tracking
        self.dragging = False
        self.drag_offset = QPoint()
        self.drag_distance = 0.0
        self.is_shaken = False

        # Emote bookkeeping (milliseconds remaining)
        self.emote_remaining_ms = 0.0

        # Randomized autonomous-behavior countdown (milliseconds)
        self.behavior_countdown_ms = self._random_behavior_delay()

        # ---- Screen geometry ----
        self._refresh_screen_geometry()

        # ---- Timers ----
        # Physics / movement loop ~60 FPS.
        self.physics_timer = QTimer(self)
        self.physics_timer.timeout.connect(self._physics_tick)
        self.physics_timer.start(16)

        # Sprite frame animation loop (10-15 FPS, from config).
        self.animation_timer = QTimer(self)
        self.animation_timer.timeout.connect(self._animation_tick)
        self.animation_timer.start(self._frame_interval_ms())

        # Place pet on the ground and show it.
        self.rest_y = self.ground_y
        self.move(self.min_x + 60, self.ground_y)
        self.show()

    # ==================================================================
    # Asset / config loading
    # ==================================================================

    def _load_character(
        self,
        folder: str,
        generate_if_empty: bool = False,
        overrides: dict | None = None,
    ):
        self.character_folder = folder
        self.sprites = load_all_sprites(folder)

        if not self.sprites and generate_if_empty:
            generate_fallback_assets(folder)
            self.sprites = load_all_sprites(folder)

        # If still missing idle, synthesize an in-memory placeholder so the
        # app never crashes on a broken/empty custom folder.
        if "idle" not in self.sprites:
            self.sprites["idle"] = self._make_emergency_sprite()

        self.config = load_config(folder)
        for key, value in self.DEFAULTS.items():
            self.config.setdefault(key, value)
        # In-memory overrides (from the launcher) win over config.json.
        if overrides:
            for key in self.DEFAULTS:
                if key in overrides:
                    self.config[key] = overrides[key]

        # Derive sprite frame size from the idle strip.
        idle = self.sprites["idle"]
        self.sprite_width = idle["frame_width"]
        self.sprite_height = idle["frame_height"]

        scale = float(self.config.get("scale", 1.0)) or 1.0
        self.widget_width = max(1, (round(self.sprite_width * scale)))
        self.widget_height = max(1, (round(self.sprite_height * scale)))
        self.resize(self.widget_width, self.widget_height)

    def _make_emergency_sprite(self) -> dict:
        pm = QPixmap(64, 64)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing, False)
        p.fillRect(16, 16, 32, 32, QColor(90, 160, 255))
        p.end()
        return {
            "name": "idle",
            "frame_count": 1,
            "frame_width": 64,
            "frame_height": 64,
            "frames": [pm],
        }

    def reload_assets(self):
        """Reload sprite sheets + config from the current folder."""
        self._load_character(
            self.character_folder, generate_if_empty=True, overrides=self._overrides
        )
        self._refresh_screen_geometry()
        self._change_state(self.IDLE)

    def switch_character_folder(self):
        """Prompt the user to pick a new character folder and load it."""
        folder = QFileDialog.getExistingDirectory(
            self, "Select Character Folder", self.character_folder
        )
        if not folder:
            return
        self._load_character(folder, generate_if_empty=True, overrides=self._overrides)
        self._refresh_screen_geometry()
        self._change_state(self.IDLE)
        self.move(self.min_x + 60, self.ground_y)

    # ==================================================================
    # Geometry helpers
    # ==================================================================

    def _refresh_screen_geometry(self):
        geo = QApplication.primaryScreen().availableGeometry()
        self.min_x = geo.left()
        self.max_x = geo.right() - self.widget_width + 1
        self.min_y = geo.top()
        # Rest the sprite's feet on the top edge of the taskbar.
        self.ground_y = geo.bottom() - self.widget_height + 1
        # Keep the resting floor valid for the new geometry.
        if self.stay_on_ground or self.rest_y > self.ground_y:
            self.rest_y = self.ground_y
        # Keep the window within the new horizontal bounds.
        self.move(
            max(self.min_x, min(self.x(), self.max_x)),
            max(self.min_y, min(self.y(), self.ground_y)),
        )

    def _frame_interval_ms(self) -> int:
        fps = float(self.config.get("fps", 12)) or 12.0
        fps = max(1.0, min(fps, 60.0))
        return max(30, (round(1000.0 / fps)))

    # ==================================================================
    # State machine
    # ==================================================================

    def _change_state(self, new_state: str, emote_name: str | None = None):
        # Leaving DRAGGED -> resume motion logic.
        self.state = new_state

        if new_state == self.IDLE:
            self.animation_name = "idle"
            self.vx = 0.0
            self.move(self.x(), self.rest_y)
            self._reset_frame()

        elif new_state == self.WALK:
            self.animation_name = "walk" if "walk" in self.sprites else "idle"
            self.vx = self._walk_speed() * self.walk_direction
            self.move(self.x(), self.rest_y)
            self._reset_frame()

        elif new_state == self.DRAGGED:
            self.animation_name = "annoyed" if "annoyed" in self.sprites else "idle"
            self.vx = 0.0
            self.vy = 0.0

        elif new_state == self.EMOTE:
            if emote_name in self.sprites:
                self.animation_name = emote_name
            else:
                # Requested emote missing -> silently fall back to idle.
                self.animation_name = "idle"
                self.state = self.IDLE
            self.vx = 0.0
            self._reset_frame()
            self.emote_remaining_ms = self._emote_duration_ms(self.animation_name)

    def _reset_frame(self):
        self.frame_index = 0

    def _walk_speed(self) -> float:
        return float(self.config.get("walk_speed", 2))

    def _gravity(self) -> float:
        return float(self.config.get("gravity", 0.5))

    def _jump_velocity(self, height: float) -> float:
        """Initial vertical velocity (px/s, negative = up) to reach ``height``."""
        g = self._gravity() * 3600.0
        return -math.sqrt(2.0 * g * max(1.0, float(height)))

    def _emote_duration_ms(self, name: str) -> float:
        data = self.sprites.get(name)
        if not data:
            return self._frame_interval_ms()
        # Play through the whole strip once.
        return data["frame_count"] * self._frame_interval_ms()

    def _random_behavior_delay(self) -> float:
        # 1.5s - 4.5s between autonomous decisions (lively, less predictable).
        return random.uniform(1500.0, 4500.0)

    def _launch_hop(
        self,
        landing_y: int,
        land_state: str,
        stop_at_target: bool = False,
        launch_vy: float | None = None,
    ):
        """Begin a hop that finishes on ``landing_y`` (a vertical "step").

        Three flavours:
          * step UP    -> ``stop_at_target=True``: rise and stop exactly on the
                          higher target (velocity computed from gravity).
          * step DOWN  -> default: fall under gravity onto the lower target.
          * little hop -> pass an explicit ``launch_vy`` to rise and fall back
                          to the same level.
        On touchdown the pet switches to ``land_state`` (usually WALK) so it can
        march along the new level.
        """
        self.landing_y = max(self.min_y, min(int(landing_y), self.ground_y))
        self.land_state = land_state
        self.stop_at_target = stop_at_target

        gravity = self._gravity() * 3600.0
        if launch_vy is not None:
            self.vy = launch_vy
        elif stop_at_target and self.y() > self.landing_y:
            # v0 = -sqrt(2 * g * h) so the apex lands exactly on the target.
            distance = float(self.y() - self.landing_y)
            self.vy = -math.sqrt(2.0 * gravity * max(1.0, distance))
        else:
            self.vy = 0.0  # step/fall down

        self.animation_name = "jump" if "jump" in self.sprites else "idle"
        self.frame_index = 0
        self.state = self.JUMP

    # ==================================================================
    # Physics loop (~60 FPS)
    # ==================================================================

    def _physics_tick(self):
        dt_ms = 16
        self.behavior_countdown_ms -= dt_ms

        if self.state == self.DRAGGED:
            # Position is driven by mouse events; gravity is paused.
            return

        if self.state == self.JUMP:
            self._step_jump(dt_ms)
        elif self.state == self.WALK:
            self._step_walk(dt_ms)
        elif self.state == self.EMOTE:
            self._step_emote(dt_ms)
        # IDLE: no movement.

        # Autonomous decisions only while calm.
        if self.state in (self.IDLE, self.WALK) and self.behavior_countdown_ms <= 0:
            self._decide_autonomous_action()

    def _step_walk(self, dt_ms: int):
        px_per_sec = self._walk_speed() * 60.0
        x = self.x() + self.walk_direction * px_per_sec * (dt_ms / 1000.0)

        hit_edge = False
        if x <= self.min_x:
            x = self.min_x
            self.walk_direction = 1
            hit_edge = True
        elif x >= self.max_x:
            x = self.max_x
            self.walk_direction = -1
            hit_edge = True

        # In free roam, hitting a wall should prompt a hop to another level
        # soon instead of endlessly pacing back and forth.
        if hit_edge and not self.stay_on_ground:
            self.behavior_countdown_ms = min(self.behavior_countdown_ms, 350.0)

        self.vx = self._walk_speed() * self.walk_direction
        self.move(round(x), self.rest_y)

    def _step_jump(self, dt_ms: int):
        # Gravity in pixels/second^2 scaled from the config "gravity" factor.
        gravity_px_s2 = self._gravity() * 3600.0
        self.vy += gravity_px_s2 * (dt_ms / 1000.0)

        y = self.y() + self.vy * (dt_ms / 1000.0)

        landed = False
        if self.stop_at_target:
            # Rising onto a higher step: settle exactly on the target.
            if y <= self.landing_y or (self.vy >= 0.0 and y >= self.landing_y):
                y = self.landing_y
                landed = True
        else:
            # Falling / stepping down: land once we reach the target floor.
            if self.vy >= 0.0 and y >= self.landing_y:
                y = self.landing_y
                landed = True

        if landed:
            self.vy = 0.0
            self.rest_y = self.landing_y
            self.move(self.x(), round(y))
            self._change_state(self.land_state)
        else:
            self.move(self.x(), round(y))

    def _step_emote(self, dt_ms: int):
        self.emote_remaining_ms -= dt_ms
        if self.emote_remaining_ms <= 0:
            # Return to whatever we were doing before the emote.
            resume = self.previous_state
            if resume in (self.JUMP, self.DRAGGED, self.EMOTE):
                resume = self.IDLE
            self._change_state(resume)

    def _decide_autonomous_action(self):
        self.behavior_countdown_ms = self._random_behavior_delay()
        if self.stay_on_ground:
            self._decide_grounded_action()
        else:
            self._decide_free_action()

    def _decide_grounded_action(self):
        """Classic pinned-to-taskbar behaviour (X axis only)."""
        roll = random.random()

        if self.state == self.IDLE:
            if roll < 0.45:
                self.walk_direction = random.choice((1, -1))
                self._change_state(self.WALK)
            elif roll < 0.65:
                self._launch_hop(self.rest_y, self.IDLE, launch_vy=-8.0)
            elif roll < 0.80:
                self._trigger_random_emote()
            # else: stay idle
        elif self.state == self.WALK:
            if roll < 0.35:
                self._change_state(self.IDLE)
            elif roll < 0.60:
                self.walk_direction *= -1
            elif roll < 0.75:
                self._trigger_random_emote()
            else:
                self._launch_hop(self.rest_y, self.WALK, launch_vy=-8.0)

    def _decide_free_action(self):
        """Free roam: wander across both axes by hopping between levels."""
        roll = random.random()

        if roll < 0.32:
            # March along the current level.
            self.walk_direction = random.choice((1, -1))
            self._change_state(self.WALK)
        elif roll < 0.62:
            # Hop up or drop down a step, then march there.
            target = self._pick_new_level()
            self.walk_direction = random.choice((1, -1))
            self._launch_hop(target, self.WALK, stop_at_target=(target < self.y()))
        elif roll < 0.74:
            # A small hop in place.
            self._launch_hop(self.rest_y, self.IDLE, launch_vy=-6.0)
        elif roll < 0.88:
            self._trigger_random_emote()
        else:
            self._change_state(self.IDLE)

    def _pick_new_level(self) -> int:
        """Pick a random new vertical level roughly one 'step' away."""
        lo, hi = self.min_y, self.ground_y
        step = random.randint(40, 180)
        if random.random() < 0.5:
            target = self.rest_y - step  # up
        else:
            target = self.rest_y + step  # down
        # If we ran off one edge, mirror to the opposite direction.
        if target < lo:
            target = self.rest_y + step
        elif target > hi:
            target = self.rest_y - step
        return max(lo, min(target, hi))

    def _trigger_random_emote(self):
        available = [e for e in self.EMOTES if e in self.sprites]
        if not available:
            return
        self.previous_state = self.state
        self._change_state(self.EMOTE, random.choice(available))

    # ==================================================================
    # Animation loop (10-15 FPS)
    # ==================================================================

    def _animation_tick(self):
        data = self.sprites.get(self.animation_name)
        if data and data["frame_count"] > 1:
            self.frame_index = (self.frame_index + 1) % data["frame_count"]
        else:
            self.frame_index = 0
        self.update()

    # ==================================================================
    # Rendering
    # ==================================================================

    def paintEvent(self, event):
        painter = QPainter(self)
        # Pixel-art: never antialias / never smooth-scale.
        painter.setRenderHint(QPainter.Antialiasing, False)
        painter.setRenderHint(QPainter.SmoothPixmapTransform, False)

        data = self.sprites.get(self.animation_name) or self.sprites.get("idle")
        if not data or not data["frames"]:
            return

        idx = self.frame_index % data["frame_count"]
        pixmap = data["frames"][idx]

        # Flip horizontally when facing/moving left.
        facing_left = (self.walk_direction < 0) or (self.vx < 0)
        if facing_left:
            pixmap = pixmap.transformed(
                QTransform().scale(-1, 1), Qt.FastTransformation
            )

        # Nearest-neighbour scale to widget size.
        if pixmap.width() != self.widget_width or pixmap.height() != self.widget_height:
            pixmap = pixmap.scaled(
                self.widget_width,
                self.widget_height,
                Qt.IgnoreAspectRatio,
                Qt.FastTransformation,
            )

        painter.drawPixmap(0, 0, pixmap)
        painter.end()

    # ==================================================================
    # Mouse interaction
    # ==================================================================

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.dragging = True
            self.setCursor(QCursor(Qt.CursorShape.ClosedHandCursor))
            self.drag_distance = 0.0
            self.is_shaken = False
            self.drag_offset = event.globalPosition().toPoint() - self.pos()
            self.previous_state = self.state
            self._change_state(self.DRAGGED)
        elif event.button() == Qt.RightButton:
            self._show_context_menu(event.globalPosition().toPoint())

    def mouseMoveEvent(self, event):
        if not self.dragging:
            return

        global_pos = event.globalPosition().toPoint()
        new_pos = global_pos - self.drag_offset

        # Track shake/drag distance to justify the "annoyed" reaction.
        self.drag_distance += (
            global_pos - (self.pos() + self.drag_offset)
        ).manhattanLength()
        if self.drag_distance > 220:
            self.is_shaken = True
            if "annoyed" in self.sprites:
                self.animation_name = "annoyed"

        x = max(self.min_x, min(new_pos.x(), self.max_x))
        y = max(self.min_y, min(new_pos.y(), self.ground_y))
        self.move(x, y)

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.LeftButton or not self.dragging:
            return

        self.dragging = False
        self.setCursor(QCursor(Qt.CursorShape.OpenHandCursor))

        if self.stay_on_ground:
            # Gravity drop: settle back onto the ground line.
            self.rest_y = self.ground_y
            self._launch_hop(self.ground_y, self.IDLE, launch_vy=0.0)
        else:
            # Free roam: park the pet at the height where it was dropped.
            self.rest_y = max(self.min_y, min(self.y(), self.ground_y))
            self._change_state(self.IDLE)

    def mouseDoubleClickEvent(self, event):
        if event.button() != Qt.LeftButton:
            return
        # Petting: cycle happy / cheerful.
        self.dragging = False
        if self.state == self.EMOTE and self.animation_name == "happy":
            target = "cheerful"
        else:
            target = "happy"
        if target in self.sprites or "happy" in self.sprites:
            self.previous_state = self.IDLE
            self._change_state(
                self.EMOTE, target if target in self.sprites else "happy"
            )
        self.move(self.x(), self.rest_y)

    # ==================================================================
    # Context menu
    # ==================================================================

    def _show_context_menu(self, global_pos):
        menu = QMenu(self)

        emote_menu = menu.addMenu("Trigger Emotion")
        for emote in self.EMOTES:
            act = QAction(emote.capitalize(), self)
            act.setEnabled(emote in self.sprites)
            act.triggered.connect(lambda checked=False, e=emote: self._manual_emote(e))
            emote_menu.addAction(act)

        menu.addSeparator()

        ground_label = (
            "Switch to Free Roam" if self.stay_on_ground else "Switch to Stay on Ground"
        )
        ground_act = QAction(ground_label, self)
        ground_act.triggered.connect(self._toggle_stay_on_ground)
        menu.addAction(ground_act)

        menu.addSeparator()

        reload_act = QAction("Reload Assets", self)
        reload_act.triggered.connect(self.reload_assets)
        menu.addAction(reload_act)

        switch_act = QAction("Switch Character Folder...", self)
        switch_act.triggered.connect(self.switch_character_folder)
        menu.addAction(switch_act)

        menu.addSeparator()

        exit_act = QAction("Exit", self)
        exit_act.triggered.connect(QApplication.quit)
        menu.addAction(exit_act)

        menu.exec(global_pos)

    def _manual_emote(self, emote: str):
        if emote not in self.sprites:
            return
        self.previous_state = (
            self.IDLE if self.state in (self.JUMP, self.DRAGGED) else self.state
        )
        self._change_state(self.EMOTE, emote)

    def _toggle_stay_on_ground(self):
        self.stay_on_ground = not self.stay_on_ground
        if self.stay_on_ground:
            # Gravity is authoritative again: return to the ground line.
            self.rest_y = self.ground_y
            if self.y() < self.ground_y:
                self._launch_hop(self.ground_y, self.IDLE, launch_vy=0.0)
            elif self.state not in (self.JUMP, self.EMOTE, self.DRAGGED):
                self._change_state(self.IDLE)
        else:
            # Free roam: keep the pet where it currently rests.
            self.rest_y = max(self.min_y, min(self.y(), self.ground_y))

    # ==================================================================
    # Cleanup
    # ==================================================================

    def closeEvent(self, event):
        self.physics_timer.stop()
        self.animation_timer.stop()
        super().closeEvent(event)
