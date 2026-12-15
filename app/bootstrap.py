"""Assemblage de l'application : base, migrations, catalogue, services."""
from __future__ import annotations

import logging
import shutil
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from .infra import paths
from .infra.backups import BackupReport, daily_backup
from .infra.db import Database
from .infra.diagnostics import DIAG, StartupTimer
from .infra.image_store import ImageStore
from .infra.migrations import MigrationReport, migrate
from .services.attachment_service import AttachmentService
from .services.backup_service import BackupService
from .services.catalog_import_service import CatalogDiff, CatalogImportService
from .services.catalog_service import CatalogService
from .services.exchange_service import ExchangeService
from .services.image_autofill_service import ImageAutofillService
from .services.image_service import ImageService
from .services.preset_service import TRASH_RETENTION_DAYS, PresetService
from .services.diagnostic_service import DiagnosticService
from .services.settings_service import SettingsService, read_backup_keep, read_diagnostics_enabled
from .services.update_service import UpdateService

log = logging.getLogger(__name__)

BUNDLED_CATALOG = Path(__file__).resolve().parent / "resources" / "r6_catalog.json"


@dataclass
class AppContext:
    db: Database
    catalog: CatalogService
    catalog_import: CatalogImportService
    presets: PresetService
    exchange: ExchangeService
    attachments: AttachmentService
    migration: MigrationReport
    catalog_update: CatalogDiff | None = None
    adopted_legacy_db: Path | None = None
    backup: BackupReport | None = None
    purged_from_trash: int = 0
    images: ImageService | None = None
    settings: SettingsService | None = None
    backups: BackupService | None = None
    startup: StartupTimer | None = None
    diagnostics: DiagnosticService | None = None
    autofill: ImageAutofillService | None = None
    updates: UpdateService | None = None


def adopt_legacy_database(target: Path, legacy: Path) -> Path | None:
    """Copie (sans la déplacer) la base V0.2 du dossier du projet vers le dossier utilisateur."""
    if target.exists() or not legacy.is_file():
        return None
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(legacy, target)
    log.info("Base V0.2 copiée depuis %s", legacy)
    return legacy


def build_context(db_path: Path | None = None, legacy_path: Path | None = None,
                  bundled_catalog: Path | None = BUNDLED_CATALOG, today: date | None = None) -> AppContext:
    timer = StartupTimer()
    path = Path(db_path) if db_path else paths.database_path()
    adopted = adopt_legacy_database(path, legacy_path) if legacy_path else None
    report = migrate(path, paths.backups_dir_for(path))
    timer.lap("migrations")
    db = Database(path)
    with db.connection() as conn:
        keep = read_backup_keep(conn)
        diagnostics_on = read_diagnostics_enabled(conn)
    DIAG.reset()
    DIAG.enabled = diagnostics_on
    # Avant toute écriture du démarrage (catalogue, purge de la corbeille) : la copie du jour reflète
    # l'état laissé par la dernière session.
    backup = daily_backup(path, paths.backups_dir_for(path), today or date.today(), keep=keep)
    timer.lap("sauvegarde du jour")
    catalog = CatalogService(db)
    importer = CatalogImportService(db, on_change=catalog.invalidate)

    def install_bundled_catalog() -> CatalogDiff | None:
        return importer.ensure_bundled(bundled_catalog) if bundled_catalog else None   # journalisé par apply()

    def after_restore() -> None:
        # La base restaurée peut porter un catalogue plus ancien : on remet le catalogue livré.
        catalog.invalidate()
        install_bundled_catalog()

    update = install_bundled_catalog()
    timer.lap("catalogue")
    presets = PresetService(db)
    purged = presets.purge_expired()
    if purged:
        log.info("%s preset(s) supprimé(s) définitivement de la corbeille (plus de %s jours)",
                 purged, TRASH_RETENTION_DAYS)
    timer.lap("corbeille")
    attachments = AttachmentService(db)
    images = ImageService(db, ImageStore(paths.images_dir_for(path)))
    images.cleanup_orphans()
    timer.lap("images")
    backups = BackupService(path, paths.backups_dir_for(path), on_restored=after_restore)
    updates = UpdateService(paths.updates_dir_for(path))
    updates.clean_downloads()                                # installateur d'une mise à jour déjà faite
    if DIAG.enabled:
        for phase, ms in timer.phases:
            log.info("[diag] démarrage, %s : %.1f ms", phase, ms)
    return AppContext(db, catalog, importer, presets, ExchangeService(db), attachments, report,
                      update, adopted, backup, purged, images, SettingsService(db), backups, timer,
                      DiagnosticService(db, timer),
                      ImageAutofillService(catalog, images, paths.image_cache_dir_for(path), attachments=attachments),
                      updates)
