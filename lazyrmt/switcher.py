"""GNOME's app switcher, driven the way a hand uses Alt+Tab."""


class AppSwitcher:
    """Holds the switcher's modifier down while the phone keeps a finger down.

    Whether it is open is read from the keys actually held, so releasing
    everything (on lock, say) also closes it here.
    """

    def __init__(self, virtual_input, desktop):
        self._input = virtual_input
        self._desktop = desktop
        self._modifiers = ()
        self._key = None

    @property
    def is_open(self):
        return bool(self._modifiers) and all(map(self._input.is_held, self._modifiers))

    def open(self):
        """Show the switcher with the previous app selected."""
        if self.is_open:
            return
        self._modifiers, self._key = self._desktop.switcher_keys()
        for name in self._modifiers:
            self._input.key(name, True)
        self._input.tap(self._key)

    # The three below do nothing once the switcher has closed: a late message
    # must not type a stray Tab or open it again.

    def next(self):
        if self.is_open:
            self._input.tap(self._key)

    def previous(self):
        if self.is_open:
            self._input.tap("shift", self._key)

    def select(self):
        if self.is_open:
            self._release()

    def cancel(self):
        if self.is_open:
            # Escape has to arrive while the modifier is still down; releasing
            # first would switch to the selected app.
            self._input.tap("esc")
            self._release()

    def _release(self):
        for name in reversed(self._modifiers):
            self._input.key(name, False)
        self._modifiers = ()
