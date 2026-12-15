"""Banc d'essai (exigence Q1) : performances avec une bibliothèque de N presets.

Usage :
    python tools/benchmark.py            # 1 000 presets, fenêtre invisible (offscreen)
    python tools/benchmark.py 5000

Tout se passe dans un dossier temporaire supprimé à la fin : la base réelle n'est jamais touchée.
Les durées dépendent de la machine ; les seuils de Q1 sont rappelés à côté de chaque mesure.
"""
from __future__ import annotations

import os
import random
import statistics
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PySide6.QtWidgets import QApplication  # noqa: E402

from app.bootstrap import build_context  # noqa: E402
from app.domain.models import PresetDraft, PresetFilter  # noqa: E402
from app.infra.process_info import memory_bytes  # noqa: E402

TAGS = ("ranked", "entraînement", "défense", "attaque", "test")
WORDS = ("Rush", "Ancre", "Flanc", "Soutien", "Entrée", "Roam", "Plant", "Retake")


def timed(func, repeat: int = 1) -> tuple[float, object]:
    """Médiane en ms sur `repeat` exécutions, et le dernier résultat."""
    samples, result = [], None
    for _ in range(repeat):
        start = time.perf_counter()
        result = func()
        samples.append((time.perf_counter() - start) * 1000)
    return statistics.median(samples), result


def main(count: int = 1000) -> None:
    rng = random.Random(42)
    app = QApplication.instance() or QApplication(sys.argv)
    with tempfile.TemporaryDirectory(prefix="r6pm-bench-") as tmp:
        db = Path(tmp) / "r6_profiles.db"
        ctx = build_context(db)
        links = [(op.id, w.id) for op in ctx.catalog.operators() for w in ctx.catalog.weapons_for(op.id)]
        start = time.perf_counter()
        for i in range(count):
            op_id, w_id = rng.choice(links)
            ctx.presets.create(PresetDraft(f"{rng.choice(WORDS)} {i:04d}", op_id, w_id, notes="Note de test " * 3,
                                           tags=tuple(rng.sample(TAGS, rng.randint(0, 2)))))
        fill_ms = (time.perf_counter() - start) * 1000

        from app.ui.main_window import MainWindow
        cold_ms, ctx2 = timed(lambda: build_context(db))
        window_ms, window = timed(lambda: MainWindow(ctx2))
        window.show()
        app.processEvents()
        lib = window.library
        refresh_ms, _ = timed(lib.refresh_list, repeat=5)
        searches = {
            "texte « 0042 »": PresetFilter(text="0042"),
            "texte « rush »": PresetFilter(text="rush"),
            "côté attaque": PresetFilter(side="Attaque"),
            "étiquette": PresetFilter(tag="ranked"),
            "tri par nom": PresetFilter(sort="name"),
        }
        search_rows = []
        for label, flt in searches.items():
            ms, found = timed(lambda f=flt: ctx2.presets.search(f), repeat=5)
            search_rows.append((label, ms, len(found)))
        lib.search.setText("rush")
        typed_ms, _ = timed(lambda: (lib.refresh_list(), app.processEvents()), repeat=5)
        lib.search.clear()
        export_ms, _ = timed(lambda: ctx2.exchange.export(Path(tmp) / "export.json"))
        memory = memory_bytes()
        window.close()

    mb = 1024 * 1024
    print(f"Banc d'essai R6 Profile Manager : {count} presets (graine 42)")
    print(f"  création des {count} presets               {fill_ms:8.0f} ms   (une fois)")
    print(f"  démarrage, services (base remplie)        {cold_ms:8.1f} ms")
    print(f"  démarrage, fenêtre principale             {window_ms:8.1f} ms   (Q1 : démarrage total < 2 000 ms)")
    print(f"  affichage de la bibliothèque (médiane)    {refresh_ms:8.1f} ms")
    print(f"  saisie dans la recherche, liste comprise  {typed_ms:8.1f} ms   (Q1 : < 100 ms)")
    for label, ms, found in search_rows:
        print(f"  recherche {label:<30}  {ms:8.1f} ms   ({found} résultat(s))")
    print(f"  export JSON complet                       {export_ms:8.1f} ms")
    if memory:
        print(f"  mémoire                                   {memory[0] / mb:8.1f} Mo   (pic {memory[1] / mb:.1f} Mo ; "
              "Q1 : < 200 Mo)")


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 1000)
