"""Ferramentas > Atualizar o OpenSAC: aplica um arquivo de atualização (assinado), pega a do servidor ou volta à
versão anterior. O código novo vale ao abrir o programa de novo (o botão já reabre)."""
import os
import subprocess
import sys
import tempfile
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from opensac_core import atualizacao as A
from opensac_terminal.cliente import ErroApi
from opensac_terminal.telas.base import Janela, quadro


class JanelaAtualizar(Janela):
    ABRE_SEM_SERVIDOR = True
    AJUDA = "atualizar"

    def __init__(self, app):
        super().__init__(app, "Atualizar o OpenSAC", "560x400")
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
        ttk.Label(self, text="A atualização é conferida (assinatura digital) antes de instalar. No computador do "
                             "servidor, aplique o arquivo ou busque no GitHub e reinicie o computador: os terminais "
                             "pegam a mesma do servidor.",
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
        try:
            info = self.app.api.atualizacao_do_servidor()
            if not info.get("tem_pacote") or not A.mais_nova(info["versao"], A.versao_em_uso()):
                messagebox.showinfo("Atualizar", "Este computador já está com a versão do servidor.", parent=self)
                return None
            dados = self.app.api.baixar_atualizacao()
        except ErroApi as e:
            messagebox.showerror("Atualizar", str(e), parent=self)
            return None
        with tempfile.NamedTemporaryFile(suffix=A.EXTENSAO, delete=False) as f:
            f.write(dados)
        try:
            return self.aplicar_arquivo(f.name)
        finally:
            os.unlink(f.name)

    def do_github(self, perguntar: bool = True) -> dict | None:
        """Baixa a última versão publicada no repositório (só no computador do servidor; os terminais pegam dele)."""
        if not A.config_github().get("repo") and not self.configurar_github():
            return None
        try:
            achou = A.buscar_github()
        except A.ErroAtualizacao as e:
            messagebox.showerror("Atualizar", str(e), parent=self)
            return None
        if not achou:
            messagebox.showinfo("Atualizar", "Já está com a versão mais nova publicada no GitHub.", parent=self)
            return None
        versao, dados = achou
        if perguntar and not messagebox.askyesno("Atualizar", f"Há o OpenSAC {versao} no GitHub. Instalar agora?", parent=self):
            return None
        with tempfile.NamedTemporaryFile(suffix=A.EXTENSAO, delete=False) as f:
            f.write(dados)
        try:
            return self.aplicar_arquivo(f.name)
        finally:
            os.unlink(f.name)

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
        self.mostrar()
        if not getattr(sys, "frozen", False):  # rodando pelo código-fonte: só avisa
            messagebox.showinfo("Atualizar", msg + "\n\nVale ao abrir o OpenSAC de novo.", parent=self)
            return
        if messagebox.askyesno("Atualizar", msg + "\n\nReabrir o OpenSAC agora?", parent=self):
            subprocess.Popen([sys.executable, *sys.argv[1:]], close_fds=True)
            self.app.destroy()


def avisar_se_servidor_tem_nova(app, janela: tk.Misc, _resultado: dict | None = None) -> bool:
    """Ao entrar: se há versão nova (GitHub, no servidor; ou no próprio servidor, nos terminais), oferece atualizar.
    As consultas de rede rodam numa linha separada: a tela não trava enquanto o GitHub ou o servidor respondem."""
    if _resultado is None:
        import threading
        resultado: dict = {}

        def consultar():
            try:
                resultado["github"] = _nova_no_github()
                if not resultado["github"]:
                    info = app.api.atualizacao_do_servidor()
                    if info.get("tem_pacote") and A.mais_nova(info["versao"], A.versao_em_uso()):
                        resultado["servidor"] = info["versao"]
            except Exception:  # noqa: BLE001 - aviso de atualização nunca atrapalha o uso
                pass
            resultado["fim"] = True
        threading.Thread(target=consultar, daemon=True).start()
        app.after(500, avisar_se_servidor_tem_nova, app, janela, resultado)
        return False
    if not _resultado.get("fim"):
        app.after(500, avisar_se_servidor_tem_nova, app, janela, _resultado)
        return False
    if not janela.winfo_exists():
        return False
    if _resultado.get("github"):
        if messagebox.askyesno("Atualização", f"Há o OpenSAC {_resultado['github']} publicado no GitHub (este está com "
                               f"{A.versao_em_uso()}). Atualizar agora?", parent=janela):
            JanelaAtualizar(app).do_github(perguntar=False)
        return True
    if _resultado.get("servidor"):
        if messagebox.askyesno("Atualização", f"O servidor tem o OpenSAC {_resultado['servidor']} (este está com "
                               f"{A.versao_em_uso()}). Atualizar este computador agora?", parent=janela):
            JanelaAtualizar(app).do_servidor()
        return True
    return False


def _nova_no_github() -> str | None:
    """No PC com o GitHub configurado (o do servidor), olha uma vez por dia se há versão nova publicada."""
    import datetime
    if not A.config_github().get("repo"):
        return None
    marca = A.pasta_dados() / "github_ultima_busca.txt"
    hoje = datetime.date.today().isoformat()
    try:
        if marca.exists() and marca.read_text(encoding="utf-8").strip() == hoje:
            return None
        marca.write_text(hoje, encoding="utf-8")
        achou = A.buscar_github()
    except (A.ErroAtualizacao, OSError):
        return None
    return achou[0] if achou else None
