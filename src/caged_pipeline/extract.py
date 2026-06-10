from __future__ import annotations

from pathlib import Path

import py7zr


def extrair(arquivo_7z: Path, destino_dir: Path) -> Path:
    destino_dir.mkdir(parents=True, exist_ok=True)

    # detectar o nome do .txt dentro do .7z
    with py7zr.SevenZipFile(arquivo_7z, mode="r") as z:
        nomes = z.getnames()
        txts = [n for n in nomes if n.lower().endswith(".txt")]
        if not txts:
            raise ValueError(f"Nenhum .txt encontrado em {arquivo_7z}: {nomes}")
        nome_txt = txts[0]

    destino_txt = destino_dir / nome_txt

    # idempotente: pula se já extraído e não vazio
    if destino_txt.exists() and destino_txt.stat().st_size > 0:
        return destino_txt

    with py7zr.SevenZipFile(arquivo_7z, mode="r") as z:
        z.extractall(path=destino_dir)

    if not destino_txt.exists() or destino_txt.stat().st_size == 0:
        raise RuntimeError(f"Extração falhou ou arquivo vazio: {destino_txt}")

    return destino_txt
