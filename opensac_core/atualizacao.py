"""Atualizações sem recompilar: um arquivo .opensac-atualizacao (zip) com o código novo, assinado por nós.

Dentro do zip: manifesto.json (versão, versão mínima instalada, notas, sha256 de cada arquivo), assinatura.bin
(Ed25519 do manifesto) e codigo/<pacotes>. Aplicar = conferir a assinatura e cada arquivo, extrair em
<dados>/codigo/<versão>/ e marcar essa versão em codigo/atual.txt. O OpenSAC.exe (instalador/opensac.py) carrega o
código dessa pasta no lugar do que veio compilado. A versão anterior fica guardada (Voltar à versão anterior).
"""
from __future__ import annotations

import hashlib
import http.client
import io
import json
import os
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
import zipfile
import zlib
from pathlib import Path

from opensac_core.assinatura import assinar, chave_publica, verificar

CHAVE_PUBLICA = bytes.fromhex("bc941d86558e3a2fbda48366e18938aacce75eb4ce2dc5c96328f297cf3e9ab4")
PACOTES = ("opensac_core", "opensac_server", "opensac_terminal", "opensac_backup", "opensac_vendedor",
           "opensac_vault", "opensac_printcraft")
EXTENSAO = ".opensac-atualizacao"
GUARDAR = 3  # versões antigas mantidas para voltar


class ErroAtualizacao(Exception):
    pass


def pasta_dados() -> Path:
    return Path(os.environ.get("PROGRAMDATA") or Path.home()) / "OpenSAC"


def versao_base() -> str:
    return os.environ.get("OPENSAC_VERSAO_BASE", "0.0.0")


def versao_em_uso() -> str:
    return os.environ.get("OPENSAC_VERSAO") or versao_base()


def _numeros(v: str) -> tuple:
    return tuple(int(x) for x in str(v).split(".") if x.isdigit())


def gerar_pacote(raiz: Path, versao: str, privada: bytes, destino: Path, notas: str = "",
                 base_minima: str = "1.0.0") -> Path:
    """Junta o código (sem __pycache__ nem bancos) e assina. Usado por quem faz a atualização (instalador/)."""
    arquivos = {}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for pacote in PACOTES:
            for p in sorted((raiz / pacote).rglob("*")):
                if p.is_dir() or "__pycache__" in p.parts or p.suffix in (".pyc", ".db", ".fdb", ".bkp"):
                    continue
                nome = p.relative_to(raiz).as_posix()
                dados = p.read_bytes()
                arquivos[nome] = hashlib.sha256(dados).hexdigest()
                z.writestr("codigo/" + nome, dados)
        manifesto = json.dumps({"versao": versao, "base_minima": base_minima, "notas": notas,
                                "arquivos": arquivos}, ensure_ascii=False, indent=1).encode()
        z.writestr("manifesto.json", manifesto)
        z.writestr("assinatura.bin", assinar(privada, manifesto))
    destino = Path(destino)
    if destino.is_dir():
        destino = destino / f"OpenSAC-{versao}{EXTENSAO}"
    destino.write_bytes(buf.getvalue())
    return destino


def ler_pacote(arquivo: Path, publica: bytes = CHAVE_PUBLICA) -> dict:
    """Confere assinatura e arquivos; devolve o manifesto. Qualquer problema -> ErroAtualizacao (nada é instalado)."""
    try:
        return _ler_pacote(arquivo, publica)
    except (zipfile.BadZipFile, zlib.error, EOFError, NotImplementedError, RuntimeError, KeyError, TypeError, ValueError) as e:
        raise ErroAtualizacao("A atualização está corrompida: baixe o arquivo de novo.") from e


def _ler_pacote(arquivo: Path, publica: bytes) -> dict:
    try:
        z = zipfile.ZipFile(arquivo)
    except (OSError, zipfile.BadZipFile) as e:
        raise ErroAtualizacao("O arquivo não é uma atualização do OpenSAC (ou está corrompido).") from e
    with z:
        try:
            manifesto = z.read("manifesto.json")
            assinatura = z.read("assinatura.bin")
        except KeyError as e:
            raise ErroAtualizacao("O arquivo não é uma atualização do OpenSAC.") from e
        if not verificar(publica, manifesto, assinatura):
            raise ErroAtualizacao("Assinatura inválida: esta atualização não foi feita pelo OpenSAC ou foi alterada.")
        info = json.loads(manifesto)
        nomes = set(z.namelist())
        for nome, sha in info["arquivos"].items():
            if ".." in nome.split("/") or nome.startswith("/") or "codigo/" + nome not in nomes:
                raise ErroAtualizacao(f"Atualização incompleta ou inválida ({nome}).")
            if hashlib.sha256(z.read("codigo/" + nome)).hexdigest() != sha:
                raise ErroAtualizacao(f"Arquivo corrompido dentro da atualização ({nome}).")
    return info


def aplicar(arquivo: Path, dados: Path | None = None, publica: bytes = CHAVE_PUBLICA) -> dict:
    """Instala a atualização (vale ao abrir o OpenSAC de novo). Devolve o manifesto."""
    info = ler_pacote(arquivo, publica)
    if _numeros(versao_base()) < _numeros(info["base_minima"]):
        raise ErroAtualizacao(f"Esta atualização precisa do OpenSAC {info['base_minima']} ou mais novo instalado "
                              f"(este é {versao_base()}). Instale o instalador novo.")
    raiz = Path(dados or pasta_dados()) / "codigo"
    versao = str(info["versao"])
    if not versao.replace(".", "").isdigit():
        raise ErroAtualizacao("Versão inválida na atualização.")
    final, tmp = raiz / versao, raiz / (versao + ".tmp")
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    with zipfile.ZipFile(arquivo) as z:
        for nome in info["arquivos"]:
            alvo = tmp / nome
            alvo.parent.mkdir(parents=True, exist_ok=True)
            alvo.write_bytes(z.read("codigo/" + nome))
    shutil.rmtree(final, ignore_errors=True)
    tmp.rename(final)
    pacotes = raiz / "pacotes"  # o servidor repassa este arquivo aos terminais
    pacotes.mkdir(exist_ok=True)
    shutil.copyfile(arquivo, pacotes / f"OpenSAC-{versao}{EXTENSAO}")
    _marcar(raiz, versao)
    _limpar(raiz, versao)
    return info


def _marcar(raiz: Path, versao: str | None) -> None:
    atual = raiz / "atual.txt"
    anterior = atual.read_text(encoding="utf-8").strip() if atual.exists() else ""
    if versao:
        if anterior and anterior != versao:
            (raiz / "anterior.txt").write_text(anterior, encoding="utf-8")
        atual.write_text(versao, encoding="utf-8")
    elif atual.exists():
        atual.unlink()


def _limpar(raiz: Path, atual: str) -> None:
    versoes = sorted((p for p in raiz.iterdir() if p.is_dir() and p.name[:1].isdigit() and not p.name.endswith(".tmp")),
                     key=lambda p: _numeros(p.name))
    for p in versoes[:-GUARDAR]:
        if p.name != atual:
            shutil.rmtree(p, ignore_errors=True)


def voltar(dados: Path | None = None) -> str:
    """Volta para a versão anterior (ou para a que veio no instalador). Devolve a versão que fica."""
    raiz = Path(dados or pasta_dados()) / "codigo"
    anterior = (raiz / "anterior.txt").read_text(encoding="utf-8").strip() if (raiz / "anterior.txt").exists() else ""
    if anterior and (raiz / anterior).is_dir():
        _marcar(raiz, anterior)
        (raiz / "anterior.txt").unlink()
        return anterior
    _marcar(raiz, None)
    return versao_base()


def ultimo_pacote(dados: Path | None = None) -> tuple[str, Path] | None:
    """Pacote da versão em uso neste PC (o servidor oferece aos terminais)."""
    raiz = Path(dados or pasta_dados()) / "codigo"
    atual = (raiz / "atual.txt").read_text(encoding="utf-8").strip() if (raiz / "atual.txt").exists() else ""
    arq = raiz / "pacotes" / f"OpenSAC-{atual}{EXTENSAO}"
    return (atual, arq) if atual and arq.exists() else None


def mais_nova(a: str, b: str) -> bool:
    return _numeros(a) > _numeros(b)


# ---------- buscar no GitHub (repositório privado; só o computador do servidor precisa) ----------
GITHUB_API = "https://api.github.com"
PUBLICADA = "https://raw.githubusercontent.com/NOSKCAM/OpenSAC-ERP-PDV/instaladores"


def config_github(dados: Path | None = None) -> dict:
    """Repositório e token (só leitura) guardados neste PC, fora do banco: não vão no backup nem na exportação."""
    arq = Path(dados or pasta_dados()) / "github.json"
    try:
        return json.loads(arq.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def salvar_config_github(repo: str, token: str, dados: Path | None = None) -> None:
    repo = repo.strip().removeprefix("https://github.com/").strip("/")
    if repo.count("/") != 1:
        raise ErroAtualizacao("Repositório no formato dono/nome (ex.: minhaloja/opensac-atualizacoes).")
    raiz = Path(dados or pasta_dados())
    raiz.mkdir(parents=True, exist_ok=True)
    arq = raiz / "github.json"
    arq.write_text(json.dumps({"repo": repo, "token": token.strip()}), encoding="utf-8")
    try:
        os.chmod(arq, 0o600)
    except OSError:
        pass


class _SemRedirecionar(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_a, **_k):
        return None  # o link do arquivo é seguido à mão, sem mandar o token para outro site


def _baixar(url: str, cabecalhos: dict, abrir=None) -> bytes:
    abrir = abrir or urllib.request.build_opener(_SemRedirecionar()).open
    pedido = urllib.request.Request(url, headers=cabecalhos)
    try:
        with abrir(pedido, timeout=60) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        if e.code in (301, 302, 303, 307, 308) and e.headers.get("Location"):
            with urllib.request.urlopen(urllib.request.Request(e.headers["Location"]), timeout=120) as r:
                return r.read()
        if e.code in (401, 403, 404):
            raise ErroAtualizacao("GitHub recusou: confira o repositório e o token (precisa ler “Contents”).") from e
        raise ErroAtualizacao(f"GitHub respondeu {e.code}.") from e
    except (ValueError, http.client.InvalidURL):  # letra que não cabe no endereço ou no token (acento, símbolo, pedaço de outro texto colado)
        raise ErroAtualizacao("O repositório ou o token do GitHub tem letra que não vale: copie e cole de novo.") from None
    except OSError as e:
        raise ErroAtualizacao(f"Sem acesso ao GitHub: {e}") from e


def _publicada_no_repositorio(cfg: dict, abrir=None) -> tuple[str, str, dict]:
    """Repositório configurado neste computador: (versão, endereço do arquivo, cabeçalhos)."""
    cab = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "OpenSAC"}
    if cfg.get("token"):
        cab["Authorization"] = f"Bearer {cfg['token']}"
    rel = json.loads(_baixar(f"{GITHUB_API}/repos/{cfg['repo']}/releases/latest", cab, abrir))
    versao = str(rel.get("tag_name", "")).lstrip("vV")
    asset = next((a for a in rel.get("assets", []) if str(a.get("name", "")).endswith(EXTENSAO)), None)
    if not asset or not versao.replace(".", "").isdigit():
        raise ErroAtualizacao("A última versão publicada no GitHub não tem arquivo de atualização.")
    return versao, asset["url"], cab | {"Accept": "application/octet-stream"}


def _publicada(abrir=None) -> tuple[str, str, str]:
    """Página pública dos instaladores (não precisa de conta nem de token): (versão, nome do arquivo, sha256)."""
    lista = _baixar(PUBLICADA + "/SHA256.txt", {"User-Agent": "OpenSAC"}, abrir).decode("utf-8", "replace")
    achadas = []
    for linha in lista.splitlines():
        partes = linha.split()
        if len(partes) == 2 and partes[1].startswith("OpenSAC-") and partes[1].endswith(EXTENSAO):
            versao = partes[1][len("OpenSAC-"):-len(EXTENSAO)]
            if versao.replace(".", "").isdigit():
                achadas.append((versao, partes[1], partes[0].lower()))
    if not achadas:
        raise ErroAtualizacao("Não achei a versão publicada no GitHub.")
    return max(achadas, key=lambda a: _numeros(a[0]))


def versao_publicada(dados: Path | None = None, abrir=None) -> str:
    """Só o número da última versão publicada (consulta pequena: dá para olhar várias vezes por dia)."""
    cfg = config_github(dados)
    if cfg.get("repo"):
        try:
            return _publicada_no_repositorio(cfg, abrir)[0]
        except ErroAtualizacao:  # token vencido ou repositório trocado: a página pública continua valendo
            pass
    return _publicada(abrir)[0]


def buscar_github(versao_atual: str | None = None, dados: Path | None = None, abrir=None) -> tuple[str, bytes] | None:
    """Última versão publicada: devolve (versão, arquivo) se for mais nova que a em uso. Sai do repositório configurado neste
    computador; sem ele, da página pública. A assinatura é conferida depois, ao aplicar: o GitHub só transporta."""
    atual, cfg = versao_atual or versao_em_uso(), config_github(dados)
    falha = None
    if cfg.get("repo"):
        try:
            versao, url, cab = _publicada_no_repositorio(cfg, abrir)
            return (versao, _baixar(url, cab, abrir)) if mais_nova(versao, atual) else None
        except ErroAtualizacao as e:
            falha = e
    try:
        versao, nome, soma = _publicada(abrir)
        if not mais_nova(versao, atual):
            return None
        pacote = _baixar(f"{PUBLICADA}/{nome}", {"User-Agent": "OpenSAC"}, abrir)
    except ErroAtualizacao as e:
        raise (falha or e) from None
    if hashlib.sha256(pacote).hexdigest() != soma:
        raise ErroAtualizacao("O arquivo chegou incompleto. Tente de novo.")
    return versao, pacote


# ---------- trocar de versão sem reiniciar o computador ----------
def versao_instalada(dados: Path | None = None) -> str:
    """A que vale ao abrir de novo (a que está rodando é versao_em_uso)."""
    atual = Path(dados or pasta_dados()) / "codigo" / "atual.txt"
    versao = atual.read_text(encoding="utf-8").strip() if atual.exists() else ""
    return versao if versao and mais_nova(versao, versao_base()) else versao_base()


def abrir_de_novo(argumentos: list[str] | None = None, **ambiente: str) -> subprocess.Popen:
    """Abre outra vez este mesmo programa, já com o código da versão instalada."""
    pronto = getattr(sys, "frozen", False)
    comando = [sys.executable, *(argumentos if argumentos is not None else sys.argv[1:] if pronto else sys.orig_argv[1:])]
    env = {k: v for k, v in os.environ.items() if k not in ("OPENSAC_VERSAO", "OPENSAC_ABERTO_COM_CLIQUE", "OPENSAC_REINICIO")}
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    return subprocess.Popen(comando, close_fds=True, env=env | ambiente)


__all__ = ["ErroAtualizacao", "abrir_de_novo", "aplicar", "buscar_github", "config_github", "salvar_config_github", "chave_publica", "gerar_pacote", "ler_pacote", "mais_nova", "ultimo_pacote",
           "versao_em_uso", "versao_instalada", "versao_publicada", "voltar"]
