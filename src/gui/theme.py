"""The app's colours, in one place: themes of named colours, applied to every page.

Each colour becomes a CSS variable on the page's body (--q-<name>, like Quasar's own primary, ...), so:
- Quasar components use the brand colours (primary, negative, ...) as always;
- every other name also works as a class (text-<name>, bg-<name>) and as a Quasar color prop (color=<name>);
- CSS can use var(--q-<name>);
- the canvases (piano roll, tab roll, waveforms, ...) read them when they draw: window.fretlabColor(name), and
  redraw on the "fretlab-theme" window event.

setup() at the start of every page applies the chosen theme (app.storage.general); set_theme() (the settings
dialog) switches it on the page at once, without a reload. The themes themselves are in gui/themes.py.
"""

import json

from nicegui import app, ui

from gui.themes import DEFAULT_THEME, LIGHT, THEMES

THEME_KEY = "theme"  # in app.storage.general: the chosen theme's key in THEMES
THEME_EVENT = "fretlab-theme"  # window event after a switch: canvases redraw

# Quasar's own colours: set with ui.colors' named arguments (the others go in as custom colours)
_QUASAR = {"primary", "secondary", "accent", "dark", "dark-page", "positive", "negative", "info", "warning"}


def current_theme_key() -> str:
    key = app.storage.general.get(THEME_KEY, DEFAULT_THEME)
    return key if key in THEMES else DEFAULT_THEME


def theme_colors(key: str) -> dict[str, str]:
    """Every colour of a theme (LIGHT's for any it leaves out)."""
    return {**LIGHT.colors, **THEMES[key].colors}


_HEAD = """
<style>
  /* the page, cards, menus and text in the theme's colours (Quasar's own: white / black, or --q-dark* in dark) */
  body.body--light { background: var(--q-page); color: var(--q-text); }
  .body--light .q-card, .body--light .q-menu, .body--light .q-tab-panels { background: var(--q-card); }
  body.body--dark, .q-dark { color: var(--q-text); }
  /* text on filled primary (buttons, toggles): white on dark primaries, dark on the pastel ones */
  .bg-primary.text-white { color: var(--q-on-primary) !important; }
</style>
<script>
  // the theme's colours for the canvases (gui/theme.py): --q-<name> on the body, read once per theme
  (() => {
    const cache = new Map();
    window.fretlabColor = (name) => {
      let value = cache.get(name);
      if (value === undefined) {
        value = getComputedStyle(document.body).getPropertyValue("--q-" + name).trim();
        if (value) cache.set(name, value); // not set yet (page still starting): ask again next time
      }
      return value || "#000000";
    };
    window.fretlabApplyTheme = (colors) => {
      for (const [name, value] of Object.entries(colors)) document.body.style.setProperty("--q-" + name, value);
      cache.clear();
      window.dispatchEvent(new Event("%s"));
    };
  })();
</script>
""" % THEME_EVENT


def setup() -> None:
    """Call first thing in every page: the chosen theme's colours (and dark mode) for it."""
    theme = THEMES[current_theme_key()]
    colors = theme_colors(current_theme_key())
    ui.add_head_html(_HEAD)
    ui.colors(
        **{k.replace("-", "_"): v for k, v in colors.items() if k in _QUASAR},
        **{k: v for k, v in colors.items() if k not in _QUASAR},
    )
    ui.context.client.fretlab_dark_mode = ui.dark_mode(theme.dark)  # set_theme switches it


def set_theme(key: str) -> None:
    """Switch the theme on this page at once and remember it for every page opened later."""
    app.storage.general[THEME_KEY] = key
    dark_mode = getattr(ui.context.client, "fretlab_dark_mode", None)
    if dark_mode is not None:
        dark_mode.value = THEMES[key].dark
    ui.run_javascript(f"window.fretlabApplyTheme({json.dumps(theme_colors(key))})")

