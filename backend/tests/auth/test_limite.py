"""Limite de débit par clé, fenêtre glissante."""

from sga.auth.limite import LimiteDebit


def test_quota_puis_refus_puis_reprise_apres_la_fenetre():
    limite = LimiteDebit(maximum=3, fenetre=60.0)
    assert [limite.autoriser("ip", t) for t in (0, 1, 2)] == [True, True, True]
    assert limite.autoriser("ip", 3) is False
    assert limite.autoriser("ip", 59.9) is False
    assert limite.autoriser("ip", 60.0) is True  # le premier appel sort de la fenêtre


def test_les_cles_sont_independantes():
    limite = LimiteDebit(1, 60.0)
    assert limite.autoriser("a", 0) and limite.autoriser("b", 0)
    assert not limite.autoriser("a", 1) and not limite.autoriser("b", 1)


def test_un_refus_ne_consomme_pas_de_quota():
    limite = LimiteDebit(1, 10.0)
    assert limite.autoriser("a", 0)
    assert not limite.autoriser("a", 5) and not limite.autoriser("a", 9)
    assert limite.autoriser("a", 10)  # le refus de t=5 n'a pas décalé la fenêtre


def test_la_memoire_est_bornee():
    limite = LimiteDebit(1, 10.0, cles_max=3)
    for i in range(3):
        limite.autoriser(f"ip{i}", 0)
    assert limite.autoriser("nouvelle", 100)  # purge des clés échues avant d'en ajouter une
    assert set(limite._passages) == {"nouvelle"}
