from __future__ import annotations

import io
import tempfile
from pathlib import Path

import polars as pl
import pytest

from caged_pipeline.parse import parsear, _normalizar_nome_col, COLMAP


CSV_MOCK = """\
competênciaMov;competênciaDec;região;uf;município;seção;subclasse;cbo2002Ocupação;categoria;grauDeInstrução;idade;raçaCor;sexo;tipoEmpregador;tipoEstabelecimento;tipoMovimentação;tipoDeDeficiência;indTrabIntermitente;indTrabParcial;indAprendiz;indForaDoPrazo;salário;valorSaláRioFix;horasContratuais;tamEstabJan;unidadeSalárioCódigo;saldoMovimentação
202401;202401;3;35;3550308;C;2711000;716210;10;7;35;2;1;3;1;10;0;0;0;0;0;3500,00;3500,00;44;5;1;1
202401;202401;3;35;3550308;C;2711000;716210;10;7;28;1;2;3;1;20;0;0;0;0;0;2800,00;2800,00;44;5;1;-1
"""

CSV_MOCK_EXC = """\
competênciaMov;competênciaDec;região;uf;município;seção;subclasse;cbo2002Ocupação;categoria;grauDeInstrução;idade;raçaCor;sexo;tipoEmpregador;tipoEstabelecimento;tipoMovimentação;tipoDeDeficiência;indTrabIntermitente;indTrabParcial;indAprendiz;indForaDoPrazo;salário;valorSaláRioFix;horasContratuais;tamEstabJan;unidadeSalárioCódigo;saldoMovimentação
202401;202401;3;35;3550308;C;2711000;716210;10;7;35;2;1;3;1;10;0;0;0;0;0;3500,00;3500,00;44;5;1;1
"""


def _escrever_csv(conteudo: str) -> Path:
    tmp = tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", suffix=".txt", delete=False)
    tmp.write(conteudo)
    tmp.flush()
    tmp.close()
    return Path(tmp.name)


def test_normalizar_nomes_acentuados():
    assert _normalizar_nome_col("competênciaMov") == "competencia_mov"
    assert _normalizar_nome_col("município") == "municipio"
    assert _normalizar_nome_col("raçaCor") == "raca_cor"
    assert _normalizar_nome_col("saldoMovimentação") == "saldo_movimentacao"


def test_parsear_colunas_normalizadas():
    path = _escrever_csv(CSV_MOCK)
    try:
        lf = parsear(path, fonte="MOV", competencia_ingestao="202401")
        df = lf.collect()
        assert "competencia_mov" in df.columns
        assert "municipio" in df.columns
        assert "saldo_movimentacao" in df.columns
        assert "saldo_ajustado" in df.columns
        assert "fonte" in df.columns
        assert "competencia_ingestao" in df.columns
    finally:
        path.unlink()


def test_competencia_convertida_para_date():
    path = _escrever_csv(CSV_MOCK)
    try:
        df = parsear(path, fonte="MOV", competencia_ingestao="202401").collect()
        import polars as pl
        assert df["competencia_mov"].dtype == pl.Date
        assert str(df["competencia_mov"][0]) == "2024-01-01"
    finally:
        path.unlink()


def test_virgula_decimal_convertida():
    path = _escrever_csv(CSV_MOCK)
    try:
        df = parsear(path, fonte="MOV", competencia_ingestao="202401").collect()
        assert df["salario"][0] == pytest.approx(3500.0)
    finally:
        path.unlink()


def test_saldo_ajustado_mov_igual_saldo():
    path = _escrever_csv(CSV_MOCK)
    try:
        df = parsear(path, fonte="MOV", competencia_ingestao="202401").collect()
        assert df["saldo_ajustado"][0] == df["saldo_movimentacao"][0]
    finally:
        path.unlink()


def test_saldo_ajustado_exc_invertido():
    path = _escrever_csv(CSV_MOCK_EXC)
    try:
        df = parsear(path, fonte="EXC", competencia_ingestao="202401").collect()
        # saldo_movimentacao = 1, saldo_ajustado deve ser -1
        assert df["saldo_ajustado"][0] == -df["saldo_movimentacao"][0]
        assert df["saldo_ajustado"][0] == -1
    finally:
        path.unlink()


def test_coluna_fonte_preenchida():
    path = _escrever_csv(CSV_MOCK)
    try:
        df = parsear(path, fonte="FOR", competencia_ingestao="202401").collect()
        assert (df["fonte"] == "FOR").all()
    finally:
        path.unlink()
