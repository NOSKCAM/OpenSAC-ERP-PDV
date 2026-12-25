"""Excluir a empresa deste computador: guarda e confere uma cópia e só depois apaga o banco e tudo o que é dela.

Na próxima vez que o servidor ligar, ele cria um banco novo e vazio, como na primeira instalação. O Tecnobyte não é mexido.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

from opensac_backup import nucleo
from opensac_vault.backup import ErroBackup, banco_em_uso, conferir_opensac

PALAVRA = "EXCLUIR"


def resumo(banco: str) -> dict:
    """O que será excluído, para a pessoa conferir que é a empresa certa. Só lê."""
    if not banco.strip() or not Path(banco).is_file():
        raise ErroBackup(f"o banco do OpenSAC não foi achado: {banco or '(vazio)'}")
    conferir_opensac(Path(banco), rapido=True)
    con = sqlite3.connect(banco)
    try:
        def um(sql: str):
            try:
                r = con.execute(sql).fetchone()
            except sqlite3.OperationalError:  # banco de uma versão antiga, sem essa tabela
                return None
            return r[0] if r else None
        return {"empresa": um("SELECT valor FROM configuracoes WHERE chave = 'empresa_nome'") or "sem nome",
                "produtos": um("SELECT COUNT(*) FROM produtos") or 0, "clientes": um("SELECT COUNT(*) FROM clientes") or 0,
                "vendas": um("SELECT COUNT(*) FROM vendas WHERE orcamento = 0") or 0,
                "esperando": um("SELECT COUNT(*) FROM vendas_esperando WHERE situacao <> 'enviada'") or 0}
    finally:
        con.close()


def _da_empresa(banco: Path) -> list[Path]:
    """Os arquivos que o programa cria ao lado do banco e que só servem para esta empresa."""
    from opensac_core.atualizacao import pasta_dados
    lista = [banco.with_suffix(f) for f in (".tecnobyte.json", ".envio.json", ".enviadas.json")]
    lista += [nucleo.caminho_modelo(banco), *banco.parent.glob(f"{banco.stem}_tecnobyte_*.db*")]
    lista += [Path(str(banco) + p) for p in ("-wal", "-shm", "-journal")]
    if banco.resolve().parent == pasta_dados().resolve():
        lista.append(pasta_dados() / "integracoes.json")  # as chaves do Pix e do banco: a empresa nova não pode receber na conta da antiga
    return lista


def _copias_antigas(banco: Path) -> list[Path]:
    """Só as que o próprio programa fez: a de antes de restaurar, a de antes da mão dupla e as do backup automático."""
    from opensac_core import backup
    con = nucleo._abrir(str(banco))
    try:
        pasta = backup.pasta_backup(con, str(banco))
    finally:
        con.close()
    lista = [*banco.parent.glob(f"{banco.stem}-antes-[0-9]*{banco.suffix}*"), *banco.parent.glob(f"{banco.stem}_antes_da_mao_dupla_[0-9]*.db*")]
    if pasta.is_dir():
        lista += [a for a in pasta.glob(f"{backup.PREFIXO}[0-9]*-[0-9]*.*") if a.suffix.lower() in (".zip", ".osb", ".bkp")]
    return lista


def excluir(banco: str, pasta: str, confirmacao: str, copias_antigas: bool = False) -> dict:
    """Devolve onde ficou a cópia e o que não deu para apagar. Se a cópia falhar, nada é excluído."""
    if confirmacao.strip().upper() != PALAVRA:
        raise ErroBackup(f"para confirmar, digite {PALAVRA}")
    if not pasta.strip():
        raise ErroBackup("escolha a pasta onde a cópia vai ficar guardada")
    resumo(banco)  # é mesmo um banco do OpenSAC
    alvo = Path(banco)
    if nucleo.pasta_proibida(Path(pasta)):
        raise ErroBackup(f"pasta não permitida: {pasta}\nEscolha outra pasta, um pen-drive ou a rede")
    if banco_em_uso(alvo):
        raise ErroBackup("o banco de dados está em uso. Feche o OpenSAC em todos os computadores, pare o servidor e tente de novo")
    apagar = _copias_antigas(alvo) if copias_antigas else []  # antes da cópia nova: ela pode ir para a mesma pasta
    copia = nucleo.fazer_copia(banco, pasta)
    nucleo.verificar_integridade(copia)
    if banco_em_uso(alvo):  # alguém abriu enquanto a cópia era feita
        raise ErroBackup("o banco de dados foi aberto por outro programa. Nada foi excluído; feche o OpenSAC e tente de novo")
    try:
        alvo.unlink()
    except OSError as e:
        raise ErroBackup(f"não consegui excluir, os dados continuam como estavam: {e}") from e
    ficou = []
    for arq in [*_da_empresa(alvo), *(a for a in apagar if a.resolve() != copia.resolve())]:
        try:
            arq.unlink(missing_ok=True)
        except OSError:
            ficou.append(str(arq))
    return {"copia": str(copia), "ficou": ficou}
