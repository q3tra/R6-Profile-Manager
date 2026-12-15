"""Contrat isolé pour la reconnaissance visuelle.

La version initiale n'inspecte pas la mémoire du jeu et ne lit pas ses processus.
Une future implémentation pourra analyser une capture d'écran fournie par l'utilisateur
ou une zone d'écran autorisée, puis retourner une proposition à confirmer.
"""
from dataclasses import dataclass
from typing import Optional

@dataclass
class DetectionResult:
    side: Optional[str] = None
    operator: Optional[str] = None
    weapon: Optional[str] = None
    confidence: float = 0.0
    source: str = "manual"

class DetectionProvider:
    def detect(self, image_path: str) -> DetectionResult:
        raise NotImplementedError("Provider visuel non configuré")

class ManualDetectionProvider(DetectionProvider):
    def detect(self, image_path: str) -> DetectionResult:
        return DetectionResult(source="manual")
