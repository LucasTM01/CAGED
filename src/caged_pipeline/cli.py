from __future__ import annotations

import sys
from datetime import datetime, date
from pathlib import Path
from typing import Optional

import duckdb
import typer
from rich.console import Console
from rich.progress import Progress, SpinnerColumn, BarColumn, TextColumn, TimeElapsedColumn
from rich.table import Table

from .config import (
    DB_PATH,
    FONTES,
    ANO_INICIAL,
    LOOKBACK_MESES_DEFAULT,
    raw_dir_mes,
)
from .manifest import init_db, registrar_pendente, atualizar_status, precisa_reprocessar, consultar_manifesto
from . import ftp_client
from .extract import extrair
from .parse import parsear, sha256_arquivo
from .load import ingerir

app = typer.Typer(help="Pipeline de microdados do Novo CAGED")
console = Console()


def _abrir_conn() -> duckdb.DuckDBPyConnection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = duckdb.connect(str(DB_PATH))
    init_db(conn)
    return conn


def _parse_aaaamm(valor: str) -> tuple[int, int]:
    """Converte '2024-01' ou '202401' para (2024, 1)."""
    valor = valor.replace("-", "")
    if len(valor) != 6:
        raise typer.BadParameter(f"Formato inválido: {valor!r}. Use AAAA-MM ou AAAAMM.")
    return int(valor[:4]), int(valor[4:])


def _ultimo_mes_disponivel() -> tuple[int, int]:
    """Lista o FTP para descobrir o último mês publicado."""
    console.print("[dim]Consultando FTP para descobrir último mês disponível...[/dim]")
    anos = ftp_client.listar_anos()
    if not anos:
        raise RuntimeError("Nenhum ano encontrado no FTP.")
    ultimo_ano = max(anos)
    meses = ftp_client.listar_meses(ultimo_ano)
    if not meses:
        raise RuntimeError(f"Nenhum mês encontrado para {ultimo_ano} no FTP.")
    return ultimo_ano, max(meses)


def _meses_no_intervalo(
    ano_ini: int, mes_ini: int, ano_fim: int, mes_fim: int
) -> list[tuple[int, int]]:
    resultado = []
    ano, mes = ano_ini, mes_ini
    while (ano, mes) <= (ano_fim, mes_fim):
        resultado.append((ano, mes))
        mes += 1
        if mes > 12:
            mes = 1
            ano += 1
    return resultado


def _processar_mes(
    conn: duckdb.DuckDBPyConnection,
    ano: int,
    mes: int,
    fonte: str,
    force: bool,
) -> str:
    """Processa um (ano, mes, fonte). Retorna status: 'pulado', 'ingerido', 'erro', 'nao_existe'."""
    try:
        tamanho_remoto, mtime_remoto = ftp_client.metadados_arquivo(ano, mes, fonte)
    except Exception as e:
        console.print(f"[yellow]  Aviso: não foi possível obter metadados {ano}/{mes:02d}/{fonte}: {e}[/yellow]")
        tamanho_remoto, mtime_remoto = None, None

    if tamanho_remoto is None or tamanho_remoto == 0:
        return "nao_existe"

    url_remota = f"ftp://{ftp_client.FTP_HOST}{ftp_client.FTP_BASE}/{ano}/{ano}{mes:02d}/CAGED{fonte}{ano}{mes:02d}.7z"

    if not precisa_reprocessar(conn, ano, mes, fonte, tamanho_remoto, mtime_remoto, force):
        return "pulado"

    registrar_pendente(conn, ano, mes, fonte, url_remota, tamanho_remoto, mtime_remoto)

    try:
        destino_dir = raw_dir_mes(ano, mes)
        arquivo_7z = ftp_client.baixar(ano, mes, fonte, destino_dir)
        atualizar_status(conn, ano, mes, fonte, "baixado")

        txt_path = extrair(arquivo_7z, destino_dir)
        hash_arq = sha256_arquivo(txt_path)

        competencia_ingestao = f"{ano}{mes:02d}"
        lf = parsear(txt_path, fonte, competencia_ingestao)
        linhas = ingerir(conn, lf, ano, mes, fonte, hash_arq)
        return "ingerido"
    except Exception as e:
        atualizar_status(conn, ano, mes, fonte, "erro")
        console.print(f"[red]  Erro ao processar {ano}/{mes:02d}/{fonte}: {e}[/red]")
        return "erro"


@app.command()
def backfill(
    inicio: str = typer.Option("2020-01", help="Mês inicial (AAAA-MM)"),
    fim: str = typer.Option("AUTO", help="Mês final (AAAA-MM ou AUTO para descobrir do FTP)"),
    force: bool = typer.Option(False, "--force", help="Reprocessa mesmo o que já foi ingerido"),
):
    """Baixa e ingere toda a série histórica (ou o intervalo especificado)."""
    conn = _abrir_conn()
    ano_ini, mes_ini = _parse_aaaamm(inicio)

    if fim.upper() == "AUTO":
        ano_fim, mes_fim = _ultimo_mes_disponivel()
    else:
        ano_fim, mes_fim = _parse_aaaamm(fim)

    meses = _meses_no_intervalo(ano_ini, mes_ini, ano_fim, mes_fim)
    total = len(meses) * len(FONTES)

    console.print(f"[bold]Backfill:[/bold] {ano_ini}/{mes_ini:02d} → {ano_fim}/{mes_fim:02d} "
                  f"({len(meses)} meses × {len(FONTES)} fontes = {total} arquivos)")

    contadores = {"ingerido": 0, "pulado": 0, "erro": 0, "nao_existe": 0}

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TextColumn("{task.completed}/{task.total}"),
        TimeElapsedColumn(),
        console=console,
    ) as progress:
        task = progress.add_task("Processando...", total=total)

        for ano, mes in meses:
            for fonte in FONTES:
                progress.update(task, description=f"{ano}/{mes:02d} {fonte}")
                status = _processar_mes(conn, ano, mes, fonte, force)
                contadores[status] += 1
                progress.advance(task)

    conn.close()
    console.print(
        f"\n[green]Concluído.[/green] "
        f"Ingeridos: {contadores['ingerido']} | "
        f"Pulados: {contadores['pulado']} | "
        f"Não existem: {contadores['nao_existe']} | "
        f"Erros: {contadores['erro']}"
    )
    if contadores["erro"] > 0:
        raise typer.Exit(1)


@app.command()
def update(
    ano: Optional[int] = typer.Option(None, help="Ano a reprocessar (padrão: ano corrente)"),
    lookback_meses: int = typer.Option(LOOKBACK_MESES_DEFAULT, "--lookback-meses", help="Meses para trás além do ano corrente"),
    force: bool = typer.Option(False, "--force", help="Reprocessa mesmo o que já foi ingerido"),
):
    """Reprocessa o ano corrente + janela de lookback, detectando arquivos novos/revisados."""
    conn = _abrir_conn()

    hoje = date.today()
    ano_ref = ano or hoje.year
    mes_ref = hoje.month

    # calcular início da janela de lookback
    total_meses_atras = lookback_meses
    ano_ini = ano_ref
    mes_ini = mes_ref - total_meses_atras
    while mes_ini <= 0:
        mes_ini += 12
        ano_ini -= 1

    ano_fim, mes_fim = ano_ref, mes_ref

    meses = _meses_no_intervalo(ano_ini, mes_ini, ano_fim, mes_fim)
    total = len(meses) * len(FONTES)

    console.print(
        f"[bold]Update:[/bold] janela {ano_ini}/{mes_ini:02d} → {ano_fim}/{mes_fim:02d} "
        f"({len(meses)} meses, lookback={lookback_meses})"
    )

    contadores = {"ingerido": 0, "pulado": 0, "erro": 0, "nao_existe": 0}

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TextColumn("{task.completed}/{task.total}"),
        TimeElapsedColumn(),
        console=console,
    ) as progress:
        task = progress.add_task("Verificando...", total=total)

        for a, m in meses:
            for fonte in FONTES:
                progress.update(task, description=f"{a}/{m:02d} {fonte}")
                status = _processar_mes(conn, a, m, fonte, force)
                contadores[status] += 1
                progress.advance(task)

    conn.close()
    console.print(
        f"\n[green]Concluído.[/green] "
        f"Ingeridos: {contadores['ingerido']} | "
        f"Pulados: {contadores['pulado']} | "
        f"Não existem: {contadores['nao_existe']} | "
        f"Erros: {contadores['erro']}"
    )
    if contadores["erro"] > 0:
        raise typer.Exit(1)


@app.command()
def status():
    """Exibe o estado do manifesto de ingestão."""
    conn = _abrir_conn()
    registros = consultar_manifesto(conn)

    total_linhas = conn.execute("SELECT COUNT(*) FROM fato_movimentacao").fetchone()[0]
    conn.close()

    if not registros:
        console.print("[yellow]Manifesto vazio — nenhuma ingestão registrada.[/yellow]")
        return

    table = Table(title="Manifesto de Ingestão do CAGED", show_lines=False)
    table.add_column("Ano", style="cyan", justify="right")
    table.add_column("Mês", style="cyan", justify="right")
    table.add_column("Fonte", style="magenta")
    table.add_column("Status", style="bold")
    table.add_column("Linhas", justify="right")
    table.add_column("Ingerido em")
    table.add_column("Tam. remoto", justify="right")

    status_cores = {"ingerido": "green", "pendente": "yellow", "erro": "red", "baixado": "blue"}

    for r in registros:
        cor = status_cores.get(r["status"], "white")
        linhas = f"{r['linhas_ingeridas']:,}" if r["linhas_ingeridas"] else "-"
        ingerido_em = str(r["ingerido_em"])[:16] if r["ingerido_em"] else "-"
        tam = f"{r['tamanho_remoto']:,}" if r["tamanho_remoto"] else "-"
        table.add_row(
            str(r["ano"]),
            f"{r['mes']:02d}",
            r["fonte"],
            f"[{cor}]{r['status']}[/{cor}]",
            linhas,
            ingerido_em,
            tam,
        )

    console.print(table)
    console.print(f"\nTotal de linhas em fato_movimentacao: [bold]{total_linhas:,}[/bold]")


@app.command(name="build-dims")
def build_dims(
    force: bool = typer.Option(False, "--force", help="Recria as dimensões mesmo se já existirem"),
):
    """Constrói as tabelas de dimensão (município, CNAE, CBO) a partir das APIs do IBGE."""
    conn = _abrir_conn()
    from .dimensions import build_all
    build_all(conn, force=force)
    conn.close()
    console.print("[green]Tabelas de dimensão construídas com sucesso.[/green]")


if __name__ == "__main__":
    app()
