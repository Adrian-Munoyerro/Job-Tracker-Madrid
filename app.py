"""Punto de entrada local para la maqueta web de Job-Tracker-Madrid."""

from nicegui import ui

from scripts.web.app import APP_HOST, APP_PORT, APP_TITLE, build_ui


def main() -> None:
    """Registra las páginas y arranca NiceGUI solo en loopback."""
    build_ui()
    ui.run(
        host=APP_HOST,
        port=APP_PORT,
        reload=False,
        show=False,
        title=APP_TITLE,
        dark=True,
    )


if __name__ == "__main__":
    main()
