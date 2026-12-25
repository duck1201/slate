"""A barra do HTML também é a barra da janela: arrastar move, dois cliques maximizam."""

THRESHOLD = 4


class BarDrag:
    def __init__(self, kit, window, view, pressed):
        self.kit, self.window, self.view, self.pressed = kit, window, view, pressed
        self.on_bar = False  # ponteiro sobre a parte vazia da barra; quem sabe disso é o HTML
        self.start = None
        self.motion = None  # só escuta o mouse durante o clique: a 8000 Hz isso pesa
        view.connect("button-press-event", self._press)
        view.connect("button-release-event", lambda *_: self._end())

    def toggle_maximized(self):
        (self.window.unmaximize if self.window.is_maximized() else self.window.maximize)()

    def _press(self, view, event):
        kinds = self.kit.Gdk.EventType
        self.start = None
        if not self.on_bar or event.button != 1:
            return False
        self.pressed()
        if event.type == kinds.DOUBLE_BUTTON_PRESS:
            self.toggle_maximized()
        elif event.type == kinds.BUTTON_PRESS:
            self.start = (event.x_root, event.y_root)
            self.motion = self.motion or view.connect("motion-notify-event", self._move)
        return True

    def _end(self):
        held, self.start = self.start, None
        if self.motion:
            self.view.disconnect(self.motion)
            self.motion = None
        return held is not None

    def _move(self, _, event):
        if not self.start:
            return False
        x, y = self.start
        if max(abs(event.x_root - x), abs(event.y_root - y)) > THRESHOLD:
            self._end()
            self.window.begin_move_drag(1, int(x), int(y), event.time)
        return True
