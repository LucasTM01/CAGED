from pathlib import Path

FTP_HOST = "ftp.mtps.gov.br"
FTP_BASE = "/pdet/microdados/NOVO CAGED"
FTP_TIMEOUT = 60
FTP_RETRIES = 3

ANO_INICIAL = 2020
LOOKBACK_MESES_DEFAULT = 18
FONTES = ["MOV", "FOR", "EXC"]

DATA_DIR = Path("data")
RAW_DIR = DATA_DIR / "raw"
DB_PATH = DATA_DIR / "db" / "caged.duckdb"
TEMP_DIR = DATA_DIR / "tmp"


def arquivo_nome(fonte: str, ano: int, mes: int) -> str:
    return f"CAGED{fonte}{ano}{mes:02d}.7z"


def arquivo_txt_nome(fonte: str, ano: int, mes: int) -> str:
    return f"CAGED{fonte}{ano}{mes:02d}.txt"


def raw_dir_mes(ano: int, mes: int) -> Path:
    return RAW_DIR / str(ano) / f"{ano}{mes:02d}"
