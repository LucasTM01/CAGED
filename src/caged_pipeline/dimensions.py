from __future__ import annotations

import httpx
import duckdb
from rich.console import Console

console = Console()

IBGE_MUNICIPIOS_URL = "https://servicodados.ibge.gov.br/api/v1/localidades/municipios"
IBGE_CNAE_URL = "https://servicodados.ibge.gov.br/api/v2/cnae/subclasses"

_TIMEOUT = 30
_RETRIES = 3


def _get_json(url: str) -> list | dict:
    for i in range(_RETRIES):
        try:
            resp = httpx.get(url, timeout=_TIMEOUT, follow_redirects=True)
            resp.raise_for_status()
            return resp.json()
        except httpx.HTTPError as e:
            if i < _RETRIES - 1:
                import time
                time.sleep(2 ** i)
            else:
                raise


def build_municipios(conn: duckdb.DuckDBPyConnection) -> int:
    console.print("[dim]Baixando municípios do IBGE...[/dim]")
    dados = _get_json(IBGE_MUNICIPIOS_URL)

    registros = []
    for m in dados:
        codigo = int(m["id"])
        nome = m["nome"]
        uf_sigla = m.get("microrregiao", {}).get("mesorregiao", {}).get("UF", {}).get("sigla", "")
        uf_id = m.get("microrregiao", {}).get("mesorregiao", {}).get("UF", {}).get("id", None)
        regiao_sigla = m.get("microrregiao", {}).get("mesorregiao", {}).get("UF", {}).get("regiao", {}).get("sigla", "")
        registros.append((codigo, nome, uf_sigla, uf_id, regiao_sigla))

    conn.execute("CREATE OR REPLACE TABLE dim_municipio (codigo_ibge INTEGER, nome VARCHAR, uf VARCHAR, uf_id INTEGER, regiao VARCHAR)")
    conn.executemany("INSERT INTO dim_municipio VALUES (?, ?, ?, ?, ?)", registros)
    console.print(f"[green]dim_municipio:[/green] {len(registros)} municípios carregados.")
    return len(registros)


def build_cnae(conn: duckdb.DuckDBPyConnection) -> int:
    console.print("[dim]Baixando subclasses CNAE do IBGE...[/dim]")
    dados = _get_json(IBGE_CNAE_URL)

    registros = []
    for s in dados:
        subclasse_str = s.get("id", "").replace(".", "").replace("-", "").replace("/", "")
        try:
            subclasse = int(subclasse_str)
        except ValueError:
            continue
        descricao = s.get("descricao", "")
        classe = s.get("classe", {}).get("id", "") if s.get("classe") else ""
        grupo = s.get("classe", {}).get("grupo", {}).get("id", "") if s.get("classe") else ""
        divisao = s.get("classe", {}).get("grupo", {}).get("divisao", {}).get("id", "") if s.get("classe") else ""
        secao = s.get("classe", {}).get("grupo", {}).get("divisao", {}).get("secao", {}).get("id", "") if s.get("classe") else ""
        registros.append((subclasse, descricao, classe, grupo, divisao, secao))

    conn.execute("CREATE OR REPLACE TABLE dim_cnae (subclasse INTEGER, descricao VARCHAR, classe VARCHAR, grupo VARCHAR, divisao VARCHAR, secao VARCHAR)")
    conn.executemany("INSERT INTO dim_cnae VALUES (?, ?, ?, ?, ?, ?)", registros)
    console.print(f"[green]dim_cnae:[/green] {len(registros)} subclasses carregadas.")
    return len(registros)


def build_cbo(conn: duckdb.DuckDBPyConnection) -> int:
    console.print("[dim]Construindo dim_cbo (tabela vazia — fonte CBO MTE não disponível via API).[/dim]")
    conn.execute("CREATE OR REPLACE TABLE dim_cbo (codigo INTEGER, titulo VARCHAR)")
    console.print("[yellow]dim_cbo:[/yellow] criada vazia. Para popular, importe manualmente a tabela CBO do MTE.")
    return 0


def build_all(conn: duckdb.DuckDBPyConnection, force: bool = False) -> None:
    tabelas_existentes = {r[0] for r in conn.execute("SHOW TABLES").fetchall()}

    if "dim_municipio" not in tabelas_existentes or force:
        build_municipios(conn)
    else:
        console.print("[dim]dim_municipio já existe. Use --force para recriar.[/dim]")

    if "dim_cnae" not in tabelas_existentes or force:
        build_cnae(conn)
    else:
        console.print("[dim]dim_cnae já existe. Use --force para recriar.[/dim]")

    if "dim_cbo" not in tabelas_existentes or force:
        build_cbo(conn)
    else:
        console.print("[dim]dim_cbo já existe.[/dim]")
