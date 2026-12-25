"""Backup em arquivo único: o mesmo .bkp restaura no Tecnobyte (pelo Tecnobyte Backup) e no OpenSAC.

Por fora é o backup do Tecnobyte, um zip com `copia.fbk`. A cópia completa do OpenSAC (.zip, ou .osb com senha) e o backup do
Tecnobyte que foi importado (a exportação sempre parte dele) ficam entre o `copia.fbk` e o índice do zip. O índice não fala
deles, então o Tecnobyte Backup não abre nem espalha nada; o comentário do zip diz ao OpenSAC onde estão."""
from __future__ import annotations

import argparse
import json
import shutil
import sqlite3
import sys
import tempfile
import zipfile
from pathlib import Path

from opensac_vault.backup import (
    ErroBackup,
    conferir_banco,
    fazer_backup,
    restaurar_backup,
)

SINAL = "opensac_unico"


def caminho_modelo(banco) -> Path:
    """Onde fica guardado, ao lado do banco, o backup do Tecnobyte que foi importado."""
    banco = Path(banco)
    return banco.with_name(f"{banco.stem}_modelo_tecnobyte.bkp")


def guardar_modelo(banco, origem) -> Path:
    origem, destino = Path(origem), caminho_modelo(banco)
    if not origem.is_file():
        raise ErroBackup(f"arquivo não encontrado: {origem}")
    if not banco or not Path(banco).is_file():
        raise ErroBackup(f"o banco do OpenSAC não foi achado: {banco or '(vazio)'}. Confira o endereço primeiro")
    if origem.suffix.lower() == ".fdb":
        raise ErroBackup("escolha o backup do Tecnobyte (.bkp ou .fbk), não o banco aberto dele")
    if destino.exists() and destino.samefile(origem):
        return destino
    novo = destino.with_suffix(".novo")
    try:
        shutil.copyfile(origem, novo)
        novo.replace(destino)
    finally:
        novo.unlink(missing_ok=True)
    return destino


def _indice(arquivo) -> dict | None:
    try:
        with zipfile.ZipFile(arquivo) as zf:
            dados = json.loads(zf.comment or b"null")
    except (OSError, ValueError, zipfile.BadZipFile):
        return None
    return dados if isinstance(dados, dict) and dados.get(SINAL) == 1 else None


def eh_unico(arquivo) -> bool:
    return _indice(arquivo) is not None


def tem_senha(arquivo) -> bool:
    i = _indice(arquivo)
    return bool(i) and i["copia"][2] == ".osb"


def _tirar(arquivo, parte: list, destino: Path) -> Path:
    inicio, falta, _ext = parte
    with open(arquivo, "rb") as de, open(destino, "wb") as para:
        de.seek(inicio)
        while falta:
            bloco = de.read(min(falta, 1 << 20))
            if not bloco:
                raise ErroBackup("a cópia está incompleta (o arquivo foi cortado)")
            para.write(bloco)
            falta -= len(bloco)
    return destino


def tirar_copia(arquivo, pasta: Path) -> Path:
    """Devolve a cópia do OpenSAC (.zip ou .osb) que está dentro do arquivo único."""
    i = _indice(arquivo)
    if not i:
        raise ErroBackup("este arquivo não tem a cópia do OpenSAC dentro")
    return _tirar(arquivo, i["copia"], Path(pasta) / ("copia" + i["copia"][2]))


def tirar_modelo(arquivo, banco) -> Path:
    return _tirar(arquivo, _indice(arquivo)["modelo"], caminho_modelo(banco))


def _juntar(sac: Path, copia: Path, modelo: Path) -> None:
    """Põe as duas partes dentro de `sac`, antes do índice do zip."""
    with zipfile.ZipFile(sac, "a") as zf:
        indice = {SINAL: 1}
        zf.fp.seek(zf.start_dir)
        for nome, parte in (("copia", copia), ("modelo", modelo)):
            inicio = zf.fp.tell()
            with open(parte, "rb") as f:
                shutil.copyfileobj(f, zf.fp, 1 << 20)
            indice[nome] = [inicio, zf.fp.tell() - inicio, parte.suffix]
        zf.start_dir = zf.fp.tell()
        zf.comment = json.dumps(indice).encode("ascii")  # mudar o comentário faz o índice ser gravado de novo, no lugar novo


def _conferir(arquivo: Path, pasta: Path, copia: Path) -> None:
    """Lê de volta o que acabou de gravar: a parte do Tecnobyte inteira e a do OpenSAC abrindo."""
    with zipfile.ZipFile(arquivo) as zf:
        if zf.testzip():
            raise ErroBackup("a parte do Tecnobyte não passou na conferência")
    lida = tirar_copia(arquivo, pasta)
    if lida.suffix == ".zip":
        restaurar_backup(lida, pasta / "conferencia.db")
        conferir_banco(pasta / "conferencia.db")
    elif lida.read_bytes() != copia.read_bytes():
        raise ErroBackup("a parte do OpenSAC não passou na conferência")


def gerar(banco, destino, cifra: tuple[bytes, bytes] | None = None, progresso=print) -> dict:
    """Cria `destino` (.bkp). `cifra` = (chave, sal): a parte do OpenSAC vai com senha; a do Tecnobyte não pode, ele não abriria."""
    from opensac_vault.exportar_sac import exportar
    banco, destino, modelo = Path(banco), Path(destino), caminho_modelo(banco)
    if not banco.is_file():
        raise ErroBackup(f"banco não encontrado: {banco}")
    if not modelo.is_file():
        raise ErroBackup("falta o backup do Tecnobyte que foi importado: escolha-o no OpenSAC Vault, em Backup automático")
    if destino.exists():
        raise ErroBackup(f"o arquivo já existe e não será sobrescrito: {destino}")
    destino.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        pasta = Path(tmp)
        foto = pasta / "foto.db"  # as duas partes saem da mesma foto do banco
        de, para = sqlite3.connect(banco), sqlite3.connect(foto)
        try:
            de.backup(para)
        finally:
            para.close()
            de.close()
        resumo = exportar(modelo, foto, pasta / "sac.bkp", progresso=progresso)
        if resumo["diferencas"]:
            raise ErroBackup("a conferência com o Tecnobyte achou diferença: " + "; ".join(resumo["diferencas"][:3]))
        progresso("juntando num arquivo só...")
        if cifra:
            from opensac_core.backup import criptografar
            copia = pasta / "parte.osb"
            criptografar(foto, copia, *cifra)
        else:
            copia = fazer_backup(foto, pasta / "parte.zip")
        foto.unlink()
        _juntar(pasta / "sac.bkp", copia, modelo)
        parcial = destino.with_name(destino.name + ".parcial")
        try:
            shutil.copyfile(pasta / "sac.bkp", parcial)
            progresso("conferindo o arquivo...")
            _conferir(parcial, pasta, copia)
            parcial.rename(destino)  # só aparece com o nome certo quando está inteiro e conferido
        finally:
            parcial.unlink(missing_ok=True)
    return resumo


def main(argv=None) -> None:
    """Processo à parte, chamado pelo servidor no backup diário. O erro vai num arquivo: o programa instalado não tem console."""
    p = argparse.ArgumentParser(prog="opensac-unico")
    for nome in ("--banco", "--destino", "--erro"):
        p.add_argument(nome, required=True)
    a = p.parse_args(argv)
    try:
        from opensac_core.backup import cifra_do_banco
        gerar(a.banco, a.destino, cifra_do_banco(a.banco), progresso=lambda _t: None)
    except Exception as e:  # noqa: BLE001
        Path(a.erro).write_text(str(e)[:300], encoding="utf-8")
        sys.exit(1)


if __name__ == "__main__":
    main()
