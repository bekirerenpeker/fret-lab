"""Export PDF in the app's window: WebView2 prints the page straight into a PDF file (no print dialog).

The app's window (pywebview, WebView2 on Windows) runs in its own process. This object is given to it as
its js_api, so the page can call `window.pywebview.api.export_pdf(title)`: it asks where to save (Windows
"Save as" dialog), then has WebView2 print the page (print CSS: only the score's print copy shows) into
that file. Outside the app's window (a normal browser) there is no window.pywebview: the page falls back
to the print dialog.
"""

import re
import time

from nicegui import app

A4_INCHES = (8.27, 11.69)  # width, height
MARGIN_INCHES = 15 / 25.4  # 15 mm, as the print CSS (@page) says
PDF_TIMEOUT_SEC = 120  # writing the PDF: give up after this


class PdfExport:
    """The js_api of the app's window. Runs in the window process, on a pywebview thread."""

    def export_pdf(self, title: str) -> dict:
        """Ask where to save, then print the page into that PDF.

        Returns {"path": ...} when saved, {"cancelled": True} when the dialog was closed, or {"error": ...}.
        """
        try:
            import webview

            window = webview.windows[0]
            path = _ask_save_path(window, _file_name(title) + ".pdf")
            if not path:
                return {"cancelled": True}
            if not path.lower().endswith(".pdf"):
                path += ".pdf"
            if not _print_to_pdf(window, path):
                return {"error": "WebView2 could not write the PDF (is the file open in another program?)"}
            return {"path": path}
        except Exception as e:  # shown in the app instead of being lost in the window process
            return {"error": f"{type(e).__name__}: {e}"}


def _file_name(title: str) -> str:
    """The title as a Windows file name (no \\ / : * ? " < > |)."""
    name = re.sub(r'[\\/:*?"<>|]+', " ", title).strip().rstrip(".")
    return re.sub(r"\s+", " ", name) or "Sheet music"


def _ask_save_path(window, file_name: str) -> str | None:
    """Windows "Save as" dialog on the window's UI thread; the chosen path, or None if cancelled.

    Not pywebview's create_file_dialog: called from here (a background thread) it opens the dialog on that
    thread, and the dialog's Explorer parts can then crash the app after saving.
    """
    from System import Action
    from System.Windows.Forms import DialogResult, SaveFileDialog

    form = window.native
    chosen = []

    def ask() -> None:
        dialog = SaveFileDialog()
        dialog.Filter = "PDF file (*.pdf)|*.pdf"
        dialog.DefaultExt = "pdf"
        dialog.AddExtension = True
        dialog.OverwritePrompt = True
        dialog.FileName = file_name
        try:
            if dialog.ShowDialog(form) == DialogResult.OK:
                chosen.append(dialog.FileName)
        finally:
            dialog.Dispose()

    form.Invoke(Action(ask))  # waits here until the dialog is closed
    return chosen[0] if chosen else None


def _print_to_pdf(window, path: str) -> bool:
    """WebView2's PrintToPdfAsync on the window's UI thread (its objects only work there); waits for it here."""
    from System import Action  # pythonnet, in the window process

    form = window.native  # pywebview's WinForms form; .webview is the WebView2 control
    started = []

    def start() -> None:
        core = form.webview.CoreWebView2
        settings = core.Environment.CreatePrintSettings()
        settings.PageWidth, settings.PageHeight = A4_INCHES
        settings.MarginTop = settings.MarginBottom = MARGIN_INCHES
        settings.MarginLeft = settings.MarginRight = MARGIN_INCHES
        settings.ShouldPrintBackgrounds = True
        settings.ShouldPrintHeaderAndFooter = False  # no date / URL / page numbers from the browser
        started.append(core.PrintToPdfAsync(path, settings))

    form.Invoke(Action(start))
    task = started[0]
    # Wait with Python's sleep, not task.Result: blocking in .NET keeps Python's lock (GIL), which the UI thread
    # needs for pywebview's handlers while it finishes the task -> the window froze ("Not responding").
    deadline = time.monotonic() + PDF_TIMEOUT_SEC
    while not task.IsCompleted:
        if time.monotonic() > deadline:
            raise TimeoutError("WebView2 took too long to write the PDF")
        time.sleep(0.05)
    return bool(task.Result)  # finished: no waiting


# given to the window when it is created (in the window process this module is imported again, so it is
# set there too)
app.native.window_args["js_api"] = PdfExport()
