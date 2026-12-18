import io
from dataclasses import replace

from sga.audit.__main__ import main, run
from sga.audit.chain import verify_chain

from .test_chain import make_store


def out_of(command, entries, expect=None):
    buf = io.StringIO()
    code = run(command, entries, expect, buf)
    return code, buf.getvalue().strip()


def test_verify_ok():
    store = make_store(3)
    code, text = out_of("verify", store.entries())
    assert code == 0 and text.startswith("OK : 3 entrées")


def test_verify_alteration_indique_la_premiere_entree():
    entries = list(make_store(4).entries())
    entries[1] = replace(entries[1], payload="{}")
    code, text = out_of("verify", entries)
    assert code == 1 and text == "ALTÉRATION détectée à seq=2 : hash_mismatch"


def test_verify_expect_head():
    store = make_store(3)
    head = verify_chain(store.entries()).head
    assert out_of("verify", store.entries(), head)[0] == 0
    code, text = out_of("verify", list(store.entries())[:2], head)
    assert code == 1 and text == "ALTÉRATION détectée : head_mismatch"


def test_head_affiche_le_nombre_d_entrees_et_le_hash():
    store = make_store(3)
    code, text = out_of("head", store.entries())
    assert code == 0 and text == f"3 {verify_chain(store.entries()).head}"


def test_head_sur_chaine_alteree_echoue():
    entries = list(make_store(3).entries())
    entries[0] = replace(entries[0], payload="{}")
    assert out_of("head", entries)[0] == 1


def test_main_sans_dsn(monkeypatch, capsys):
    monkeypatch.delenv("SGA_AUDITOR_DSN", raising=False)
    assert main(["verify"]) == 2
    assert "DSN manquant" in capsys.readouterr().err


def test_main_connexion_impossible(capsys):
    assert main(["verify", "--dsn", "postgresql://x:y@127.0.0.1:1/z?connect_timeout=2"]) == 2
    assert "Erreur PostgreSQL" in capsys.readouterr().err
