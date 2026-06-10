from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Optional

import duckdb
import polars as pl

from .manifest import atualizar_status


def ingerir(
    conn: duckdb.DuckDBPyConnection,
    lazy_frame: pl.LazyFrame,
    ano: int,
    mes: int,
    fonte: str,
    hash_arquivo: Optional[str] = None,
) -> int:
    """
    Ingere um LazyFrame na tabela fato_movimentacao de forma idempotente.
    Apaga as linhas existentes para (competencia_mov do mês, fonte) antes de inserir.
    Retorna o número de linhas inseridas.
    """
    data_inicio = f"{ano}-{mes:02d}-01"

    # Para arquivos grandes, materializa em parquet temporário antes de inserir
    with tempfile.NamedTemporaryFile(suffix=".parquet", delete=False) as tmp:
        tmp_path = Path(tmp.name)

    try:
        lazy_frame.sink_parquet(tmp_path)

        conn.execute("BEGIN")
        try:
            # competencia_mov é sempre o primeiro dia do mês, então igualdade exata é suficiente
            conn.execute(
                "DELETE FROM fato_movimentacao WHERE competencia_mov = CAST(? AS DATE) AND fonte = ?",
                [data_inicio, fonte],
            )

            # BY NAME: match por nome de coluna; colunas ausentes ficam NULL
            conn.execute(
                f"INSERT INTO fato_movimentacao BY NAME SELECT * FROM read_parquet('{tmp_path.as_posix()}')"
            )

            linhas = conn.execute(
                "SELECT COUNT(*) FROM fato_movimentacao WHERE competencia_mov = CAST(? AS DATE) AND fonte = ?",
                [data_inicio, fonte],
            ).fetchone()[0]

            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise

    finally:
        tmp_path.unlink(missing_ok=True)

    atualizar_status(conn, ano, mes, fonte, "ingerido", linhas, hash_arquivo)
    return linhas


def contar_linhas(
    conn: duckdb.DuckDBPyConnection, ano: int, mes: int, fonte: str
) -> int:
    data_inicio = f"{ano}-{mes:02d}-01"
    row = conn.execute(
        "SELECT COUNT(*) FROM fato_movimentacao WHERE competencia_mov = CAST(? AS DATE) AND fonte = ?",
        [data_inicio, fonte],
    ).fetchone()
    return row[0] if row else 0
