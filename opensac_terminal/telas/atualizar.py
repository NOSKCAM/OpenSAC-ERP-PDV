"""Ferramentas > Atualizar o OpenSAC: aplica um arquivo de atualização (assinado), pega a do servidor ou volta à
versão anterior. O código novo vale ao abrir o programa de novo (o botão já reabre)."""
import os
import sys
import tempfile
import threading
import time
import tkinter as tk
from datetime import date
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from opensac_core import atualizacao as A
from opensac_terminal.cliente import ErroApi
from opensac_terminal.telas.base import Janela, ler_config, quadro, salvar_config


class JanelaAtualizar(Janela):
    ABRE_SEM_SERVIDOR = True
    AJUDA = "atualizar"

    def __init__(self, app):
        super().__init__(app, "Atualizar o OpenSAC", "560x430")
        q, c = quadro(self, "Versão")
        q.pack(fill="x", padx=12, pady=(16, 6))
        self.rotulo = ttk.Label(c, style="Card.TLabel", justify="left")
        self.rotulo.pack(anchor="w")
        q, c = quadro(self, "Atualizar")
        q.pack(fill="x", padx=12, pady=6)
        for texto, cmd in (("📂 Aplicar arquivo de atualização…", self.aplicar_arquivo),
                           ("🌐 Pegar a atualização do servidor", self.do_servidor),
                           ("☁ Buscar atualização no GitHub", self.do_github),
                           ("⚙ Configurar GitHub (repositório e token)…", self.configurar_github),
                           ("↩ Voltar à versão anterior", self.voltar)):
            ttk.Button(c, text=texto, command=cmd).pack(anchor="w", pady=2, fill="x")
        self.v_avisar = tk.BooleanVar(self, value=bool(ler_config().get("avisar_versao_nova", True)))
        ttk.Checkbutton(c, text="Avisar quando sair versão nova", variable=self.v_avisar,
                        command=lambda: salvar_config(avisar_versao_nova=self.v_avisar.get())).pack(anchor="w", pady=(6, 0))
        ttk.Label(self, text="A atualização é conferida (assinatura digital) antes de instalar. Atualize primeiro o computador do "
                             "servidor: ele liga de novo sozinho, e os terminais pegam a mesma versão dele.",
                  style="Suave.TLabel", wraplength=520, justify="left").pack(anchor="w", padx=14, pady=(6, 10))
        self.mostrar()
        self.bind("<Escape>", lambda _e: self.destroy())

    def mostrar(self) -> str:
        texto = f"Em uso: {A.versao_em_uso()}   ·   Instalada (do instalador): {A.versao_base()}"
        self.rotulo.config(text=texto)
        return texto

    def aplicar_arquivo(self, arquivo: str | None = None) -> dict | None:
        arquivo = arquivo or filedialog.askopenfilename(parent=self, title="Arquivo de atualização do OpenSAC",
                                                        filetypes=[("Atualização do OpenSAC", "*" + A.EXTENSAO)])
        if not arquivo:
            return None
        try:
            info = A.aplicar(Path(arquivo))
        except (A.ErroAtualizacao, OSError) as e:
            messagebox.showerror("Atualizar", str(e), parent=self)
            return None
        self._pronto(info)
        return info

    def do_servidor(self, perguntar: bool = True) -> dict | None:
        return self._instalar(_pacote_do_servidor, "Este computador já está com a versão do servidor.")

    def do_github(self, perguntar: bool = True) -> dict | None:
        """Última versão publicada (no computador do servidor; os terminais pegam dele)."""
        return self._instalar(lambda _api: A.buscar_github(), "Já está com a versão mais nova publicada no GitHub.", perguntar)

    def _instalar(self, baixar, nada_novo: str, perguntar: bool = False) -> dict | None:
        """Baixa sem travar a tela, instala, liga o servidor de novo (se for aqui) e reabre o programa."""
        if perguntar:
            achou, erro = self._esperando("Procurando versão nova…", A.versao_publicada)
            if erro is None and not A.mais_nova(achou, A.versao_em_uso()):
                achou = None
            if erro is None and achou and not messagebox.askyesno(
                    "Atualizar", f"Há o OpenSAC {achou} publicado (este está com {A.versao_em_uso()}). Atualizar agora?", parent=self):
                return None
            if erro is None and not achou:
                messagebox.showinfo("Atualizar", nada_novo, parent=self)
                return None
        achou, erro = self._esperando("Baixando a atualização…", lambda: baixar(self.app.api))
        if erro is not None:
            messagebox.showerror("Atualizar", str(erro), parent=self)
            return None
        if not achou:
            messagebox.showinfo("Atualizar", nada_novo, parent=self)
            return None
        with tempfile.NamedTemporaryFile(suffix=A.EXTENSAO, delete=False) as f:
            f.write(achou[1])
        try:
            return self.aplicar_arquivo(f.name)
        finally:
            os.unlink(f.name)

    def _esperando(self, texto: str, fazer) -> tuple:
        """Roda `fazer` noutra linha com um aviso na tela. Devolve (resultado, erro)."""
        aviso = tk.Toplevel(self)
        aviso.title("Atualizar")
        aviso.transient(self)
        aviso.protocol("WM_DELETE_WINDOW", lambda: None)
        ttk.Label(aviso, text=texto).pack(padx=28, pady=(18, 8))
        barra = ttk.Progressbar(aviso, mode="indeterminate", length=260)
        barra.pack(padx=28, pady=(0, 18))
        barra.start(12)
        aviso.grab_set()
        saida: list = [None, None]
        fim = tk.BooleanVar(self, value=False)

        def rodar():
            try:
                saida[0] = fazer()
            except (A.ErroAtualizacao, ErroApi, OSError) as e:
                saida[1] = e
            except Exception as e:  # noqa: BLE001 - nunca deixa o aviso preso na tela
                saida[1] = A.ErroAtualizacao(f"Não deu para atualizar: {e}")
        linha = threading.Thread(target=rodar, daemon=True)
        linha.start()

        def olhar():
            if linha.is_alive():
                self.after(150, olhar)
            else:
                fim.set(True)
        self.after(50, olhar)  # nunca direto: resposta imediata chegaria antes da espera e travaria a tela
        self.wait_variable(fim)
        aviso.destroy()
        return saida[0], saida[1]

    def _ligar_servidor_de_novo(self) -> str:
        """No computador do servidor: ele abre outra vez já na versão nova. Devolve o aviso, se não deu."""
        api = self.app.api
        if api is None or not self.app.neste_servidor():
            return ""

        def trocar():
            if not api.reiniciar_servidor():
                return True
            time.sleep(3)
            for _ in range(40):
                try:
                    api.atualizacao_do_servidor()
                except ErroApi as e:
                    if "sessão" in str(e):  # respondeu e não conhece mais a sessão: é o novo
                        return True
                time.sleep(1)
            return False
        ligou, erro = self._esperando("Ligando o servidor na versão nova…", trocar)
        return "" if ligou and erro is None else "\n\nReinicie este computador para o servidor também usar a versão nova."

    def configurar_github(self, repo: str | None = None, token: str | None = None) -> bool:
        from tkinter import simpledialog
        atual = A.config_github()
        if repo is None:
            repo = simpledialog.askstring("GitHub", "Repositório (dono/nome):", initialvalue=atual.get("repo", ""), parent=self)
            if not repo:
                return False
        if token is None:
            token = simpledialog.askstring("GitHub", "Token só de leitura (fica só neste computador).\n"
                                           "Deixe em branco para manter o atual.", show="•", parent=self)
            if token is None:
                return False
        try:
            A.salvar_config_github(repo, token or atual.get("token", ""))
        except (A.ErroAtualizacao, OSError) as e:
            messagebox.showerror("GitHub", str(e), parent=self)
            return False
        return True

    def voltar(self) -> str | None:
        if not messagebox.askyesno("Atualizar", "Voltar à versão anterior do OpenSAC?", parent=self):
            return None
        versao = A.voltar()
        self._reabrir(f"Voltou para a versão {versao}.")
        return versao

    def _pronto(self, info: dict) -> None:
        notas = f"\n\nO que mudou:\n{info['notas']}" if info.get("notas") else ""
        self._reabrir(f"Atualização {info['versao']} instalada.{notas}")

    def _reabrir(self, msg: str) -> None:
        """A versão já foi trocada: liga o servidor de novo (se for aqui) e reabre o programa."""
        self.mostrar()
        if not self.app._telas_deixam_sair():  # antes de tudo: com o servidor religado, a venda aberta não teria mais como ser guardada
            messagebox.showinfo("Atualizar", msg + "\n\nVale ao abrir o OpenSAC de novo.", parent=self)
            return
        msg += self._ligar_servidor_de_novo()
        if not getattr(sys, "frozen", False):  # rodando pelo código-fonte: só avisa
            messagebox.showinfo("Atualizar", msg + "\n\nVale ao abrir o OpenSAC de novo.", parent=self)
            return
        messagebox.showinfo("Atualizar", msg + "\n\nO OpenSAC vai fechar e abrir de novo. É só entrar outra vez.", parent=self)
        A.abrir_de_novo()
        self.app.destroy()


def _pacote_do_servidor(api) -> tuple[str, bytes] | None:
    """A mesma versão do servidor: o arquivo que ele guarda ou, se foi instalado pelo instalador, o publicado."""
    info = api.atualizacao_do_servidor()
    if not A.mais_nova(info["versao"], A.versao_em_uso()):
        return None
    if info.get("tem_pacote"):
        return info["versao"], api.baixar_atualizacao()
    achou = A.buscar_github()
    if not achou or achou[0] != info["versao"]:
        raise A.ErroAtualizacao(f"O servidor está com o OpenSAC {info['versao']} e não tem o arquivo para repassar. "
                                "Instale essa versão com o instalador.")
    return achou


INTERVALO_MS = 15 * 60_000  # com o programa aberto, olha de 15 em 15 minutos


def vigiar_atualizacao(app) -> None:
    """Ao entrar e de 15 em 15 minutos: saiu versão nova? Pergunta uma vez por dia (ou ao abrir de novo) e atualiza tudo sozinho.
    No computador do servidor vale a publicada; nos terminais, a do servidor. A consulta roda noutra linha: a tela não trava."""
    if getattr(app, "_vigia_atualizacao", None):
        app.after_cancel(app._vigia_atualizacao)
    app._vigia_atualizacao = app.after(INTERVALO_MS, vigiar_atualizacao, app)
    if app.api is None or not ler_config().get("avisar_versao_nova", True):
        return
    achado: dict = {}

    def consultar():
        try:
            achado.update(_procurar(app))
        except Exception:  # noqa: BLE001 - aviso de atualização nunca atrapalha o uso
            pass
        achado["fim"] = True
    threading.Thread(target=consultar, daemon=True).start()

    def olhar():
        if not achado.get("fim"):
            app.after(500, olhar)
        elif achado.get("versao"):
            _oferecer(app, achado)
    app.after(500, olhar)


def _procurar(app) -> dict:
    """{"versao", "de": "github" ou "servidor"} se há versão mais nova que a deste computador; {} se não há."""
    if app.neste_servidor():
        if not getattr(sys, "frozen", False) and not A.config_github().get("repo"):
            return {}  # rodando pelo código-fonte
        versao, de = A.versao_publicada(), "github"
    else:
        versao, de = app.api.atualizacao_do_servidor()["versao"], "servidor"
    return {"versao": versao, "de": de} if A.mais_nova(versao, A.versao_em_uso()) else {}


def _ocupado(app) -> bool:
    """Venda na tela ou janela pedindo resposta: o aviso espera, não atrapalha quem está atendendo."""
    return bool(app.grab_current()) or any(getattr(j, "itens", None) and getattr(j, "vendo", None) is None for j in app.winfo_children())


def _oferecer(app, achado: dict) -> bool:
    adiada = (achado["versao"], date.today())
    if app.api is None or getattr(app, "_atualizacao_adiada", None) == adiada:
        return False
    if _ocupado(app):
        app.after(60_000, _oferecer, app, achado)
        return False
    app._atualizacao_adiada = adiada  # respondeu “Não”: só pergunta de novo amanhã ou ao abrir o programa
    resto = ("\n\nOs outros computadores e os celulares vão precisar entrar de novo." if achado["de"] == "github" else "")
    if not messagebox.askyesno("Atualização", f"Saiu o OpenSAC {achado['versao']} (este está com {A.versao_em_uso()}).\n\n"
                               f"Deseja atualizar agora? Leva cerca de um minuto.{resto}", parent=app):
        return False
    j = JanelaAtualizar(app)
    (j.do_github if achado["de"] == "github" else j.do_servidor)(perguntar=False)
    return True
