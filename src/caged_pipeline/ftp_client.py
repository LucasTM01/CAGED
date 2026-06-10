from __future__ import annotations

import ftplib
import os
import time
from datetime import datetime
from pathlib import Path
from typing import Optional

from .config import (
    FTP_HOST,
    FTP_BASE,
    FTP_TIMEOUT,
    FTP_RETRIES,
    arquivo_nome,
    raw_dir_mes,
)


def _conectar() -> ftplib.FTP:
    ftp = ftplib.FTP(timeout=FTP_TIMEOUT)
    # O servidor do MTE retorna listagens/nomes em Latin-1 (acentos), não UTF-8.
    ftp.encoding = "latin-1"
    ftp.connect(FTP_HOST)
    ftp.login()
    ftp.set_pasv(True)
    return ftp


def _retry(fn, *args, tentativas: int = FTP_RETRIES):
    ultimo_erro = None
    for i in range(tentativas):
        try:
            return fn(*args)
        except (ftplib.Error, OSError, EOFError) as e:
            ultimo_erro = e
            if i < tentativas - 1:
                time.sleep(2 ** i)
    raise ultimo_erro


def listar_anos() -> list[int]:
    def _listar():
        ftp = _conectar()
        try:
            ftp.cwd(FTP_BASE)
            entradas = ftp.nlst()
            anos = []
            for e in entradas:
                nome = e.strip().split("/")[-1]
                try:
                    anos.append(int(nome))
                except ValueError:
                    pass
            return sorted(anos)
        finally:
            try:
                ftp.quit()
            except Exception:
                pass

    return _retry(_listar)


def listar_meses(ano: int) -> list[int]:
    def _listar():
        ftp = _conectar()
        try:
            ftp.cwd(f"{FTP_BASE}/{ano}")
            entradas = ftp.nlst()
            meses = []
            for e in entradas:
                nome = e.strip().split("/")[-1]
                try:
                    val = int(nome)
                    # formato AAAAMM
                    if len(nome) == 6 and str(ano) in nome:
                        meses.append(val % 100)  # extrai mês
                except ValueError:
                    pass
            return sorted(meses)
        finally:
            try:
                ftp.quit()
            except Exception:
                pass

    return _retry(_listar)


def metadados_arquivo(
    ano: int, mes: int, fonte: str
) -> tuple[Optional[int], Optional[datetime]]:
    nome = arquivo_nome(fonte, ano, mes)
    caminho = f"{FTP_BASE}/{ano}/{ano}{mes:02d}/{nome}"

    def _meta():
        ftp = _conectar()
        try:
            tamanho: Optional[int] = None
            mtime: Optional[datetime] = None
            try:
                tamanho = ftp.size(caminho)
            except ftplib.Error:
                pass
            try:
                resp = ftp.sendcmd(f"MDTM {caminho}")
                # resposta: "213 YYYYMMDDHHMMSS"
                ts = resp.split()[-1]
                mtime = datetime.strptime(ts, "%Y%m%d%H%M%S")
            except ftplib.Error:
                pass
            return tamanho, mtime
        finally:
            try:
                ftp.quit()
            except Exception:
                pass

    return _retry(_meta)


def baixar(ano: int, mes: int, fonte: str, destino_dir: Optional[Path] = None) -> Path:
    if destino_dir is None:
        destino_dir = raw_dir_mes(ano, mes)
    destino_dir.mkdir(parents=True, exist_ok=True)

    nome = arquivo_nome(fonte, ano, mes)
    caminho_remoto = f"{FTP_BASE}/{ano}/{ano}{mes:02d}/{nome}"
    destino = destino_dir / nome

    def _baixar():
        ftp = _conectar()
        try:
            tamanho_remoto: Optional[int] = None
            try:
                tamanho_remoto = ftp.size(caminho_remoto)
            except ftplib.Error:
                pass

            offset = 0
            if destino.exists():
                offset = destino.stat().st_size
                if tamanho_remoto and offset >= tamanho_remoto:
                    return destino  # já completo

            modo = "ab" if offset > 0 else "wb"
            with open(destino, modo) as f:
                if offset > 0:
                    ftp.retrbinary(f"RETR {caminho_remoto}", f.write, rest=offset)
                else:
                    ftp.retrbinary(f"RETR {caminho_remoto}", f.write)
            return destino
        finally:
            try:
                ftp.quit()
            except Exception:
                pass

    return _retry(_baixar)


def arquivo_existe_remoto(ano: int, mes: int, fonte: str) -> bool:
    tamanho, _ = metadados_arquivo(ano, mes, fonte)
    return tamanho is not None and tamanho > 0
