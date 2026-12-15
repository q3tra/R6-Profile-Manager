import logging
import os
import sys
import traceback
from pathlib import Path

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QMessageBox

from app import APP_NAME
from app.bootstrap import BUNDLED_CATALOG, build_context
from app.infra import paths
from app.infra.logging_setup import configure_logging
from app.infra.migrations import MigrationError

log = logging.getLogger("r6pm")


def _install_excepthook() -> None:
    def hook(exc_type, exc, tb):
        log.error("Erreur non gérée :\n%s", "".join(traceback.format_exception(exc_type, exc, tb)))
        QMessageBox.critical(None, "Erreur inattendue",
                             f"{exc}\n\nLe détail est enregistré dans le journal :\n{paths.logs_dir()}")
    sys.excepthook = hook


def self_test(argv: list[str]) -> int:
    """--self-test <dossier> [--online] : contrôle de l'exécutable ou de l'installation, sans fenêtre.
    --online ajoute un vrai téléchargement d'icône (voir app/selftest.py)."""
    online = argv[1:] == ["--online"]
    if len(argv) != 1 + online:
        return 2
    target = Path(argv[0]).resolve()
    os.environ[paths.ENV_DATA_DIR] = str(target)    # jamais le dossier de données réel
    configure_logging(paths.logs_dir())
    from app.selftest import run_self_test
    report = run_self_test(target, online=online)
    log.info("Auto-vérification : %s", "réussie" if report["ok"] else "ÉCHEC")
    return 0 if report["ok"] else 1


def main() -> int:
    if len(sys.argv) > 1 and sys.argv[1] == "--self-test":
        return self_test(sys.argv[2:])
    log_file = configure_logging(paths.logs_dir())
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setStyle("Fusion")
    icon = BUNDLED_CATALOG.parent / "app_icon.png"   # même dossier de ressources, code source ou exécutable
    if icon.exists():
        app.setWindowIcon(QIcon(str(icon)))
    _install_excepthook()
    try:
        ctx = build_context(legacy_path=paths.legacy_database_path())
    except MigrationError as exc:
        QMessageBox.critical(None, "Base de données", str(exc))
        return 1
    from app.ui.main_window import MainWindow
    window = MainWindow(ctx)
    window.show()
    if ctx.adopted_legacy_db:
        QMessageBox.information(window, "Base V0.2 reprise",
                                f"Tes presets V0.2 ont été copiés depuis :\n{ctx.adopted_legacy_db}\n\n"
                                f"Ils sont désormais stockés dans :\n{ctx.db.path}")
    log.info("Démarrage, journal : %s", log_file)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
