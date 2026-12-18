"""D4 : le pseudonyme du radical est un vrai HMAC-SHA256 (pgcrypto), calculable côté Python."""

import hashlib
import hmac

import pytest

from sga.tools.sql_guard import guard

from ..tools.helpers import DS, allowed_for

pytestmark = pytest.mark.integration
KEY = "Zq8_fT0wLm3-VxNc7b1YQe5RkJ2uHsPd"


def _pseudo(radical: str, key: str) -> str:
    return hmac.new(key.encode(), radical.strip().encode(), hashlib.sha256).hexdigest()[:16]


def test_le_pseudonyme_postgres_est_le_hmac_sha256_de_python(pg_data_dsn):
    import psycopg

    guarded = guard(
        "SELECT radical, age FROM v_clients_39_vars LIMIT 20", allowed_for(DS), hmac_key=KEY
    )
    with psycopg.connect(pg_data_dsn) as conn:
        clear = conn.execute("SELECT radical FROM v_clients_39_vars LIMIT 20").fetchall()
        hashed = conn.execute(guarded.sql).fetchall()
    assert len(hashed) == 20
    assert {_pseudo(r[0], KEY) for r in clear} == {row[0] for row in hashed}


def test_une_autre_cle_donne_d_autres_pseudonymes_et_le_sel_connu_ne_suffit_plus(pg_data_dsn):
    import psycopg

    sql = "SELECT radical FROM v_clients_39_vars ORDER BY radical LIMIT 5"
    with psycopg.connect(pg_data_dsn) as conn:
        first = conn.execute(guard(sql, allowed_for(DS), hmac_key=KEY).sql).fetchall()
        other = conn.execute(guard(sql, allowed_for(DS), hmac_key=KEY[::-1]).sql).fetchall()
        radicals = conn.execute("SELECT radical FROM v_clients_39_vars ORDER BY radical LIMIT 5")
        radicals = [r[0] for r in radicals.fetchall()]
    assert first != other
    # Un dictionnaire sans la clé (SHA256 simple du radical) ne retrouve rien.
    plain = {hashlib.sha256(r.strip().encode()).hexdigest()[:16] for r in radicals}
    assert plain.isdisjoint({row[0] for row in first})
