from __future__ import annotations

from datetime import datetime

import duckdb
import pytest

from caged_pipeline.manifest import (
    init_db,
    registrar_pendente,
    atualizar_status,
    precisa_reprocessar,
    consultar_manifesto,
)


@pytest.fixture
def conn():
    con = duckdb.connect(":memory:")
    init_db(con)
    yield con
    con.close()


def test_precisa_reprocessar_sem_registro(conn):
    assert precisa_reprocessar(conn, 2024, 1, "MOV", 1000, None) is True


def test_precisa_reprocessar_apos_ingestao_sem_mudanca(conn):
    registrar_pendente(conn, 2024, 1, "MOV", "ftp://x", 1000, None)
    atualizar_status(conn, 2024, 1, "MOV", "ingerido", 500)
    # simula que o tamanho remoto é o mesmo
    conn.execute("UPDATE manifesto_ingestao SET tamanho_remoto=1000 WHERE ano=2024 AND mes=1 AND fonte='MOV'")
    assert precisa_reprocessar(conn, 2024, 1, "MOV", 1000, None) is False


def test_precisa_reprocessar_tamanho_diferente(conn):
    registrar_pendente(conn, 2024, 1, "MOV", "ftp://x", 1000, None)
    atualizar_status(conn, 2024, 1, "MOV", "ingerido", 500)
    conn.execute("UPDATE manifesto_ingestao SET tamanho_remoto=1000 WHERE ano=2024 AND mes=1 AND fonte='MOV'")
    assert precisa_reprocessar(conn, 2024, 1, "MOV", 2000, None) is True


def test_precisa_reprocessar_force(conn):
    registrar_pendente(conn, 2024, 1, "MOV", "ftp://x", 1000, None)
    atualizar_status(conn, 2024, 1, "MOV", "ingerido", 500)
    conn.execute("UPDATE manifesto_ingestao SET tamanho_remoto=1000 WHERE ano=2024 AND mes=1 AND fonte='MOV'")
    assert precisa_reprocessar(conn, 2024, 1, "MOV", 1000, None, force=True) is True


def test_precisa_reprocessar_status_pendente(conn):
    registrar_pendente(conn, 2024, 1, "MOV", "ftp://x", 1000, None)
    # status = pendente, deve reprocessar mesmo sem mudança
    assert precisa_reprocessar(conn, 2024, 1, "MOV", 1000, None) is True


def test_transicao_status(conn):
    registrar_pendente(conn, 2024, 1, "MOV", "ftp://x", 500, None)
    row = conn.execute(
        "SELECT status FROM manifesto_ingestao WHERE ano=2024 AND mes=1 AND fonte='MOV'"
    ).fetchone()
    assert row[0] == "pendente"

    atualizar_status(conn, 2024, 1, "MOV", "baixado")
    row = conn.execute(
        "SELECT status FROM manifesto_ingestao WHERE ano=2024 AND mes=1 AND fonte='MOV'"
    ).fetchone()
    assert row[0] == "baixado"

    atualizar_status(conn, 2024, 1, "MOV", "ingerido", linhas_ingeridas=1000)
    row = conn.execute(
        "SELECT status, linhas_ingeridas FROM manifesto_ingestao WHERE ano=2024 AND mes=1 AND fonte='MOV'"
    ).fetchone()
    assert row[0] == "ingerido"
    assert row[1] == 1000


def test_consultar_manifesto_retorna_lista(conn):
    registrar_pendente(conn, 2024, 1, "MOV", "ftp://x", 100, None)
    registrar_pendente(conn, 2024, 1, "FOR", "ftp://y", 50, None)
    resultado = consultar_manifesto(conn)
    assert len(resultado) == 2
    assert resultado[0]["fonte"] in ("MOV", "FOR")


def test_registrar_pendente_upsert(conn):
    registrar_pendente(conn, 2024, 1, "MOV", "ftp://v1", 100, None)
    registrar_pendente(conn, 2024, 1, "MOV", "ftp://v2", 200, None)  # upsert
    row = conn.execute(
        "SELECT tamanho_remoto FROM manifesto_ingestao WHERE ano=2024 AND mes=1 AND fonte='MOV'"
    ).fetchone()
    assert row[0] == 200
    count = conn.execute("SELECT COUNT(*) FROM manifesto_ingestao").fetchone()[0]
    assert count == 1  # não duplicou
