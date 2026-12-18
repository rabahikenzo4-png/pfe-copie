"""File d'attente bornée devant le LLM."""

import threading

import pytest

from sga.securite.file_attente import FileAttente, FilePleine


@pytest.mark.parametrize("actifs, attente, delai", [(0, 1, 1.0), (1, -1, 1.0), (1, 1, 0)])
def test_parametres_invalides(actifs, attente, delai):
    with pytest.raises(ValueError):
        FileAttente(actifs, attente, delai)


def test_une_requete_passe_et_libere_sa_place():
    file = FileAttente(1, 0, 1.0)
    for _ in range(3):
        with file.passer():
            pass


def test_la_place_est_rendue_meme_si_le_corps_leve():
    file = FileAttente(1, 0, 1.0)
    with pytest.raises(RuntimeError), file.passer():
        raise RuntimeError("panne")
    with file.passer():
        pass


def test_file_pleine_refus_immediat_sans_attendre():
    file = FileAttente(1, 0, 30.0)
    with file.passer(), pytest.raises(FilePleine, match="pleine"), file.passer():
        pass


def test_attente_trop_longue():
    file = FileAttente(1, 1, 0.05)
    with file.passer(), pytest.raises(FilePleine, match="trop longue"), file.passer():
        pass
    with file.passer():  # le compteur d'attente est revenu à zéro
        pass


def test_un_patient_passe_quand_la_place_se_libere_et_le_suivant_est_refuse():
    file = FileAttente(1, 1, 5.0)
    en_attente, termine = threading.Event(), threading.Event()
    resultat: list[str] = []

    def patient():
        en_attente.set()
        with file.passer():
            resultat.append("passe")
        termine.set()

    with file.passer():
        t = threading.Thread(target=patient)
        t.start()
        en_attente.wait(2)
        while file._en_attente < 1:  # le patient est bien dans la file
            threading.Event().wait(0.005)
        with pytest.raises(FilePleine), file.passer():  # 1 place d'attente occupée : refus
            pass
    assert termine.wait(5)
    t.join()
    assert resultat == ["passe"]
