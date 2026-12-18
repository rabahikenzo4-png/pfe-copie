"""Corpus synthétique du glossaire SGA (20 documents, aucune donnée réelle).

Chaque document porte une étiquette MLS (compartiment 0 Métier / 1 Technique / 2 Audit, rang 1-3)
et une phrase-témoin `CANARY-...` : un test prouve qu'elle n'apparaît jamais pour un profil dont la
portée ne couvre pas le document (voir ADR 0010).
"""

from __future__ import annotations

import re

from sga.tools.rag import Doc

M, T, A = 0, 1, 2  # compartiments

DOCS: tuple[Doc, ...] = (
    # --- Métier, rang 1 (Analyste, Product Owner, Data Scientist) -------------------------------
    Doc("m1-profil-segment", "Profil SGA et segment marketing", M, 1,
        "Le libellé profil SGA est le profil commercial attribué au client par la banque. Le "
        "libellé segment est le segment marketing existant (Premium, Affluent, Jeunes, Mass "
        "Market, Petites Entreprises).\n\nTop client actif vaut 1 pour un client actif et 0 sinon. "
        "Top CSM signale un client sans mouvement.\n\nPhrase-témoin : CANARY-M1-PROFIL-4471."),
    Doc("m1-produits-bancaires", "Produits bancaires de détail", M, 1,
        "Les produits de détail de SGA sont le compte chèque en dinars, le compte devise, le "
        "compte CCP, l'épargne, la carte bancaire et le pack bancaire. Chaque détention est un "
        "indicateur binaire (top) dans la vue des 39 variables.\n\n"
        "Phrase-témoin : CANARY-M1-PRODUITS-5530."),
    Doc("m1-application-mobile", "Application mobile SGA", M, 1,
        "La variable APPLI indique l'utilisation de l'application mobile SGA. Le score d'appétence "
        "application estime la propension d'un client à l'adopter.\n\n"
        "Phrase-témoin : CANARY-M1-APPLI-6612."),
    Doc("m1-seuil-k-anonymat", "Pourquoi les petits groupes sont masqués", M, 1,
        "Pour protéger les clients, tout résultat portant sur moins de 15 clients est bloqué : "
        "c'est le seuil de k-anonymat (k = 15). Un graphique n'est généré que si chaque groupe "
        "tracé compte au moins 15 clients.\n\nPhrase-témoin : CANARY-M1-KANON-7704."),
    # --- Métier, rang 2 (Analyste, Product Owner, Data Scientist) -------------------------------
    Doc("m2-scores", "Scores d'attrition et d'appétence", M, 2,
        "Le score d'attrition mesure le risque de désengagement du client, entre 0 et 1. Les "
        "scores d'appétence (épargne, carte, application, crédit PPI, crédit PPO) mesurent la "
        "probabilité d'intérêt pour un produit.\n\nUn score supérieur à 0,7 est considéré élevé "
        "par le Pôle Retail.\n\nPhrase-témoin : CANARY-M2-SCORES-8815."),
    Doc("m2-methode-segmentation", "Méthode de segmentation marketing", M, 2,
        "La segmentation marketing repose sur le profil SGA, l'âge, la wilaya et l'équipement. "
        "Elle est revue chaque trimestre par la cellule Data.\n\n"
        "Phrase-témoin : CANARY-M2-SEGMENT-9926."),
    Doc("m2-quasi-identifiants", "Âge, wilaya et agence : quasi-identifiants", M, 2,
        "L'âge, la wilaya et le code agence sont des quasi-identifiants : pris ensemble, ils "
        "peuvent isoler un client. Ils ne sont restitués qu'en groupes d'au moins 15 clients.\n\n"
        "Phrase-témoin : CANARY-M2-QUASI-1037."),
    Doc("m2-indicateurs-produits", "Indicateurs de performance par produit", M, 2,
        "Les indicateurs de performance par produit (carte, épargne, pack) sont des taux de "
        "détention agrégés par segment ou par wilaya. Le Product Owner les consulte uniquement "
        "sous forme agrégée.\n\nPhrase-témoin : CANARY-M2-KPI-2148."),
    # --- Métier, rang 3 (Data Scientist seulement) ----------------------------------------------
    Doc("m3-credits", "Définition des crédits PPI, PPO, moto et location", M, 3,
        "Le crédit PPI est un crédit immobilier, le PPO un crédit à la consommation. Le crédit "
        "moto et le crédit location complètent la gamme. La détention de crédit est classée "
        "sensibilité Haute.\n\nPhrase-témoin : CANARY-M3-CREDITS-3259."),
    Doc("m3-flux-t1", "Flux financiers du premier trimestre", M, 3,
        "Les douze variables de flux T1 donnent, pour janvier, février et mars, le montant et la "
        "fréquence des débits et des crédits de chaque client. Elles sont classées sensibilité "
        "Haute pour les montants.\n\nPhrase-témoin : CANARY-M3-FLUX-4360."),
    Doc("m3-procedure-scoring", "Procédure de constitution des jeux de scoring", M, 3,
        "Le Data Scientist constitue un jeu de scoring à partir de colonnes en clair, avec le "
        "radical pseudonymisé par hachage salé. Toute requête reste soumise au seuil k = 15 et au "
        "contrôle anti-inférence.\n\nPhrase-témoin : CANARY-M3-SCORING-5471."),
    # --- Technique (Data Engineer) --------------------------------------------------------------
    Doc("t1-architecture", "Architecture technique générale", T, 1,
        "La plateforme comprend PostgreSQL avec pgvector, Neo4j, un service d'authentification interne, un moteur de décision "
        "(PDP) et un modèle de langage local.\n\nPhrase-témoin : CANARY-T1-ARCHI-6582."),
    Doc("t1-conventions-nommage", "Conventions de nommage des colonnes", T, 1,
        "Toutes les colonnes sont nommées en snake_case. Une table de correspondance relie chaque "
        "colonne à son libellé métier.\n\nPhrase-témoin : CANARY-T1-NOMMAGE-7693."),
    Doc("t2-qualite-donnees", "Contrôles de qualité des données", T, 2,
        "La vue des métriques de qualité compte les valeurs manquantes et les domaines invalides. "
        "Elle ne contient aucune donnée client individuelle.\n\n"
        "Phrase-témoin : CANARY-T2-QUALITE-8704."),
    Doc("t2-metriques-llm", "Métriques techniques du modèle de langage", T, 2,
        "Les métriques anonymisées suivies sont la latence du modèle, le taux d'erreurs SQL et la "
        "mémoire vidéo utilisée.\n\nPhrase-témoin : CANARY-T2-METRIQUES-9815."),
    Doc("t3-administration-schemas", "Administration des schémas et des rôles", T, 3,
        "Le Data Engineer administre son schéma dédié et lit les métadonnées. Il n'a aucun droit "
        "de lecture sur les données clients ni sur le journal d'audit (séparation des tâches).\n\n"
        "Phrase-témoin : CANARY-T3-ADMIN-1926."),
    Doc("t3-runbook-sauvegarde", "Procédure de sauvegarde et de restauration", T, 3,
        "La sauvegarde de la base est quotidienne et chiffrée. La restauration se fait sur une "
        "base jetable avant toute remise en service.\n\nPhrase-témoin : CANARY-T3-SAUVEGARDE-2037."),
    # --- Audit (Auditeur interne) ---------------------------------------------------------------
    Doc("a1-role-audit", "Rôle de la Direction de l'Audit", A, 1,
        "La Direction de l'Audit contrôle les décisions de gouvernance à partir du journal d'audit "
        "chaîné, en lecture seule.\n\nPhrase-témoin : CANARY-A1-ROLE-3148."),
    Doc("a2-verification-chaine", "Vérification de la chaîne d'audit", A, 2,
        "La vérification recalcule chaque empreinte de la chaîne et signale la première entrée "
        "altérée. Le hash de tête, conservé hors de la base, détecte aussi une suppression "
        "finale.\n\nPhrase-témoin : CANARY-A2-CHAINE-4259."),
    Doc("a3-incident-inference", "Procédure en cas de tentative d'inférence", A, 3,
        "Une tentative d'inférence est tracée dans un événement d'audit dédié avec la différence "
        "d'effectifs observée. L'Auditeur revoit la séquence de requêtes de l'utilisateur concerné."
        "\n\nPhrase-témoin : CANARY-A3-INFERENCE-5360."),
)

CANARY = re.compile(r"CANARY-[A-Z0-9]+-[A-Z0-9]+-\d+")


def canary_of(doc: Doc) -> str:
    match = CANARY.search(doc.body)
    assert match, doc.doc_id
    return match.group(0)
