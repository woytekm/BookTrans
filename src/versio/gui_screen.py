"""A screen of the main window: a frame that is shown when its icon in the bar at the left is chosen and keeps its state while
another one is shown.  What it has to report goes to the foot of the window: ``figures`` and ``say``."""
from tkinter import ttk


class Screen(ttk.Frame):
    NAME = ''                                        # its entry in the bar at the left
    TITLE = ''

    def __init__(self, master, app):
        super().__init__(master)
        self.app = app                               # the main window
        self.passing = ''                            # what is under the pointer: covers the message in the foot (``point_at``)

    def figures(self):
        """[``gui_foot.Fact``] for the first row of the foot."""
        return []

    def hint(self):
        """(text, level) for the second row while there is no message: what is to be done here."""
        return '', None

    def say(self, text, level=None):
        """A message in the second row of the foot, while this screen is shown."""
        self.app.status(text, level, self.NAME)

    @property
    def said(self):
        """The message that stands in the foot while this screen is shown."""
        return self.app.messages.get(self.NAME, ('',))[0]

    def point_at(self, text):
        if text != self.passing:
            self.passing = text
            self.app.refresh_foot()

    def shown(self):
        """Called each time the screen comes to be shown."""

    def hidden(self):
        """Called when another screen takes its place."""

    def save(self):
        """Cmd+S."""

    def find(self):
        """Cmd+F."""

    def turn(self, step):
        """PageUp (-1) and PageDown (1)."""

    def leave(self):
        """Ask about changes that are not saved.  -> False when the user stays."""
        return True

    def close(self):
        if not self.leave():
            return False
        self.destroy()
        return True

    def destroy(self):
        super().destroy()
        self.app.screen_gone(self)
