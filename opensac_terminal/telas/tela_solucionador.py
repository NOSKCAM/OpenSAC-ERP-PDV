"""Janela do solucionador de problemas."""
import sqlite3
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk

from opensac_core.diagnostico import ICONE, Achado
from opensac_core.diagnostico import relatorio as relatorio_texto
from opensac_core.servicos import ErroNegocio
from opensac_terminal.cliente import ErroApi
from opensac_terminal.solucionador import diagnosticar_conexao, recuperar_acesso_admin
from opensac_terminal.telas.ajuda import abrir_ajuda
from opensac_terminal.telas.base import COR, Grade, Janela
from opensac_vault.backup import ErroBackup, conferir_opensac

PASTA_ICONES_FIX = Path(__file__).resolve().parents[1] / "assets" / "icones" / "fix"


class JanelaSolucionador(Janela):
    """Solucionador de problemas: conexão com o servidor + saúde do banco, com correção segura."""
    ABRE_SEM_SERVIDOR = True
    AJUDA = "solucionador"

    COR_STATUS = {"ok": "#16a34a", "aviso": "#d97706", "erro": "#dc2626"}

    def __init__(self, app, so_conexao: bool = False, endereco: str = ""):
        super().__init__(app, "Solucionador de problemas", "1020x560")
        self.so_conexao = so_conexao
        self.endereco = endereco or (app.api.base_url if app.api else "")
        self.achados: list[Achado] = []
        self._cabecalho()
        self.botoes = self._barra_fix([("Verificar de novo", self.executar, "verificar"),
                                       ("Corrigir o que for seguro", self.corrigir, "corrigir"),
                                       ("Salvar relatório", self.salvar_relatorio, "relatorio"), None,
                                       ("Recuperar acesso de administrador", self.recuperar_admin, "recuperar"),
                                       ("Suporte técnico", self.suporte, "suporte"), None,
                                       ("Passo a passo", lambda: abrir_ajuda(self.app, topico="instalacao"), "passo"),
                                       ("Manual do OpenSAC", self.manual, "manual"),
                                       ("Desempenho e aparência", lambda: janela_desempenho(self), "desempenho"),
                                       ("Ajuda", lambda: abrir_ajuda(self.app, topico="conexao"), "ajuda")])
        self.resumo = ttk.Label(self, style="Suave.TLabel", anchor="w")
        self.resumo.pack(fill="x", padx=16)
        meio = ttk.Frame(self)
        meio.pack(fill="both", expand=True, padx=12, pady=6)
        self.arvore = Grade(meio, columns=("verificacao", "resultado"), show="tree headings", height=12)
        self.arvore.heading("#0", text=""); self.arvore.column("#0", width=40, stretch=False)
        self.arvore.heading("verificacao", text="Verificação", anchor="w"); self.arvore.column("verificacao", width=250)
        self.arvore._manual.add("verificacao")  # largura fixa: os títulos das verificações cabem inteiros
        self.arvore.heading("resultado", text="Resultado", anchor="w"); self.arvore.column("resultado", width=520)
        for nome, cor in self.COR_STATUS.items():
            self.arvore.tag_configure(nome, foreground=cor)
        self.arvore.pack(fill="both", expand=True)
        self.arvore.bind("<<TreeviewSelect>>", lambda _e: self.mostrar_detalhe())
        self.detalhe = tk.Text(self, height=7, wrap="word", state="disabled", background=COR["card"],
                               relief="flat", font=(app.familia, 10))
        self.detalhe.pack(fill="x", padx=12, pady=(0, 12))
        self.after(50, self.executar)

    def _cabecalho(self):
        """Faixa de cima: ícone e nome do Fix + o resultado geral em destaque (verde, âmbar ou vermelho)."""
        faixa = tk.Frame(self, background=COR["fundo_escuro"])
        faixa.pack(fill="x")
        try:
            img = tk.PhotoImage(file=str(PASTA_ICONES_FIX.parent / "programas" / "fix.png"), master=self).subsample(3, 3)
            self._img_logo = img
            tk.Label(faixa, image=img, background=COR["fundo_escuro"]).pack(side="left", padx=(14, 8), pady=8)
        except tk.TclError:
            pass
        textos = tk.Frame(faixa, background=COR["fundo_escuro"])
        textos.pack(side="left", pady=8)
        tk.Label(textos, text="OpenSAC Fix", background=COR["fundo_escuro"], foreground="white",
                 font=(self.app.familia, 15, "bold")).pack(anchor="w")
        tk.Label(textos, text="Diagnóstico e solução de problemas", background=COR["fundo_escuro"],
                 foreground=COR["destaque"], font=(self.app.familia, 10)).pack(anchor="w")
        self.selo = tk.Label(faixa, text="Verificando…", background=COR["cinza"], foreground="white",
                             font=(self.app.familia, 11, "bold"), padx=14, pady=6)
        self.selo.pack(side="right", padx=14, pady=(22, 6))  # abaixo do "Ajuda · F1"

    def _barra_fix(self, itens) -> dict:
        """Barra com desenho + nome em cada botão (os desenhos ficam em assets/icones/fix)."""
        quadro = ttk.Frame(self, style="Card.TFrame", padding=5)
        quadro.pack(fill="x", padx=12, pady=(10, 4))
        botoes, coluna = {}, 0
        for item in itens:
            if item is None:
                ttk.Separator(quadro, orient="vertical").grid(row=0, column=coluna, sticky="ns", padx=4, pady=2)
                coluna += 1
                continue
            texto, comando, nome = item
            imagens = []
            for sufixo in ("", "_off"):
                try:
                    imagens.append(tk.PhotoImage(file=str(PASTA_ICONES_FIX / f"{nome}{sufixo}.png"), master=self))
                except tk.TclError:
                    imagens = []
                    break
            self._imagens_fix = getattr(self, "_imagens_fix", []) + imagens  # o Tk apaga imagens sem dono
            extra = dict(image=(imagens[0], "disabled", imagens[1]), compound="left") if imagens else {}
            b = ttk.Button(quadro, text=texto, command=comando, style="Barra.TButton", **extra)
            b.grid(row=0, column=coluna, padx=1)
            botoes[nome] = b
            coluna += 1
        # os botões ficam lado a lado e, se a janela estreitar, quebram em mais linhas (nenhum fica cortado)
        lista = list(botoes.values())
        for w in quadro.grid_slaves():
            w.grid_forget()

        def encaixar(_evento=None):
            largura, x, y, altura = max(quadro.winfo_width() - 10, 100), 0, 0, 0
            for w in lista:
                lw, lh = w.winfo_reqwidth(), w.winfo_reqheight()
                if x and x + lw > largura:
                    x, y = 0, y + altura + 4
                w.place(x=x, y=y)
                x, altura = x + lw + 4, max(altura, lh)
            quadro.configure(height=y + altura + 10)
        quadro.configure(height=40)
        quadro.pack_propagate(False)
        quadro.bind("<Configure>", encaixar)
        self.after_idle(encaixar)
        return botoes

    def manual(self):
        """Manual completo (tudo o que o programa faz, por área) no navegador."""
        from opensac_terminal.manual import abrir_manual
        try:
            return abrir_manual()
        except OSError as e:
            messagebox.showerror("Manual", f"Não foi possível abrir o manual: {e}", parent=self)
            return None

    def suporte(self):
        from opensac_terminal.telas.suporte import JanelaSuporte
        JanelaSuporte(self.app)

    def coletar(self) -> list[Achado]:
        achados = diagnosticar_conexao(self.endereco) if self.endereco else []
        if not self.so_conexao and self.app.api is not None:
            try:
                achados += [Achado(**d) for d in self.app.api.diagnostico()]
            except ErroApi as e:
                achados.append(Achado("banco", "Saúde do banco", "aviso", str(e),
                                      "Só admin e gerente veem a verificação do banco."))
        return achados

    def executar(self):
        self.achados = self.coletar()
        self.arvore.delete(*self.arvore.get_children())
        for i, a in enumerate(self.achados):
            self.arvore.insert("", "end", iid=str(i), text=ICONE[a.status], values=(a.titulo, a.detalhe), tags=(a.status,))
        erros = sum(a.status == "erro" for a in self.achados)
        avisos = sum(a.status == "aviso" for a in self.achados)
        self.resumo.config(text="Tudo certo." if not (erros or avisos) else f"{erros} problema(s) e {avisos} aviso(s). Clique numa linha para ver o que fazer.")
        if erros:
            self.selo.config(text=f"✖ {erros} problema(s)", background=COR["vermelho"])
        elif avisos:
            self.selo.config(text=f"⚠ {avisos} aviso(s)", background=COR["ambar"])
        else:
            self.selo.config(text="✔ Tudo certo", background=COR["acento"])
        pode = any(a.corrigivel for a in self.achados)
        self.botoes["corrigir"].state(["!disabled"] if pode else ["disabled"])
        self.mostrar_detalhe()

    def mostrar_detalhe(self):
        sel = self.arvore.selection()
        texto = ""
        if sel:
            a = self.achados[int(sel[0])]
            texto = a.detalhe + "".join(f"\n  · {i}" for i in a.itens)
            if a.sugestao and a.status != "ok":
                texto += f"\n\nO que fazer: {a.sugestao}"
        self.detalhe.config(state="normal")
        self.detalhe.delete("1.0", "end")
        self.detalhe.insert("1.0", texto)
        self.detalhe.config(state="disabled")

    def corrigir(self) -> bool:
        if not messagebox.askyesno("Corrigir", "O sistema vai fazer uma cópia do banco e aplicar só as correções seguras. Continuar?"):
            return False
        try:
            r = self.app.api.corrigir_diagnostico()
        except ErroApi as e:
            messagebox.showerror("Corrigir", str(e))
            return False
        messagebox.showinfo("Corrigir", ("\n".join(r["feito"]) or "Nada para corrigir.")
                            + (f"\n\nCópia de segurança no servidor:\n{r['copia']}" if r["copia"] else ""))
        self.executar()
        return True

    def recuperar_admin(self, banco: str | None = None, login: str | None = None, senha: str | None = None) -> bool:
        """Para quem esqueceu a senha do admin. Só funciona no computador onde está o arquivo do banco."""
        if banco is None:
            if not messagebox.askyesno(
                    "Recuperar acesso", "Isto redefine a senha de um administrador direto no arquivo do banco.\n"
                    "Só funciona no computador do servidor. Continuar?"):
                return False
            banco = filedialog.askopenfilename(title="Arquivo do banco (opensac.db)", filetypes=[("Banco OpenSAC", "*.db")])
            if not banco:
                return False
            login = simpledialog.askstring("Recuperar acesso", "Usuário administrador a recuperar:", parent=self)
            senha = login and simpledialog.askstring("Recuperar acesso", "Nova senha (mínimo 10 caracteres):", show="•", parent=self)
        if not login or not senha:
            return False
        try:
            conferir_opensac(Path(banco))  # arquivo errado não ganha um administrador
            existia = recuperar_acesso_admin(banco, login, senha)
        except (ErroNegocio, ErroBackup, sqlite3.Error, OSError) as e:  # senha fraca, arquivo errado ou banco ilegível
            messagebox.showerror("Recuperar acesso", str(e))
            return False
        messagebox.showinfo("Recuperar acesso", ("Senha redefinida" if existia else "Administrador criado")
                            + f" para {login}.\nReinicie o servidor para encerrar as sessões abertas.")
        return True

    def texto_relatorio(self) -> str:
        return relatorio_texto(self.achados)

    def salvar_relatorio(self, caminho: str | None = None):
        caminho = caminho or filedialog.asksaveasfilename(defaultextension=".txt", initialfile="relatorio-opensac.txt")
        if caminho:
            Path(caminho).write_text(self.texto_relatorio() + "\n", encoding="utf-8")


OPCOES_DESEMPENHO = [  # (chave, rótulo, padrão, peso para máquina fraca)
    ("cantos_arredondados", "Cantos arredondados nos campos e quadros", True,
     "Leve. (Era o que deixava as telas lentas no Windows; já corrigido.)"),
    ("simbolos_botoes", "Símbolos coloridos nos botões (📦 🛒 💾…)", True,
     "Leve. Em PC fraco, cada tela leva uns 0,1–0,3 s a mais só na 1ª vez que abre."),
    ("fundo_menu_ativo", "Imagem de fundo no menu inicial", False,
     "Pesado em PC fraco: redesenha a imagem toda vez que a janela muda de tamanho."),
]


def janela_desempenho(self):
    """Opções que mudam o peso do programa. Padrão = modo leve. Valem ao abrir o OpenSAC de novo."""
    from opensac_terminal.telas.base import ler_config, salvar_config
    j = tk.Toplevel(self)
    j.title("Desempenho e aparência")
    j.configure(background=COR["fundo"])
    j.resizable(True, False)
    corpo = ttk.Frame(j, padding=16)
    corpo.pack(fill="both", expand=True)
    ttk.Label(corpo, text="Desempenho e aparência deste computador", style="Titulo.TLabel").pack(anchor="w")
    ttk.Label(corpo, text="O padrão já é o modo mais leve. Mudanças valem ao abrir o OpenSAC de novo.",
              style="Suave.TLabel", wraplength=520).pack(anchor="w", pady=(2, 10))
    cfg = ler_config()
    variaveis = {}
    for chave, rotulo, padrao, peso in OPCOES_DESEMPENHO:
        variaveis[chave] = tk.BooleanVar(value=bool(cfg.get(chave, padrao)))
        ttk.Checkbutton(corpo, text=rotulo, variable=variaveis[chave]).pack(anchor="w", pady=(6, 0))
        ttk.Label(corpo, text=f"{'padrão: ligado' if padrao else 'padrão: desligado'} — {peso}", style="Suave.TLabel",
                  wraplength=520).pack(anchor="w", padx=(24, 0))
    botoes = ttk.Frame(corpo)
    botoes.pack(fill="x", pady=(14, 0))

    def salvar():
        salvar_config(**{k: v.get() for k, v in variaveis.items()})
        messagebox.showinfo("Desempenho e aparência", "Salvo. Feche e abra o OpenSAC para valer.", parent=j)
        j.destroy()

    def padrao():
        for chave, _r, valor, _p in OPCOES_DESEMPENHO:
            variaveis[chave].set(valor)
    ttk.Button(botoes, text="Salvar", style="Primario.TButton", command=salvar).pack(side="right")
    ttk.Button(botoes, text="Voltar ao padrão (leve)", command=padrao).pack(side="right", padx=6)
    ttk.Button(botoes, text="Fechar", command=j.destroy).pack(side="left")
    return j

