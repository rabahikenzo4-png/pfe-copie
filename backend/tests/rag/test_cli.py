from sga.rag.cli import main


def test_a_blanc_valide_le_corpus_sans_base(capsys):
    assert main(["ingerer", "--a-blanc"]) == 0
    assert "40 documents" in capsys.readouterr().out


def test_corpus_invalide_donne_une_erreur_propre(tmp_path, capsys):
    (tmp_path / "x.md").write_text("pas d'en-tête", encoding="utf-8")
    assert main(["ingerer", "--a-blanc", "--dossier", str(tmp_path)]) == 1
    assert "Erreur" in capsys.readouterr().err
