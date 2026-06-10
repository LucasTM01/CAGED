"""
Gera um Excel com o perfil das colunas categóricas do CAGED.
Uso: uv run --with openpyxl python scripts/perfil_dados.py

Lê o arquivo CAGEDMOV mais recente disponível localmente,
calcula distribuição de cada coluna e enriquece com
descrições dos códigos + nomes de municípios e CNAE via IBGE.
"""
from __future__ import annotations

import glob
import sys
from pathlib import Path

import httpx
import polars as pl
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

# ---------------------------------------------------------------------------
# Dicionários de código → descrição (fonte: dicionário MTE/CAGED)
# ---------------------------------------------------------------------------

UF = {
    11: "Rondônia", 12: "Acre", 13: "Amazonas", 14: "Roraima", 15: "Pará",
    16: "Amapá", 17: "Tocantins",
    21: "Maranhão", 22: "Piauí", 23: "Ceará", 24: "Rio Grande do Norte",
    25: "Paraíba", 26: "Pernambuco", 27: "Alagoas", 28: "Sergipe", 29: "Bahia",
    31: "Minas Gerais", 32: "Espírito Santo", 33: "Rio de Janeiro", 35: "São Paulo",
    41: "Paraná", 42: "Santa Catarina", 43: "Rio Grande do Sul",
    50: "Mato Grosso do Sul", 51: "Mato Grosso", 52: "Goiás", 53: "Distrito Federal",
}

REGIAO = {1: "Norte", 2: "Nordeste", 3: "Sudeste", 4: "Sul", 5: "Centro-Oeste"}

SEXO = {1: "Masculino", 3: "Feminino"}

RACA_COR = {
    1: "Branca", 2: "Preta", 3: "Parda", 4: "Amarela",
    5: "Indígena", 6: "Não Identificado", 9: "Ignorado",
    -1: "Não Informado",
}

GRAU_INSTRUCAO = {
    1: "Analfabeto",
    2: "Até 5ª Incompleto",
    3: "5ª Completo Fundamental",
    4: "6ª a 9ª Fundamental",
    5: "Fundamental Completo",
    6: "Médio Incompleto",
    7: "Médio Completo",
    8: "Superior Incompleto",
    9: "Superior Completo",
    10: "Mestrado",
    11: "Doutorado",
    -1: "Não Informado",
}

TIPO_MOVIMENTACAO = {
    10: "Admissão por Primeiro Emprego",
    20: "Admissão por Reemprego",
    25: "Admissão por Transferência",
    30: "Admissão por Reintegração",
    31: "Admissão por Contrato por Prazo Determinado",
    35: "Admissão por Contrato de Trabalho Avulso",
    40: "Desligamento a Pedido do Empregado",
    41: "Desligamento por Término de Contrato",
    42: "Desligamento por Término de Contrato de Trabalho Avulso",
    43: "Desligamento por Aposentadoria",
    44: "Desligamento por Morte",
    45: "Desligamento por Rescisão Contratual por Iniciativa do Empregador",
    46: "Desligamento por Rescisão Administrativa",
    50: "Desligamento por Transferência",
    60: "Desligamento por Mudança de Regime",
    70: "Transferência para Outro Estabelecimento (mesma empresa)",
    72: "Admissão por Transferência de Outro Estabelecimento (mesma empresa)",
    74: "Desligamento por Transferência para Outro Estabelecimento",
    80: "Rescisão por Mútuo Acordo",
    90: "Outros Motivos",
}

CATEGORIA = {
    10: "Empregado CLT Indeterminado",
    15: "Trabalhador Avulso",
    20: "Empregado CLT Determinado",
    25: "Servidor Público Estatutário",
    30: "Servidor Público CLT",
    35: "Empregado Aprendiz",
    40: "Empregado Doméstico Indeterminado",
    45: "Empregado Doméstico Determinado",
    55: "Militar / Policial Militar",
    60: "Trabalhador Temporário",
    65: "Trabalhador Intermitente",
    80: "Contrato de Trabalho Verde e Amarelo",
    -1: "Não Informado",
}

TIPO_EMPREGADOR = {
    0: "CNPJ",
    1: "CPF",
    2: "Entidade sem fins lucrativos",
    -1: "Não Informado",
}

TIPO_ESTABELECIMENTO = {
    1: "CNPJ",
    2: "CEI",
    3: "CNO",
    -1: "Não Informado",
}

TIPO_DEFICIENCIA = {
    0: "Não Deficiente",
    1: "Física",
    2: "Auditiva",
    3: "Visual",
    4: "Intelectual / Mental",
    5: "Múltipla",
    -1: "Não Informado",
}

TAM_ESTAB = {
    0: "Sem declaração anterior",
    1: "Até 4 empregados",
    2: "5 a 9",
    3: "10 a 19",
    4: "20 a 49",
    5: "50 a 99",
    6: "100 a 249",
    7: "250 a 499",
    8: "500 a 999",
    9: "1000 ou mais",
    -1: "Não Informado",
}

UNIDADE_SALARIO = {
    1: "Por hora",
    2: "Por dia",
    3: "Por semana",
    4: "Por quinzena",
    5: "Por mês",
    6: "Por tarefa",
    7: "Não aplicável",
    -1: "Não Informado",
}

IND_SIM_NAO = {0: "Não", 1: "Sim", -1: "Não Informado"}

SECAO_CNAE = {
    "A": "Agricultura, Pecuária, Produção Florestal, Pesca e Aquicultura",
    "B": "Indústrias Extrativas",
    "C": "Indústrias de Transformação",
    "D": "Eletricidade e Gás",
    "E": "Água, Esgoto, Atividades de Gestão de Resíduos e Descontaminação",
    "F": "Construção",
    "G": "Comércio; Reparação de Veículos Automotores e Motocicletas",
    "H": "Transporte, Armazenagem e Correio",
    "I": "Alojamento e Alimentação",
    "J": "Informação e Comunicação",
    "K": "Atividades Financeiras, de Seguros e Serviços Relacionados",
    "L": "Atividades Imobiliárias",
    "M": "Atividades Profissionais, Científicas e Técnicas",
    "N": "Atividades Administrativas e Serviços Complementares",
    "O": "Administração Pública, Defesa e Seguridade Social",
    "P": "Educação",
    "Q": "Saúde Humana e Serviços Sociais",
    "R": "Artes, Cultura, Esporte e Recreação",
    "S": "Outras Atividades de Serviços",
    "T": "Serviços Domésticos",
    "U": "Organismos Internacionais e Outras Instituições Extraterritoriais",
}

ALL_DICTS = {
    "uf": ("UF (Estado)", UF),
    "regiao": ("Região", REGIAO),
    "sexo": ("Sexo", SEXO),
    "raca_cor": ("Raça / Cor", RACA_COR),
    "grau_instrucao": ("Grau de Instrução", GRAU_INSTRUCAO),
    "tipo_movimentacao": ("Tipo de Movimentação", TIPO_MOVIMENTACAO),
    "categoria": ("Categoria do Trabalhador", CATEGORIA),
    "tipo_empregador": ("Tipo de Empregador", TIPO_EMPREGADOR),
    "tipo_estabelecimento": ("Tipo de Estabelecimento", TIPO_ESTABELECIMENTO),
    "tipo_deficiencia": ("Tipo de Deficiência", TIPO_DEFICIENCIA),
    "tam_estab_jan": ("Tamanho do Estabelecimento (Jan)", TAM_ESTAB),
    "unidade_salario_codigo": ("Unidade do Salário", UNIDADE_SALARIO),
    "ind_trab_intermitente": ("Trabalhador Intermitente", IND_SIM_NAO),
    "ind_trab_parcial": ("Trabalhador Parcial", IND_SIM_NAO),
    "ind_aprendiz": ("Aprendiz", IND_SIM_NAO),
    "ind_fora_prazo": ("Declaração Fora do Prazo", IND_SIM_NAO),
    "secao": ("Seção CNAE", SECAO_CNAE),
}


# ---------------------------------------------------------------------------
# Helpers IBGE
# ---------------------------------------------------------------------------

def _get_json(url: str):
    try:
        r = httpx.get(url, timeout=20, follow_redirects=True)
        r.raise_for_status()
        return r.json()
    except Exception as e:
        print(f"  [aviso] falha ao buscar {url}: {e}")
        return []


def buscar_municipios() -> dict[int, str]:
    print("  Buscando nomes de municípios no IBGE...")
    dados = _get_json("https://servicodados.ibge.gov.br/api/v1/localidades/municipios")
    return {int(m["id"]): m["nome"] for m in dados} if dados else {}


def buscar_cnae() -> dict[int, str]:
    print("  Buscando subclasses CNAE no IBGE...")
    dados = _get_json("https://servicodados.ibge.gov.br/api/v2/cnae/subclasses")
    result = {}
    for s in dados:
        try:
            cod = int(s["id"].replace(".", "").replace("-", "").replace("/", ""))
            result[cod] = s.get("descricao", "")
        except (ValueError, KeyError):
            pass
    return result


# ---------------------------------------------------------------------------
# Excel helpers
# ---------------------------------------------------------------------------

HEADER_FILL = PatternFill("solid", fgColor="1F3864")
HEADER_FONT = Font(color="FFFFFF", bold=True, size=11)
ALT_FILL    = PatternFill("solid", fgColor="EAF0FB")
BORDER_THIN = Border(
    left=Side(style="thin", color="CCCCCC"),
    right=Side(style="thin", color="CCCCCC"),
    top=Side(style="thin", color="CCCCCC"),
    bottom=Side(style="thin", color="CCCCCC"),
)

def _sanitize_title(title: str) -> str:
    # Caracteres inválidos em nomes de aba do Excel: \ / * ? [ ] :
    for ch in r'\/*?[]:/':
        title = title.replace(ch, "-")
    return title[:31]


def _write_sheet(wb: openpyxl.Workbook, title: str, headers: list[str], rows: list[list]):
    ws = wb.create_sheet(title=_sanitize_title(title))
    ws.append(headers)
    for cell in ws[1]:
        cell.font = HEADER_FONT
        cell.fill = HEADER_FILL
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = BORDER_THIN

    for i, row in enumerate(rows, start=2):
        ws.append(row)
        fill = ALT_FILL if i % 2 == 0 else PatternFill()
        for cell in ws[i]:
            cell.fill = fill
            cell.border = BORDER_THIN

    # autofit colunas
    for col_idx, header in enumerate(headers, start=1):
        max_len = len(str(header))
        for row in ws.iter_rows(min_row=2, min_col=col_idx, max_col=col_idx):
            for cell in row:
                if cell.value is not None:
                    max_len = max(max_len, len(str(cell.value)))
        ws.column_dimensions[get_column_letter(col_idx)].width = min(max_len + 4, 60)

    ws.freeze_panes = "A2"
    return ws


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    # Escolher o arquivo MOV mais recente disponível
    movs = sorted(glob.glob("data/raw/**/CAGEDMOV*.txt", recursive=True), reverse=True)
    if not movs:
        print("Nenhum arquivo CAGEDMOV*.txt encontrado. Rode antes: uv run caged backfill --inicio 2024-01 --fim 2024-01")
        sys.exit(1)

    arquivo = movs[0]
    print(f"Lendo amostra: {arquivo}")

    # Leitura com polars (100k linhas para perfil rápido)
    df = pl.read_csv(
        arquivo,
        separator=";",
        encoding="utf8",
        infer_schema_length=0,
        n_rows=100_000,
        truncate_ragged_lines=True,
        ignore_errors=True,
    )

    # Normalizar nomes de colunas
    from caged_pipeline.parse import COLMAP, _normalizar_nome_col
    df = df.rename({c: _normalizar_nome_col(c) for c in df.columns})
    print(f"  {len(df)} linhas × {len(df.columns)} colunas carregadas")

    # Buscar dimensões externas
    nomes_municipio = buscar_municipios()
    nomes_cnae = buscar_cnae()

    # -----------------------------------------------------------------------
    wb = openpyxl.Workbook()
    wb.remove(wb.active)  # remover aba padrão

    # ---- Aba Guia ----------------------------------------------------------
    ws_guia = wb.create_sheet("Guia", 0)
    guia_linhas = [
        ["Campo", "Descrição", "Tipo", "Filtros comuns"],
        ["competencia_mov", "Mês de competência do vínculo", "Date (AAAA-MM-01)", "período de análise"],
        ["municipio", "Código IBGE 7 dígitos do município", "Integer", "ver aba Municípios"],
        ["uf", "Código da UF", "Integer", "ver aba UF"],
        ["regiao", "Código da região", "Integer", "1-5"],
        ["subclasse", "Código CNAE 2.0 (5 dígitos)", "Integer", "ver aba CNAE"],
        ["secao", "Seção CNAE (letra A-U)", "String", "ver aba Seção CNAE"],
        ["cbo2002_ocupacao", "Código CBO da ocupação", "Integer", "—"],
        ["tipo_movimentacao", "Tipo do movimento (admissão/desligamento)", "Integer", "ver aba Tipo Movimentação"],
        ["categoria", "Categoria do trabalhador (CLT, doméstico, etc.)", "Integer", "ver aba Categoria"],
        ["sexo", "Sexo do trabalhador", "Integer", "1=Masc / 3=Fem"],
        ["idade", "Idade do trabalhador", "Integer", "intervalo numérico"],
        ["grau_instrucao", "Grau de instrução", "Integer", "ver aba Grau Instrução"],
        ["raca_cor", "Raça / Cor", "Integer", "ver aba Raça/Cor"],
        ["salario", "Salário contratado", "Double", "intervalo numérico"],
        ["horas_contratuais", "Horas semanais contratuais", "Double", "intervalo numérico"],
        ["tam_estab_jan", "Tamanho do estabelecimento em janeiro", "Integer", "ver aba Tamanho Estab."],
        ["tipo_empregador", "Tipo do empregador", "Integer", "ver aba Tipo Empregador"],
        ["tipo_estabelecimento", "Tipo de estabelecimento", "Integer", "ver aba Tipo Estab."],
        ["tipo_deficiencia", "Tipo de deficiência", "Integer", "ver aba Tipo Deficiência"],
        ["ind_trab_intermitente", "É trabalhador intermitente?", "Integer", "0=Não / 1=Sim"],
        ["ind_trab_parcial", "É trabalhador de tempo parcial?", "Integer", "0=Não / 1=Sim"],
        ["ind_aprendiz", "É aprendiz?", "Integer", "0=Não / 1=Sim"],
        ["ind_fora_prazo", "Declaração fora do prazo?", "Integer", "0=Não / 1=Sim"],
        ["saldo_movimentacao", "Saldo bruto (+1 admissão / -1 desligamento)", "Integer", "+1 ou -1"],
        ["saldo_ajustado", "Saldo líquido (EXC já invertido) — USE ESTE", "Integer", "SUM() = estoque"],
        ["fonte", "Arquivo de origem (MOV / FOR / EXC)", "String", "MOV, FOR, EXC"],
        ["", "", "", ""],
        ["QUERY DE EXEMPLO", "", "", ""],
        ["SELECT competencia_mov, SUM(saldo_ajustado) AS saldo, SUM(SUM(saldo_ajustado)) OVER (ORDER BY competencia_mov) AS estoque",
         "FROM fato_movimentacao WHERE subclasse=2711000 AND municipio=3550308",
         "GROUP BY competencia_mov ORDER BY competencia_mov;", ""],
    ]
    for row in guia_linhas:
        ws_guia.append(row)

    for cell in ws_guia[1]:
        cell.font = HEADER_FONT
        cell.fill = HEADER_FILL
        cell.alignment = Alignment(horizontal="center")
    for col_idx in range(1, 5):
        ws_guia.column_dimensions[get_column_letter(col_idx)].width = [30, 50, 25, 30][col_idx - 1]
    ws_guia.freeze_panes = "A2"

    # ---- Abas de código → descrição ----------------------------------------
    for col_name, (titulo, dicio) in ALL_DICTS.items():
        if col_name not in df.columns:
            continue

        vc = (
            df.select(pl.col(col_name).cast(pl.Utf8))
            .group_by(col_name)
            .len()
            .sort("len", descending=True)
        )
        # montar linhas
        rows = []
        for codigo_str, contagem in vc.iter_rows():
            try:
                codigo_int = int(float(codigo_str)) if codigo_str not in (None, "") else -1
            except (ValueError, TypeError):
                codigo_int = None
            descricao = dicio.get(codigo_int, dicio.get(codigo_str, "—")) if dicio else "—"
            pct = f"{contagem / len(df) * 100:.1f}%"
            rows.append([codigo_str, descricao, contagem, pct])

        rows.sort(key=lambda r: r[0] if r[0] is not None else "")
        _write_sheet(wb, titulo[:31], ["Código", "Descrição", "Qtde (amostra)", "%"], rows)

    # ---- Aba Municípios (top 100) -------------------------------------------
    if "municipio" in df.columns:
        print("  Montando aba de municípios...")
        vc = (
            df.select(pl.col("municipio").cast(pl.Int64))
            .group_by("municipio")
            .len()
            .sort("len", descending=True)
            .head(100)
        )
        rows = []
        for cod, cnt in vc.iter_rows():
            nome = nomes_municipio.get(int(cod), "—") if cod else "—"
            pct = f"{cnt / len(df) * 100:.2f}%"
            rows.append([cod, nome, cnt, pct])
        _write_sheet(wb, "Top 100 Municípios", ["Código IBGE", "Nome", "Qtde (amostra)", "%"], rows)

    # ---- Aba CNAE subclasse (top 100) --------------------------------------
    if "subclasse" in df.columns:
        print("  Montando aba de subclasses CNAE...")
        vc = (
            df.select(pl.col("subclasse").cast(pl.Int64))
            .group_by("subclasse")
            .len()
            .sort("len", descending=True)
            .head(100)
        )
        rows = []
        for cod, cnt in vc.iter_rows():
            nome = nomes_cnae.get(int(cod), "—") if cod else "—"
            pct = f"{cnt / len(df) * 100:.2f}%"
            rows.append([cod, nome, cnt, pct])
        _write_sheet(wb, "Top 100 Subclasses CNAE", ["Código CNAE", "Descrição", "Qtde (amostra)", "%"], rows)

    # ---- Aba faixa salarial (histograma manual) -----------------------------
    if "salario" in df.columns:
        print("  Montando aba de distribuição salarial...")
        faixas = [
            (0, 1412, "Até 1 salário mínimo"),
            (1412, 2824, "1 a 2 SM"),
            (2824, 5647, "2 a 4 SM"),
            (5647, 11294, "4 a 8 SM"),
            (11294, 28235, "8 a 20 SM"),
            (28235, float("inf"), "Acima de 20 SM"),
        ]
        sal_df = df.select(
            pl.col("salario").cast(pl.Utf8).str.replace(",", ".", literal=True).cast(pl.Float64, strict=False)
        ).filter(pl.col("salario") > 0)

        rows = []
        for lo, hi, label in faixas:
            cnt = sal_df.filter((pl.col("salario") >= lo) & (pl.col("salario") < hi)).height
            pct = f"{cnt / max(len(sal_df), 1) * 100:.1f}%"
            rows.append([label, f"R$ {lo:,.0f} – R$ {hi:,.0f}" if hi != float("inf") else f"R$ {lo:,.0f}+", cnt, pct])

        _write_sheet(wb, "Distribuição Salarial", ["Faixa", "Intervalo", "Qtde (amostra)", "%"], rows)

    # ---- Salvar ------------------------------------------------------------
    out = Path("data/perfil_caged.xlsx")
    out.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out)
    print(f"\nArquivo salvo: {out.resolve()}")
    print("Abas geradas:")
    for ws in wb.worksheets:
        print("  -", ws.title.encode("ascii", errors="replace").decode())


if __name__ == "__main__":
    main()
