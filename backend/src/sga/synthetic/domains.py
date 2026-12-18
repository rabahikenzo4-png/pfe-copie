"""Domaines des valeurs synthétiques.

Les listes ci-dessous (wilayas, agences, profils, segments) ne figurent pas dans le cahier des
charges : ce sont des hypothèses de travail 100 % fictives.
"""

from __future__ import annotations

WILAYAS = [
    "Adrar", "Chlef", "Laghouat", "Oum El Bouaghi", "Batna", "Béjaïa", "Biskra", "Béchar",
    "Blida", "Bouira", "Tamanrasset", "Tébessa", "Tlemcen", "Tiaret", "Tizi Ouzou", "Alger",
    "Djelfa", "Jijel", "Sétif", "Saïda", "Skikda", "Sidi Bel Abbès", "Annaba", "Guelma",
    "Constantine", "Médéa", "Mostaganem", "M'Sila", "Mascara", "Ouargla", "Oran", "El Bayadh",
    "Illizi", "Bordj Bou Arréridj", "Boumerdès", "El Tarf", "Tindouf", "Tissemsilt", "El Oued",
    "Khenchela", "Souk Ahras", "Tipaza", "Mila", "Aïn Defla", "Naâma", "Aïn Témouchent",
    "Ghardaïa", "Relizane", "Timimoun", "Bordj Badji Mokhtar", "Ouled Djellal", "Béni Abbès",
    "In Salah", "In Guezzam", "Touggourt", "Djanet", "El M'Ghair", "El Meniaa",
]  # fmt: skip

# Nombre d'agences par wilaya (1 par défaut).
_AGENCES_PAR_WILAYA = {
    "Alger": 20, "Oran": 10, "Constantine": 8,
    "Blida": 5, "Sétif": 5, "Tizi Ouzou": 5, "Annaba": 5,
    "Béjaïa": 4, "Batna": 4, "Tlemcen": 4, "Boumerdès": 4,
    "Sidi Bel Abbès": 3, "Mostaganem": 3, "Biskra": 3, "Ouargla": 3, "Chlef": 3, "Djelfa": 3,
    "Médéa": 3, "Skikda": 3, "Jijel": 3, "Bordj Bou Arréridj": 3, "M'Sila": 3, "Tipaza": 3,
}  # fmt: skip


def _build_agences() -> tuple[list[str], list[str]]:
    codes: list[str] = []
    wilayas: list[str] = []
    for w in WILAYAS:
        for _ in range(_AGENCES_PAR_WILAYA.get(w, 1)):
            codes.append(f"{len(codes) + 1:03d}")
            wilayas.append(w)
    return codes, wilayas


AGENCE_CODES, AGENCE_WILAYAS = _build_agences()

PROFILS = ["Jeune actif", "Famille", "Cadre supérieur", "Retraité", "Professionnel"]
SEGMENTS = ["Mass Market", "Affluent", "Premium", "Jeunes", "Petites Entreprises"]
SEGMENTS_P = [0.50, 0.20, 0.08, 0.12, 0.10]

AGE_MIN, AGE_MAX = 18, 85
