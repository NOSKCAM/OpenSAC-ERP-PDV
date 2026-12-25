"""Lógica do programa de backup (sem tela, para poder testar)."""
from __future__ import annotations

import shutil
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path

from opensac_vault.backup import (
    ErroBackup,
    banco_em_uso,
    conferir_banco,
    conferir_opensac,
    fazer_backup,
    restaurar_backup,
    trocar_banco,
)
from opensac_vault.unico import (
    caminho_modelo,
    eh_unico,
    gerar,
    guardar_modelo,
    tem_senha,
    tirar_copia,
    tirar_modelo,
)


def nome_sugerido(banco: str, unico: bool = False) -> str:
    return f"{Path(banco).stem}-{datetime.now():%Y%m%d-%H%M}" + (" (OpenSAC e Tecnobyte).bkp" if unico else ".zip")


def fazer_copia_unica(banco: str, pasta: str, progresso=print) -> Path:
    """Um arquivo só, que restaura no OpenSAC e no Tecnobyte (pelo Tecnobyte Backup)."""
    from opensac_core.backup import cifra_do_banco
    destino = Path(pasta) / nome_sugerido(banco, unico=True)
    gerar(banco, destino, cifra_do_banco(banco), progresso)
    return destino


def precisa_senha(arquivo: str) -> bool:
    return arquivo.lower().endswith(".osb") or tem_senha(arquivo)


def fazer_copia(banco: str, destino: str) -> Path:
    """Copia o banco (mesmo com o sistema aberto) para um .zip com checksum."""
    if not banco.strip() or not destino.strip():
        raise ErroBackup("informe o banco de dados e onde guardar a cópia")
    destino_p = Path(destino)
    if destino_p.is_dir() or not destino_p.suffix:  # pasta (mesmo que ainda não exista)
        destino_p = destino_p / nome_sugerido(banco)
    if destino_p.suffix.lower() != ".zip":
        destino_p = destino_p.with_suffix(".zip")
    destino_p.parent.mkdir(parents=True, exist_ok=True)
    return fazer_backup(Path(banco), destino_p)


def tipo_da_copia(arquivo: str) -> str:
    """'opensac' (nosso .zip/.db/.osb) ou 'original' (.fbk, ou .zip com .fbk dentro, do Tecnobyte SAC)."""
    p = Path(arquivo)
    ext = p.suffix.lower()
    if ext == ".bkp" and eh_unico(p):
        return "opensac"
    if ext in (".fbk", ".bkp"):
        return "original"
    if ext == ".zip" and zipfile.is_zipfile(p):
        with zipfile.ZipFile(p) as zf:
            nomes = [n.lower() for n in zf.namelist()]
        if "manifesto.json" in nomes or any(n.endswith(".db") for n in nomes):
            return "opensac"
        if any(n.endswith((".fbk", ".bkp")) for n in nomes):
            return "original"
    return "opensac"


def listar(arquivo: str) -> str:
    """Texto curto dizendo o que tem dentro da cópia (para mostrar antes de restaurar)."""
    p = Path(arquivo)
    if not p.is_file():
        return "Arquivo não encontrado."
    tamanho = f"{p.stat().st_size / 1_048_576:.1f} MB"
    data = datetime.fromtimestamp(p.stat().st_mtime).strftime("%d/%m/%Y %H:%M")
    tipo = "do sistema original (Firebird)" if tipo_da_copia(arquivo) == "original" else "do OpenSAC"
    extra = ""
    if p.suffix.lower() == ".zip" and zipfile.is_zipfile(p):
        with zipfile.ZipFile(p) as zf:
            extra = "\nDentro: " + ", ".join(i.filename for i in zf.infolist())
    if eh_unico(p):
        tipo = "do OpenSAC e do Tecnobyte (serve nos dois)"
        extra = "\nA parte do OpenSAC é protegida com senha." if tem_senha(p) else ""
    if p.suffix.lower() == ".osb":
        extra = "\nProtegida com senha."
    return f"Cópia {tipo} · {tamanho} · {data}{extra}"


def restaurar(arquivo: str, banco: str, senha: str | None = None) -> str:
    """Restaura .zip, .db ou .osb (com senha). Guarda o banco atual antes de trocar."""
    if not arquivo.strip() or not banco.strip():
        raise ErroBackup("informe a cópia e o banco de destino")
    origem, destino = Path(arquivo), Path(banco)
    if not origem.exists():
        raise ErroBackup(f"arquivo não encontrado: {origem}")
    if tipo_da_copia(arquivo) == "original":
        raise ErroBackup("este é um backup do Tecnobyte SAC. Volte ao início e use a opção \"Importar do Tecnobyte\"")
    if destino.exists() and origem.resolve() == destino.resolve():
        raise ErroBackup("o endereço da cópia não pode ser igual ao endereço do banco de dados")
    if not destino.parent.is_dir():
        raise ErroBackup(f"pasta não encontrada: {destino.parent}")
    if origem.suffix.lower() not in (".zip", ".osb", ".db", ".bkp"):
        raise ErroBackup("formato não reconhecido: use .bkp, .zip, .db ou .osb")
    if banco_em_uso(destino):
        raise ErroBackup("o banco de dados está em uso. Feche o OpenSAC em todos os computadores, pare o servidor e tente de novo")
    # tudo é preparado e conferido num arquivo à parte; o banco atual só sai do lugar no fim, e volta se algo falhar
    preparado = destino.with_name(destino.stem + ".restaurando.novo")
    preparado.unlink(missing_ok=True)
    de_dentro = None
    try:
        unico = eh_unico(origem)
        if unico:
            de_dentro = tempfile.TemporaryDirectory()
            origem = tirar_copia(origem, Path(de_dentro.name))
        ext = origem.suffix.lower()
        if ext == ".zip":
            restaurar_backup(origem, preparado)
        elif ext == ".osb":
            from opensac_core.backup import descriptografar
            from opensac_core.servicos import ErroNegocio
            try:
                descriptografar(origem, senha or "", preparado)
            except ErroNegocio as e:
                raise ErroBackup(str(e)) from e
        else:
            shutil.copy2(origem, preparado)
        conferir_opensac(preparado)
        guardado = trocar_banco(preparado, destino)
    except (OSError, KeyError, zipfile.BadZipFile) as e:
        raise ErroBackup(f"não consegui restaurar, o banco atual foi mantido: {e}") from e
    finally:
        if de_dentro:
            de_dentro.cleanup()
        for ponta in ("", "-wal", "-shm"):
            Path(str(preparado) + ponta).unlink(missing_ok=True)
    aviso = ""
    try:
        _levar_modelo(Path(arquivo), destino, unico)
    except (OSError, ErroBackup) as e:  # o banco já está restaurado; só o próximo arquivo único vai pedir o backup do Tecnobyte
        aviso = f" Não consegui guardar o backup do Tecnobyte que veio junto: {e}"
    return f"Restaurado em {destino}." + (f" O banco anterior ficou em {guardado}." if guardado else "") + aviso


def _levar_modelo(copia: Path, banco: Path, unico: bool) -> None:
    """O backup do Tecnobyte de onde este banco veio vai junto: sem ele não dá para fazer o arquivo único nem exportar."""
    if unico:
        tirar_modelo(copia, banco)
    elif copia.suffix.lower() == ".db" and caminho_modelo(copia).is_file():
        guardar_modelo(banco, caminho_modelo(copia))


# ---------- backup automático (guardado no próprio banco, o servidor lê de lá) ----------
CHAVES_AUTO = ("backup_automatico", "backup_hora", "backup_manter", "backup_pasta", "backup_criptografado", "backup_tecnobyte")


def _abrir(banco: str):
    """Abre o banco do OpenSAC. Endereço errado não cria banco vazio, e banco de outro programa não é mexido."""
    from opensac_core import db
    if not banco.strip() or not Path(banco).is_file():
        raise ErroBackup(f"o banco do OpenSAC não foi achado: {banco or '(vazio)'}")
    conferir_opensac(Path(banco), rapido=True)
    return db.conectar(banco)


def ler_automatico(banco: str) -> dict:
    from opensac_core import backup, configuracao
    con = _abrir(banco)
    try:
        v = {k: configuracao.obter(con, k) for k in CHAVES_AUTO}
        v["pasta_completa"] = str(backup.pasta_backup(con, banco))
        v["tem_senha"] = configuracao.interna(con, "backup_chave") is not None
        s = backup.situacao(con, banco)
        v["ultimo"] = s["ultimo"]
        v["tem_modelo"] = caminho_modelo(banco).is_file()
        return v
    finally:
        con.close()


def salvar_automatico(banco: str, valores: dict) -> None:
    """Grava as opções do backup automático. Erros de regra (hora ruim, pasta relativa…) viram ErroBackup."""
    from opensac_core import configuracao
    from opensac_core.servicos import ErroNegocio
    if valores.get("backup_tecnobyte") and not caminho_modelo(banco).is_file():
        raise ErroBackup("para o arquivo servir no Tecnobyte, escolha antes o backup do Tecnobyte que foi importado")
    con = _abrir(banco)
    try:
        for k in CHAVES_AUTO:
            if k in valores:
                configuracao.definir(con, k, valores[k])
    except ErroNegocio as e:
        raise ErroBackup(str(e)) from e
    finally:
        con.close()


def definir_senha(banco: str, senha: str) -> None:
    from opensac_core import backup
    from opensac_core.servicos import ErroNegocio
    con = _abrir(banco)
    try:
        backup.definir_senha(con, senha)
    except ErroNegocio as e:
        raise ErroBackup(str(e)) from e
    finally:
        con.close()


# ---------- assistente: vários destinos, conferência e envio ----------
def verificar_integridade(zip_copia: Path) -> None:
    """Abre a cópia numa pasta temporária e roda o PRAGMA integrity_check; falha vira ErroBackup."""
    with tempfile.TemporaryDirectory() as tmp:
        teste = Path(tmp) / "conferencia.db"
        restaurar_backup(zip_copia, teste)
        conferir_banco(teste)


def pasta_proibida(pasta: Path) -> bool:
    """No Windows, como no original: não guarda cópia na raiz do C:, na pasta do Windows nem em Arquivos de Programas."""
    import os
    if os.name != "nt":
        return False
    p = str(pasta.resolve()).rstrip("\\").lower()
    raiz = os.environ.get("SystemDrive", "C:").lower()
    vetadas = [os.environ.get(v, "").rstrip("\\").lower() for v in ("SystemRoot", "ProgramFiles", "ProgramFiles(x86)", "ProgramW6432")]
    return p == raiz or any(v and (p == v or p.startswith(v + "\\")) for v in vetadas)


def _marcar_feito(banco: str) -> None:
    """Cópia feita por aqui também conta para o aviso de "24 horas sem backup"."""
    import sqlite3

    from opensac_core import configuracao
    try:
        con = _abrir(banco)
        try:
            configuracao.definir_interna(con, "backup_ultimo", datetime.now().isoformat(timespec="seconds"))
        finally:
            con.close()
    except sqlite3.Error:
        pass  # a cópia está feita; só o aviso é que continua


def testar_ftp(servidor: str, usuario: str, senha: str, pasta: str = "", porta: int = 21) -> None:
    """Botão “Testar”: conecta, entra e abre a pasta, sem gravar nada."""
    import ftplib
    if not servidor.strip():
        raise ErroBackup("informe o endereço do servidor FTP")
    try:
        with ftplib.FTP() as ftp:
            ftp.connect(servidor.strip(), porta or 21, timeout=20)
            ftp.login(usuario, senha)
            if pasta.strip():
                ftp.cwd(pasta.strip())
    except (OSError, ftplib.Error) as e:
        raise ErroBackup(f"não consegui entrar no FTP: {e}") from e


def enviar_ftp(arquivo: Path, servidor: str, usuario: str, senha: str, pasta: str = "", porta: int = 21) -> None:
    import ftplib
    if not servidor.strip():
        raise ErroBackup("informe o endereço do servidor FTP")
    try:
        with ftplib.FTP() as ftp:
            ftp.connect(servidor.strip(), porta or 21, timeout=30)
            ftp.login(usuario, senha)
            if pasta.strip():
                ftp.cwd(pasta.strip())
            with open(arquivo, "rb") as f:
                ftp.storbinary(f"STOR {arquivo.name}", f)
    except (OSError, ftplib.Error) as e:
        raise ErroBackup(f"não consegui enviar por FTP: {e}") from e


def enviar_email(arquivo: Path | None, servidor: str, porta: int, usuario: str, senha: str, para: str) -> None:
    """Manda a cópia por e-mail; sem arquivo, manda só um e-mail de teste."""
    import smtplib
    import ssl
    from email.message import EmailMessage
    if not (servidor.strip() and para.strip() and usuario.strip()):
        raise ErroBackup("informe servidor, usuário e e-mail de destino")
    msg = EmailMessage()
    msg["Subject"] = f"{'Backup' if arquivo else 'Teste do backup'} OpenSAC {datetime.now():%d/%m/%Y %H:%M}"
    msg["From"], msg["To"] = usuario, ", ".join(p.strip() for p in para.replace(";", ",").split(",") if p.strip())
    msg.set_content("Cópia de segurança do OpenSAC em anexo." if arquivo else
                    "Teste do OpenSAC: o envio das cópias de segurança por e-mail está funcionando.")
    if arquivo:
        msg.add_attachment(arquivo.read_bytes(), maintype="application", subtype="zip", filename=arquivo.name)
    try:
        if (porta or 587) == 465:
            with smtplib.SMTP_SSL(servidor, 465, timeout=60, context=ssl.create_default_context()) as s:
                s.login(usuario, senha)
                s.send_message(msg)
        else:
            with smtplib.SMTP(servidor, porta or 587, timeout=60) as s:
                s.starttls(context=ssl.create_default_context())
                s.login(usuario, senha)
                s.send_message(msg)
    except (OSError, smtplib.SMTPException) as e:
        raise ErroBackup(f"não consegui enviar o e-mail: {e}") from e


def fazer_copia_completa(banco: str, pastas: list[str], verificar: bool = True, ftp: dict | None = None,
                         email: dict | None = None, unico: bool = False, progresso=print) -> list[str]:
    """Faz a cópia na primeira pasta (ou numa temporária se só for FTP/e-mail), copia para as demais e envia. Devolve o resumo."""
    if not banco.strip():
        raise ErroBackup("informe o banco de dados")
    if not (pastas or ftp or email):
        raise ErroBackup("escolha para onde enviar a cópia")
    for pasta in pastas:
        if pasta_proibida(Path(pasta)):
            raise ErroBackup(f"pasta não permitida: {pasta}\nEscolha outra pasta, um pen-drive ou a rede")
    resumo: list[str] = []
    tmp = None
    try:
        if not pastas:
            tmp = tempfile.mkdtemp()
        onde = pastas[0] if pastas else tmp
        primeiro = fazer_copia_unica(banco, onde, progresso) if unico else fazer_copia(banco, onde)
        if unico:
            resumo += ["Um arquivo só: restaura no OpenSAC e no Tecnobyte", "Conferência das duas partes: ok"]
        elif verificar:
            verificar_integridade(primeiro)
            resumo.append("Conferência da cópia: ok")
        if pastas:
            resumo.append(f"Pasta: {primeiro}")
        for pasta in pastas[1:]:
            destino = Path(pasta)
            destino.mkdir(parents=True, exist_ok=True)
            shutil.copy2(primeiro, destino / primeiro.name)
            resumo.append(f"Pasta: {destino / primeiro.name}")
        if ftp:
            enviar_ftp(primeiro, **ftp)
            resumo.append("Enviado por FTP")
        if email:
            enviar_email(primeiro, **email)
            resumo.append("Enviado por e-mail")
        _marcar_feito(banco)
    finally:
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)
    return resumo


def detectar_nuvens() -> list[tuple[str, str]]:
    """Pastas dos aplicativos de nuvem já instalados neste PC (Google Drive, OneDrive, Dropbox, TeraBox).
    O próprio aplicativo envia o que cair na pasta; o OpenSAC só precisa copiar a cópia para lá."""
    import os
    home = Path.home()
    candidatos = [("Google Drive", home / "Google Drive"), ("Google Drive", home / "Meu Drive"),
                  ("OneDrive", home / "OneDrive"), ("Dropbox", home / "Dropbox"),
                  ("TeraBox", home / "TeraBox"), ("TeraBox", home / "Terabox"), ("TeraBox", home / "Documents" / "TeraBox")]
    if os.name == "nt":
        for letra in "GHIJ":
            for nome in ("My Drive", "Meu Drive"):
                candidatos.append(("Google Drive", Path(f"{letra}:/") / nome))
    achadas, vistas = [], set()
    for nome, caminho in candidatos:
        try:
            if caminho.is_dir() and str(caminho) not in vistas:
                vistas.add(str(caminho))
                achadas.append((nome, str(caminho)))
        except OSError:
            continue
    return achadas
