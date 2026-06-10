from __future__ import annotations

import polars as pl
import pytest

import duckdb

from caged_pipeline.manifest import init_db
from caged_pipeline.load import ingerir, contar_linhas


def _make_frame(fonte: str, n: int = 5, ano: int = 2024, mes: int = 1) -> pl.LazyFrame:
    """Cria um DataFrame mínimo compatível com o schema de fato_movimentacao."""
    import datetime

    data = {
        "competencia_mov": [datetime.date(ano, mes, 1)] * n,
        "competencia_dec": [datetime.date(ano, mes, 1)] * n,
        "regiao": [3] * n,
        "uf": [35] * n,
        "municipio": [3550308] * n,
        "secao": ["C"] * n,
        "subclasse": [2711000] * n,
        "cbo2002_ocupacao": [716210] * n,
        "categoria": [10] * n,
        "grau_instrucao": [7] * n,
        "idade": [30] * n,
        "raca_cor": [1] * n,
        "sexo": [1] * n,
        "tipo_empregador": [3] * n,
        "tipo_estabelecimento": [1] * n,
        "tipo_movimentacao": [10] * n,
        "tipo_deficiencia": [0] * n,
        "ind_trab_intermitente": [0] * n,
        "ind_trab_parcial": [0] * n,
        "ind_aprendiz": [0] * n,
        "ind_fora_prazo": [0] * n,
        "salario": [3000.0] * n,
        "valor_salario_fixo": [3000.0] * n,
        "horas_contratuais": [44.0] * n,
        "tam_estab_jan": [5] * n,
        "unidade_salario_codigo": [1] * n,
        "saldo_movimentacao": [1] * n,
        "fonte": [fonte] * n,
        "saldo_ajustado": [-1 if fonte == "EXC" else 1] * n,
        "competencia_ingestao": ["202401"] * n,
    }
    return pl.DataFrame(data).lazy()


@pytest.fixture
def conn():
    con = duckdb.connect(":memory:")
    init_db(con)
    yield con
    con.close()


def test_ingerir_duas_vezes_nao_duplica(conn):
    lf = _make_frame("MOV", n=10)
    ingerir(conn, lf, 2024, 1, "MOV")
    contagem1 = contar_linhas(conn, 2024, 1, "MOV")

    lf2 = _make_frame("MOV", n=10)
    ingerir(conn, lf2, 2024, 1, "MOV")
    contagem2 = contar_linhas(conn, 2024, 1, "MOV")

    assert contagem1 == 10
    assert contagem2 == 10  # não duplicou


def test_ingerir_fontes_distintas_isoladas(conn):
    ingerir(conn, _make_frame("MOV", n=5), 2024, 1, "MOV")
    ingerir(conn, _make_frame("FOR", n=3), 2024, 1, "FOR")
    ingerir(conn, _make_frame("EXC", n=2), 2024, 1, "EXC")

    assert contar_linhas(conn, 2024, 1, "MOV") == 5
    assert contar_linhas(conn, 2024, 1, "FOR") == 3
    assert contar_linhas(conn, 2024, 1, "EXC") == 2

    # reingerir MOV não afeta FOR nem EXC
    ingerir(conn, _make_frame("MOV", n=7), 2024, 1, "MOV")
    assert contar_linhas(conn, 2024, 1, "MOV") == 7
    assert contar_linhas(conn, 2024, 1, "FOR") == 3
    assert contar_linhas(conn, 2024, 1, "EXC") == 2


def test_saldo_ajustado_exc_negativo(conn):
    ingerir(conn, _make_frame("EXC", n=3), 2024, 1, "EXC")
    rows = conn.execute(
        "SELECT saldo_movimentacao, saldo_ajustado FROM fato_movimentacao WHERE fonte='EXC'"
    ).fetchall()
    assert len(rows) == 3
    for saldo_mov, saldo_adj in rows:
        assert saldo_adj == -saldo_mov


def test_ingerir_meses_distintos_isolados(conn):
    ingerir(conn, _make_frame("MOV", n=5, ano=2024, mes=1), 2024, 1, "MOV")
    ingerir(conn, _make_frame("MOV", n=8, ano=2024, mes=2), 2024, 2, "MOV")

    assert contar_linhas(conn, 2024, 1, "MOV") == 5
    assert contar_linhas(conn, 2024, 2, "MOV") == 8

    # reingerir jan não afeta fev
    ingerir(conn, _make_frame("MOV", n=6, ano=2024, mes=1), 2024, 1, "MOV")
    assert contar_linhas(conn, 2024, 1, "MOV") == 6
    assert contar_linhas(conn, 2024, 2, "MOV") == 8
