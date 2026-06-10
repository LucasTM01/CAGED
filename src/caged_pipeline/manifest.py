from __future__ import annotations

from datetime import datetime
from typing import Optional

import duckdb


DDL_MANIFESTO = """
CREATE TABLE IF NOT EXISTS manifesto_ingestao (
    ano              INTEGER NOT NULL,
    mes              INTEGER NOT NULL,
    fonte            VARCHAR NOT NULL,
    url_remota       VARCHAR,
    tamanho_remoto   BIGINT,
    mtime_remoto     TIMESTAMP,
    hash_arquivo     VARCHAR,
    status           VARCHAR NOT NULL DEFAULT 'pendente',
    linhas_ingeridas BIGINT,
    baixado_em       TIMESTAMP,
    ingerido_em      TIMESTAMP,
    PRIMARY KEY (ano, mes, fonte)
)
"""

DDL_FATO = """
CREATE TABLE IF NOT EXISTS fato_movimentacao (
    competencia_mov       DATE,
    competencia_dec       DATE,
    regiao                INTEGER,
    uf                    INTEGER,
    municipio             INTEGER,
    secao                 VARCHAR,
    subclasse             INTEGER,
    cbo2002_ocupacao      INTEGER,
    categoria             INTEGER,
    grau_instrucao        INTEGER,
    idade                 INTEGER,
    raca_cor              INTEGER,
    sexo                  INTEGER,
    tipo_empregador       INTEGER,
    tipo_estabelecimento  INTEGER,
    tipo_movimentacao     INTEGER,
    tipo_deficiencia      INTEGER,
    ind_trab_intermitente INTEGER,
    ind_trab_parcial      INTEGER,
    ind_aprendiz          INTEGER,
    ind_fora_prazo        INTEGER,
    salario               DOUBLE,
    valor_salario_fixo    DOUBLE,
    horas_contratuais     DOUBLE,
    tam_estab_jan         INTEGER,
    unidade_salario_codigo INTEGER,
    saldo_movimentacao    INTEGER,
    fonte                 VARCHAR,
    saldo_ajustado        INTEGER,
    competencia_ingestao  VARCHAR
)
"""

DDL_INDICES = [
    "CREATE INDEX IF NOT EXISTS idx_fato_mun_sub ON fato_movimentacao (municipio, subclasse)",
    "CREATE INDEX IF NOT EXISTS idx_fato_comp ON fato_movimentacao (competencia_mov)",
    "CREATE INDEX IF NOT EXISTS idx_fato_sub ON fato_movimentacao (subclasse)",
]


def init_db(conn: duckdb.DuckDBPyConnection) -> None:
    conn.execute(DDL_MANIFESTO)
    conn.execute(DDL_FATO)
    for idx in DDL_INDICES:
        conn.execute(idx)


def registrar_pendente(
    conn: duckdb.DuckDBPyConnection,
    ano: int,
    mes: int,
    fonte: str,
    url_remota: str,
    tamanho_remoto: Optional[int],
    mtime_remoto: Optional[datetime],
) -> None:
    conn.execute(
        """
        INSERT INTO manifesto_ingestao (ano, mes, fonte, url_remota, tamanho_remoto, mtime_remoto, status)
        VALUES (?, ?, ?, ?, ?, ?, 'pendente')
        ON CONFLICT (ano, mes, fonte) DO UPDATE SET
            url_remota     = excluded.url_remota,
            tamanho_remoto = excluded.tamanho_remoto,
            mtime_remoto   = excluded.mtime_remoto,
            status         = 'pendente'
        """,
        [ano, mes, fonte, url_remota, tamanho_remoto, mtime_remoto],
    )


def atualizar_status(
    conn: duckdb.DuckDBPyConnection,
    ano: int,
    mes: int,
    fonte: str,
    status: str,
    linhas_ingeridas: Optional[int] = None,
    hash_arquivo: Optional[str] = None,
) -> None:
    agora = datetime.now()
    if status == "baixado":
        conn.execute(
            "UPDATE manifesto_ingestao SET status=?, baixado_em=? WHERE ano=? AND mes=? AND fonte=?",
            [status, agora, ano, mes, fonte],
        )
    elif status == "ingerido":
        conn.execute(
            """UPDATE manifesto_ingestao
               SET status=?, ingerido_em=?, linhas_ingeridas=?, hash_arquivo=?
               WHERE ano=? AND mes=? AND fonte=?""",
            [status, agora, linhas_ingeridas, hash_arquivo, ano, mes, fonte],
        )
    elif status == "erro":
        conn.execute(
            "UPDATE manifesto_ingestao SET status=? WHERE ano=? AND mes=? AND fonte=?",
            [status, ano, mes, fonte],
        )


def precisa_reprocessar(
    conn: duckdb.DuckDBPyConnection,
    ano: int,
    mes: int,
    fonte: str,
    tamanho_remoto: Optional[int],
    mtime_remoto: Optional[datetime],
    force: bool = False,
) -> bool:
    if force:
        return True
    row = conn.execute(
        "SELECT status, tamanho_remoto, mtime_remoto FROM manifesto_ingestao WHERE ano=? AND mes=? AND fonte=?",
        [ano, mes, fonte],
    ).fetchone()
    if row is None:
        return True
    status, tam_local, mtime_local = row
    if status != "ingerido":
        return True
    if tamanho_remoto is not None and tam_local != tamanho_remoto:
        return True
    if mtime_remoto is not None and mtime_local != mtime_remoto:
        return True
    return False


def consultar_manifesto(conn: duckdb.DuckDBPyConnection) -> list[dict]:
    rows = conn.execute(
        """
        SELECT ano, mes, fonte, status, linhas_ingeridas, ingerido_em, tamanho_remoto
        FROM manifesto_ingestao
        ORDER BY ano, mes, fonte
        """
    ).fetchall()
    cols = ["ano", "mes", "fonte", "status", "linhas_ingeridas", "ingerido_em", "tamanho_remoto"]
    return [dict(zip(cols, r)) for r in rows]
