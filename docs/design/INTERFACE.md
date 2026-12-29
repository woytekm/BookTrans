# New interface: design

Draft to click through: `interface_draft.html` (local only: it contains pages of a scanned book). Decided by the owner: a black, flat
interface without a visible title bar, two or three colour schemes, the steps as line icons in a bar on the left, **one window**.

## One window

- The bar on the left switches the screen: *Pages*, the five steps, *Scan settings*, *Glossary*, *Settings*.
- Marks on a step: a number (scans to read again, uncertain words), a dot (the next step), a ring (running), a tick (done), dimmed (waits
  for an earlier step). The name and the reason appear on hover. What a mark means comes from `workflow.steps`, as now.
- *Apply to text* has a screen like the other runs, with its own *Start*: an icon only ever shows a screen, so looking around starts nothing.
- A screen keeps its state while another one is shown: page, zoom, selection, unsaved changes. Leaving it asks nothing; closing the
  project or the program asks about unsaved changes, and so does starting a step that would not see them.
- A run goes on while other screens are used.
- Small questions stay dialogs: new project, a glossary entry, scans to choose, clear project data.
- One page is corrected at a time (now several correction windows can be open).
- Menus and shortcuts stay. New: Cmd+1 ... Cmd+9 for the entries of the bar.

## Screens

| Screen | What changes |
|---|---|
| Pages | the page itself first, the JSON views as tabs; zeros as faint dots; a warning in one line at the foot |
| Run pipeline, Translate | what to do on the left, progress and log on the right |
| Correct words | the word window becomes a panel beside the page: the word in the scan, the correction, the words of the page |
| Scan settings | settings in a panel on the right, tools in a small bar under the scan, the block colours as legend |
| Render | as now, with the tabs in a panel on the right |
| Glossary, Settings | as now, inside the window; Settings > Program chooses the colours |

Nothing that can be done now may be lost: before a window is removed, its controls are ticked off one by one against its screen.

## The foot (0.141, `gui_foot.py`)

Everything that reports is at the bottom of the window, in two rows; a screen has no status lines of its own.

1. **Figures** of the screen that is shown: the name muted, the value bright, amber or red when it needs attention, a small bar where it is
   a part of a whole. What does not fit is counted at the end ("+3").
2. **What happens**: a mark or a turning wheel, one short sentence, coloured when it is a warning, on a red ground when it is an error. At
   the right the progress bar with its percentage and the time that is left, or, when nothing runs, the next step.

- A run is shown on every screen; a new message of the screen covers its sentence for a few seconds.
- A click opens all figures and the last messages, as text to copy.
- The percentage comes from what the programs log (`progress.py`). When it cannot be known the wheel turns without one.
- In the lower right corner: the logo in two soft neon colours; while something runs a light goes along its arrow. The program icon is the
  same drawing.

## Look

- Schemes: *Ink* (black, clay; the default), *Graphite* (dark grey, blue), *Paper* (light, warm). All colours stay in `gui_widgets.py`, one table per scheme.
- Colours with a meaning on the page image (marks, blocks, checks) are the same in all schemes.
- Flat: areas differ by tone, not by frames. One filled button per screen; the rest are quiet.
- Icons: 24 px, one line width, one colour: a small font (`assets/booktrans_icons.ttf`, made by `assets/make_icon_font.py`). Tk draws images at one
  pixel per point, so drawn icons would be soft; text is sharp.

## How it is built (Tk 8.6)

- Title bar (`gui_macos.py`): it stays, in the colour of the window and without a title in the main window. Content up to the top edge was
  tried and left out: Tk 8.6 goes on counting from below the bar, so its screen positions (clicks, drop-down lists) are off by its height.
- The look (`gui_theme.py`): one ttk theme, its controls drawn as images; `set_scheme` repaints them and replaces colour by colour in all widgets.
- Each window class becomes a frame with a common base (`Screen`): show, hide, unsaved changes, keys that work only while it is shown.

## Order of work: one pull request each, the program is usable after every one

1. Colour schemes, flat controls, title bar, choice in the settings. Windows as now. (0.139)
2. The bar on the left instead of the row of steps; the new *Pages* screen. (0.140)
3. The foot; Settings, Glossary, Run pipeline, Apply to text and Translate as screens; the neon logo. (0.141)
4. Scan settings and Correct words as screens, with the word panel; pinch and two fingers on every page picture. (0.142)
5. Render as a screen; the old window code goes.

## Wanted later

- More colour schemes, asked for by the owner (2026-12-29), after the interface is finished: calm, not strong, in the manner of "Blue Dolphin" and
  "Sujan Blue": blue, indigo, blue-green and blue-purple.
- The logo and the program icon again, asked for by the owner (2026-12-29), at the very end: the book in light grey instead of neon; the lines
  of text light yellowish on the left page and light blue on the right one; the arrow stays as it is. The animation takes in the left page too:
  left page, arrow, right page light up one after the other, with soft transitions.
