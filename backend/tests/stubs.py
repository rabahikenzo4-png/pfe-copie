"""Doublures de test pour l'anti-inférence (ADR 0010). Jamais utilisées en production."""

from sga.tools.inference import OK, InferenceVerdict


class AlwaysOkDetector:
    """Détecteur qui libère tout : pour les tests qui ne portent pas sur l'inférence."""

    def __init__(self):
        self.released: list[int] = []

    def check(self, identity, guarded, now):
        return InferenceVerdict(True, OK)

    def release(self, identity, audit_seq, verdict, now):
        self.released.append(audit_seq)
