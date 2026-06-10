from __future__ import annotations

import hashlib
from pathlib import Path

import polars as pl

# Mapeamento de nomes originais (lowercase, sem espaços) -> snake_case
# Chaves confirmadas a partir dos bytes reais dos arquivos CAGED (UTF-8).
# Colunas extras dos arquivos EXC (competênciaexc, indicadordeexclusão,
# origemdainformação) são ignoradas pelo select final — não precisam de entry aqui.
COLMAP: dict[str, str] = {
    # --- chaves com acentos exatos dos arquivos ---
    "compet\xeanciamov": "competencia_mov",        # competênciamov
    "compet\xeanciadec": "competencia_dec",        # competênciadec
    "regi\xe3o": "regiao",                         # região
    "uf": "uf",
    "munic\xedpio": "municipio",                   # município
    "se\xe7\xe3o": "secao",                        # seção
    "subclasse": "subclasse",
    "saldomovimenta\xe7\xe3o": "saldo_movimentacao",  # saldomovimentação
    "cbo2002ocupa\xe7\xe3o": "cbo2002_ocupacao",   # cbo2002ocupação
    "categoria": "categoria",
    "graudeinstru\xe7\xe3o": "grau_instrucao",     # graudeinstrução
    "idade": "idade",
    "horascontratuais": "horas_contratuais",
    "ra\xe7acor": "raca_cor",                      # raçacor
    "sexo": "sexo",
    "tipoempregador": "tipo_empregador",
    "tipoestabelecimento": "tipo_estabelecimento",
    "tipomovimenta\xe7\xe3o": "tipo_movimentacao", # tipomovimentação
    "tipodedefici\xeancia": "tipo_deficiencia",    # tipodedeficiência
    "indtrabintermitente": "ind_trab_intermitente",
    "indtrabparcial": "ind_trab_parcial",
    "sal\xe1rio": "salario",                       # salário
    "tamestabjan": "tam_estab_jan",
    "indicadoraprendiz": "ind_aprendiz",           # nome real (não "indaprendiz")
    "indicadordeforadoprazo": "ind_fora_prazo",    # nome real (não "indforadoprazo")
    "unidadesal\xe1rioc\xf3digo": "unidade_salario_codigo",  # unidadesaláriocódigo
    "valorsal\xe1riofixo": "valor_salario_fixo",   # valorsaláriofixo (não "valorsaláriofix")
    # --- fallbacks sem acento (versões alternativas que podem aparecer) ---
    "competenciamov": "competencia_mov",
    "competenciadec": "competencia_dec",
    "regiao": "regiao",
    "municipio": "municipio",
    "secao": "secao",
    "saldomovimentacao": "saldo_movimentacao",
    "cbo2002ocupacao": "cbo2002_ocupacao",
    "graudeinstrucao": "grau_instrucao",
    "racor": "raca_cor",
    "racaocor": "raca_cor",
    "tipomovimentacao": "tipo_movimentacao",
    "tipodedeficiencia": "tipo_deficiencia",
    "salario": "salario",
    "indaprendiz": "ind_aprendiz",
    "indforadoprazo": "ind_fora_prazo",
    "unidadesalariocodigo": "unidade_salario_codigo",
    "valorsalariofixo": "valor_salario_fixo",
}

# Schema esperado na tabela fato (ordem e tipos)
SCHEMA_DESTINO = {
    "competencia_mov": pl.Date,
    "competencia_dec": pl.Date,
    "regiao": pl.Int32,
    "uf": pl.Int32,
    "municipio": pl.Int32,
    "secao": pl.String,
    "subclasse": pl.Int32,
    "cbo2002_ocupacao": pl.Int32,
    "categoria": pl.Int32,
    "grau_instrucao": pl.Int32,
    "idade": pl.Int32,
    "raca_cor": pl.Int32,
    "sexo": pl.Int32,
    "tipo_empregador": pl.Int32,
    "tipo_estabelecimento": pl.Int32,
    "tipo_movimentacao": pl.Int32,
    "tipo_deficiencia": pl.Int32,
    "ind_trab_intermitente": pl.Int32,
    "ind_trab_parcial": pl.Int32,
    "ind_aprendiz": pl.Int32,
    "ind_fora_prazo": pl.Int32,
    "salario": pl.Float64,
    "valor_salario_fixo": pl.Float64,
    "horas_contratuais": pl.Float64,
    "tam_estab_jan": pl.Int32,
    "unidade_salario_codigo": pl.Int32,
    "saldo_movimentacao": pl.Int32,
}


def _normalizar_nome_col(nome: str) -> str:
    """Remove espaços, converte para lowercase e aplica COLMAP."""
    chave = nome.strip().lower().replace(" ", "").replace("﻿", "")
    return COLMAP.get(chave, chave)


def _aaaamm_para_date(col: pl.Expr) -> pl.Expr:
    """Converte coluna AAAAMM (int ou str) para Date (primeiro dia do mês)."""
    s = col.cast(pl.String)
    return pl.concat_str([s.str.slice(0, 4), pl.lit("-"), s.str.slice(4, 2), pl.lit("-01")]).str.to_date("%Y-%m-%d")


def sha256_arquivo(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for bloco in iter(lambda: f.read(8192), b""):
            h.update(bloco)
    return h.hexdigest()


def parsear(txt_path: Path, fonte: str, competencia_ingestao: str) -> pl.LazyFrame:
    lf = pl.scan_csv(
        txt_path,
        separator=";",
        encoding="utf8",
        infer_schema_length=0,  # tudo como string para normalizar antes do cast
        truncate_ragged_lines=True,
        ignore_errors=True,
    )

    # normalizar nomes de colunas
    schema = lf.collect_schema()
    colunas_originais = schema.names()
    rename_map = {c: _normalizar_nome_col(c) for c in colunas_originais}
    lf = lf.rename(rename_map)

    # atualizar schema após rename para verificações subsequentes
    cols_atuais = set(lf.collect_schema().names())

    # trocar vírgula decimal por ponto em colunas numéricas string
    for col_nome in ["salario", "valor_salario_fixo", "horas_contratuais"]:
        if col_nome in cols_atuais:
            lf = lf.with_columns(
                pl.col(col_nome).str.replace(",", ".", literal=True)
            )

    # colunas de competência: AAAAMM -> Date
    for col_comp in ["competencia_mov", "competencia_dec"]:
        if col_comp in cols_atuais:
            lf = lf.with_columns(
                _aaaamm_para_date(pl.col(col_comp)).alias(col_comp)
            )

    # casts para o schema destino
    casts = []
    for col_nome, tipo in SCHEMA_DESTINO.items():
        if col_nome in cols_atuais and col_nome not in ("competencia_mov", "competencia_dec"):
            casts.append(pl.col(col_nome).cast(tipo, strict=False))
    if casts:
        lf = lf.with_columns(casts)

    # adicionar colunas calculadas
    lf = lf.with_columns([
        pl.lit(fonte).alias("fonte"),
        pl.lit(competencia_ingestao).alias("competencia_ingestao"),
    ])

    lf = lf.with_columns(
        pl.when(pl.col("fonte") == "EXC")
        .then(-pl.col("saldo_movimentacao"))
        .otherwise(pl.col("saldo_movimentacao"))
        .alias("saldo_ajustado")
    )

    # selecionar apenas as colunas do schema destino + extras
    colunas_finais = list(SCHEMA_DESTINO.keys()) + ["fonte", "saldo_ajustado", "competencia_ingestao"]
    cols_final = set(lf.collect_schema().names())
    colunas_presentes = [c for c in colunas_finais if c in cols_final]
    lf = lf.select(colunas_presentes)

    return lf
