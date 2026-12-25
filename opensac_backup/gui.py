"""Programa de backup: assistente em passos, igual ao original (Fazer cópia / Restaurar)."""
from __future__ import annotations

import json
import sys
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk

from opensac_backup import excluir as exclusao
from opensac_backup import nucleo
from opensac_terminal.telas.ajuda import abrir_ajuda
from opensac_terminal.telas.base import aplicar_estilo, em_portugues, manter_janela_na_frente, montar_grade, quadro

ARQ_PREFS = Path.home() / ".opensac_backup.json"


class JanelaBackup(tk.Tk):
    """Assistente em passos (Início / Voltar / Avançar / Concluir), como o programa de backup original."""

    def __init__(self, banco: str = "opensac.db"):
        super().__init__()
        self.title("OpenSAC Backup")
        self.geometry("780x580")
        self.minsize(760, 540)
        aplicar_estilo(self)
        manter_janela_na_frente(self)  # e os avisos do sistema saem em português
        self.var_operacao = tk.StringVar(value="backup")
        self.var_banco = tk.StringVar(value=banco)
        self.var_verificar = tk.BooleanVar(value=True)
        self.var_unico = tk.BooleanVar()
        self.var_email, self.var_ftp, self.var_pasta_on = tk.BooleanVar(), tk.BooleanVar(), tk.BooleanVar(value=True)
        self.var_nuvem_on, self.var_nuvem = tk.BooleanVar(), tk.StringVar()
        self.pastas: list[str] = []
        self.var_origem = tk.StringVar()
        self.dados_ftp = {k: tk.StringVar(value=v) for k, v in
                          (("servidor", ""), ("porta", "21"), ("usuario", ""), ("senha", ""), ("pasta", ""))}
        self.dados_email = {k: tk.StringVar(value=v) for k, v in
                            (("servidor", ""), ("porta", "587"), ("usuario", ""), ("senha", ""), ("para", ""))}
        self.fluxo: list[str] = ["inicio"]
        self.passo = 0
        self._ler_preferencias()
        self._montar_moldura()
        self.mostrar()

    def report_callback_exception(self, tipo, erro, _tb):
        """Erro que ninguém previu: avisa em vez de o botão simplesmente não fazer nada."""
        messagebox.showerror("OpenSAC Backup", f"Não deu certo: {em_portugues(erro) or tipo.__name__}", parent=self)

    # ---------- o que fica lembrado (a senha nunca é gravada) ----------
    def _ler_preferencias(self):
        try:
            p = json.loads(ARQ_PREFS.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        self.pastas = [str(x) for x in p.get("pastas", [])]
        self.var_nuvem.set(p.get("nuvem", ""))
        for var, chave, padrao in ((self.var_pasta_on, "usar_pasta", True), (self.var_nuvem_on, "usar_nuvem", False),
                                   (self.var_unico, "unico", False), (self.var_email, "usar_email", False), (self.var_ftp, "usar_ftp", False)):
            var.set(bool(p.get(chave, padrao)))
        for dados, chave in ((self.dados_ftp, "ftp"), (self.dados_email, "email")):
            for k, v in (p.get(chave) or {}).items():
                if k in dados and k != "senha":
                    dados[k].set(v)

    def gravar_preferencias(self):
        sem_senha = lambda dados: {k: v.get() for k, v in dados.items() if k != "senha"}  # noqa: E731
        try:
            ARQ_PREFS.write_text(json.dumps({
                "banco": self.var_banco.get(), "unico": self.var_unico.get(), "pastas": self.pastas, "nuvem": self.var_nuvem.get(),
                "usar_pasta": self.var_pasta_on.get(), "usar_nuvem": self.var_nuvem_on.get(),
                "usar_email": self.var_email.get(), "usar_ftp": self.var_ftp.get(),
                "ftp": sem_senha(self.dados_ftp), "email": sem_senha(self.dados_email)}), encoding="utf-8")
        except OSError:
            pass  # sem permissão: só não lembra

    # ---------- moldura fixa ----------
    def _montar_moldura(self):
        self.titulo = ttk.Label(self, text="", font=(None, 14), anchor="w")
        self.titulo.pack(fill="x", padx=16, pady=(12, 6))
        ttk.Separator(self).pack(fill="x")
        # o rodapé e os botões entram antes do miolo: com a janela baixa, quem encolhe é o miolo
        ttk.Label(self, text="OpenSAC · guarde as cópias em lugar seguro", style="Suave.TLabel").pack(side="bottom", pady=6)
        ttk.Separator(self).pack(side="bottom", fill="x")
        barra = ttk.Frame(self, padding=(14, 8))
        barra.pack(side="bottom", fill="x")
        ttk.Separator(self).pack(side="bottom", fill="x")
        self.corpo = ttk.Frame(self, padding=(20, 14))
        self.corpo.pack(fill="both", expand=True)
        self.b_inicio = ttk.Button(barra, text="⏮ Início", command=self.ir_inicio)
        self.b_inicio.pack(side="left")
        ttk.Button(barra, text="❓ Ajuda", command=lambda: abrir_ajuda(self, topico="backup")).pack(side="left", padx=8)
        self.b_avancar = ttk.Button(barra, text="Avançar ▶", style="Primario.TButton", command=self.avancar)
        self.b_avancar.pack(side="right")
        self.b_voltar = ttk.Button(barra, text="◀ Voltar", command=self.voltar)
        self.b_voltar.pack(side="right", padx=8)

    def mostrar(self):
        for w in self.corpo.winfo_children():
            w.destroy()
        nome = self.fluxo[self.passo]
        getattr(self, "_passo_" + nome)(self.corpo)
        ultimo = self.passo == len(self.fluxo) - 1 and nome != "inicio" and self._fluxo_completo(nome)
        self.b_avancar.config(text="✔ Concluir" if ultimo else "Avançar ▶")
        self.b_voltar.state(["!disabled"] if self.passo else ["disabled"])
        self.b_inicio.state(["!disabled"] if self.passo else ["disabled"])

    def _fluxo_completo(self, nome: str) -> bool:
        return nome in ("copia", "auto", "pastas", "nuvem", "email", "fim", "importar", "exportar", "excluir")

    def ir_inicio(self):
        self.fluxo, self.passo = ["inicio"], 0
        self.mostrar()

    def voltar(self):
        if self.passo:
            self.passo -= 1  # o caminho fica como estava: “Avançar” volta para o mesmo passo
            self.mostrar()

    def _proximos(self, nome: str) -> list[str]:
        if nome == "inicio":
            return {"backup": ["banco", "destino"], "restaurar": ["banco", "copia"], "auto": ["auto"],
                    "tecnobyte": ["importar"], "volta": ["exportar"], "excluir": ["excluir"]}[self.var_operacao.get()]
        return []

    def avancar(self):
        nome = self.fluxo[self.passo]
        if nome == "inicio":
            self.fluxo = ["inicio", *self._proximos("inicio")]
        elif nome == "destino":
            etapas = [n for n, on in (("ftp", self.var_ftp), ("email", self.var_email), ("nuvem", self.var_nuvem_on), ("pastas", self.var_pasta_on)) if on.get()]
            if etapas and etapas[-1] != "pastas" and self.var_pasta_on.get() is False:
                etapas.append("fim")  # sem pasta local, o último passo é o de nuvem/e-mail
            if not etapas:
                messagebox.showwarning("Backup", "Marque pelo menos um destino.", parent=self)
                return
            self.fluxo = self.fluxo[: self.passo + 1] + etapas
        elif self._fluxo_completo(nome) and self.passo == len(self.fluxo) - 1:
            self.concluir(nome)
            return
        if nome == "banco" and not self.var_banco.get().strip():
            messagebox.showwarning("Banco de dados", "Informe o endereço do banco de dados.", parent=self)
            return
        self.passo += 1
        self.mostrar()

    # ---------- passos ----------
    def _passo_inicio(self, c):
        self.titulo.config(text="Selecione a operação e clique em Avançar.")
        self.var_aviso = tk.StringVar()
        opcoes = (("backup", "Fazer uma cópia de segurança", "Use esta opção para criar um novo backup dos dados."),
                  ("restaurar", "Restaurar o banco de dados a partir de uma cópia de segurança",
                   "Todos os dados atuais serão substituídos pelos dados do backup."),
                  ("auto", "Backup automático do servidor", "Escolha a hora, a pasta e quantas cópias guardar."),
                  ("tecnobyte", "Importar do Tecnobyte",
                   "Traz pessoas, produtos, vendas e crediário do backup do SAC para um banco novo."),
                  ("volta", "Exportar para o Tecnobyte",
                   "Gera um backup que o SAC restaura, com o que foi feito no OpenSAC desde a importação."),
                  ("excluir", "Excluir a empresa deste computador",
                   "Guarda uma cópia e apaga os dados. O OpenSAC volta a abrir vazio, como na primeira vez."))
        for valor, texto, dica in opcoes:
            ttk.Radiobutton(c, text=texto, value=valor, variable=self.var_operacao).pack(anchor="w", pady=(10, 0))
            ttk.Label(c, text=dica, style="Suave.TLabel",
                      foreground="#c62828" if valor in ("restaurar", "excluir") else None).pack(anchor="w", padx=24)

    def _passo_banco(self, c):
        restaurando = self.var_operacao.get() == "restaurar"
        self.titulo.config(text="Confira as configurações do banco de dados e clique em Avançar.")
        self._campo(c, "Endereço do banco de dados do OpenSAC" + (" (será substituído)" if restaurando else ""),
                    self.var_banco, self._achar_banco)
        if not restaurando:
            ttk.Checkbutton(c, text="Verificar a integridade da cópia de segurança", variable=self.var_verificar).pack(anchor="w", pady=12)
            ttk.Checkbutton(c, text="Um arquivo só, que também restaura no Tecnobyte (demora alguns minutos)",
                            variable=self.var_unico).pack(anchor="w")
            self._linha_modelo(c).pack(fill="x", pady=(4, 0))

    def _linha_modelo(self, c, estilo: str = "", texto: str = "Suave.TLabel"):
        """O arquivo único parte do backup do Tecnobyte que foi importado: mostra se já está guardado e deixa escolher."""
        linha = ttk.Frame(c, style=estilo + "TFrame")
        try:
            tem = nucleo.caminho_modelo(self.var_banco.get().strip() or "opensac.db").is_file()
        except (OSError, ValueError):  # endereço impossível (comprido demais, com sinal proibido)
            tem = False
        self.rotulo_modelo = ttk.Label(linha, style=texto, text="Backup do Tecnobyte que foi importado: "
                                       + ("já guardado." if tem else "falta escolher."))
        self.rotulo_modelo.pack(side="left")
        ttk.Button(linha, text="Escolher…", command=self.escolher_modelo).pack(side="left", padx=8)
        return linha

    def escolher_modelo(self):
        r = filedialog.askopenfilename(parent=self, title="Backup do Tecnobyte que foi importado no OpenSAC",
                                       filetypes=[("Backup do Tecnobyte", "*.bkp *.fbk"), ("Todos", "*.*")])
        if not r:
            return
        try:
            nucleo.guardar_modelo(self.var_banco.get(), r)
        except Exception as e:  # noqa: BLE001 - mostra qualquer falha ao usuário
            messagebox.showerror("Backup do Tecnobyte", str(e), parent=self)
            return
        self.rotulo_modelo.config(text="Backup do Tecnobyte que foi importado: já guardado.")

    def _passo_destino(self, c):
        self.titulo.config(text="Selecione para onde enviar a cópia e clique em Avançar.")
        esq = ttk.Frame(c)
        esq.pack(side="left", anchor="n", padx=(0, 20))
        for texto, var in (("Pasta (neste PC, pen-drive ou rede)", self.var_pasta_on), ("Nuvem (Google Drive, OneDrive, TeraBox…)", self.var_nuvem_on),
                           ("E-mail", self.var_email), ("FTP", self.var_ftp)):
            ttk.Checkbutton(esq, text=texto, variable=var).pack(anchor="w", pady=11)
        aviso = tk.Label(c, text="Para maior segurança guarde as cópias em um local seguro, distante deste computador, "
                         "preferencialmente em outro ambiente físico.", bg="#f4f0b0", fg="#b71c1c", wraplength=340,
                         font=(None, 13, "bold"), relief="solid", bd=1, padx=10, pady=10)
        aviso.pack(side="left", fill="both", expand=True)

    def _passo_pastas(self, c):
        self.titulo.config(text="Informe as pastas onde deseja salvar.")
        barra = ttk.Frame(c)
        barra.pack(fill="x")
        ttk.Button(barra, text="➕ Adicionar", command=self.pasta_adicionar).pack(side="left")
        ttk.Button(barra, text="✏ Editar", command=self.pasta_editar).pack(side="left", padx=6)
        ttk.Button(barra, text="➖ Excluir", command=self.pasta_excluir).pack(side="left")
        self.grade = montar_grade(c, [("caminho", "Caminho", 560, "w", True)])
        self.grade.pack(fill="both", expand=True, pady=(8, 0))
        self._recarregar_pastas()

    def _passo_fim(self, c):
        self.titulo.config(text="Tudo pronto. Clique em Concluir para fazer a cópia.")

    def _passo_nuvem(self, c):
        self.titulo.config(text="Escolha a pasta da nuvem e clique em Avançar.")
        ttk.Label(c, text="A nuvem funciona por um aplicativo instalado neste PC (Google Drive para computador, OneDrive, TeraBox…).\n"
                  "Ele cria uma pasta e envia sozinho tudo o que cair nela. O OpenSAC copia o backup para essa pasta.",
                  wraplength=660).pack(anchor="w", pady=(0, 10))
        achadas = nucleo.detectar_nuvens()
        if achadas and not self.var_nuvem.get():
            self.var_nuvem.set(achadas[0][1])
        for nome, caminho in achadas:
            ttk.Radiobutton(c, text=f"{nome}  —  {caminho}", value=caminho, variable=self.var_nuvem).pack(anchor="w", pady=2)
        if not achadas:
            ttk.Label(c, text="Nenhum aplicativo de nuvem encontrado. Instale um deles e entre na sua conta, ou escolha a pasta abaixo.",
                      style="Suave.TLabel", wraplength=660).pack(anchor="w", pady=4)
        self._campo(c, "Outra pasta da nuvem", self.var_nuvem, self._achar_pasta_nuvem)

    def _achar_pasta_nuvem(self):
        r = filedialog.askdirectory(parent=self, title="Pasta da nuvem")
        if r:
            self.var_nuvem.set(r)

    def _passo_ftp(self, c):
        self.titulo.config(text="Informe os dados do servidor FTP.")
        for chave, rotulo, oculto in (("servidor", "Servidor FTP", False), ("porta", "Porta", False), ("usuario", "Usuário", False),
                                      ("senha", "Senha", True), ("pasta", "Pasta no servidor (opcional)", False)):
            ttk.Label(c, text=rotulo, style="Suave.TLabel").pack(anchor="w")
            ttk.Entry(c, textvariable=self.dados_ftp[chave], show="•" if oculto else "").pack(fill="x", pady=(0, 6))
        self._botao_teste(c, "Testar o FTP", "Entrou no servidor FTP: está tudo certo.", self.testar_ftp)

    def _passo_email(self, c):
        self.titulo.config(text="Informe os dados do e-mail que vai enviar a cópia.")
        for chave, rotulo, oculto in (("servidor", "Servidor de envio (SMTP), ex.: smtp.gmail.com", False), ("porta", "Porta (587 ou 465)", False),
                                      ("usuario", "Seu e-mail (usuário)", False), ("senha", "Senha ou senha de aplicativo", True),
                                      ("para", "Enviar a cópia para (mais de um: separe com vírgula)", False)):
            ttk.Label(c, text=rotulo, style="Suave.TLabel").pack(anchor="w")
            ttk.Entry(c, textvariable=self.dados_email[chave], show="•" if oculto else "").pack(fill="x", pady=(0, 6))
        self._botao_teste(c, "Testar o e-mail", "E-mail de teste enviado: confira a caixa de entrada.", self.testar_email)

    def _botao_teste(self, c, rotulo: str, certo: str, trabalho) -> None:
        linha = ttk.Frame(c)
        linha.pack(fill="x", pady=(4, 0))
        self.rotulo_imp = ttk.Label(linha, style="Suave.TLabel")

        def testar():
            self.rotulo_imp.config(text="Testando…")
            rotulo_ = self.rotulo_imp
            self._em_segundo_plano("Teste", trabalho(), lambda _r: rotulo_.config(text=certo),
                                   lambda: rotulo_.config(text="Não funcionou: confira os dados."))
        ttk.Button(linha, text=rotulo, command=testar).pack(side="left")
        self.rotulo_imp.pack(side="left", padx=10)

    def testar_ftp(self):
        d = self._dados(self.dados_ftp, 21)
        return lambda _p: nucleo.testar_ftp(**d)

    def testar_email(self):
        d = self._dados(self.dados_email, 587)
        return lambda _p: nucleo.enviar_email(None, **d)

    @staticmethod
    def _dados(vars_: dict, porta: int) -> dict:
        d = {k: v.get().strip() for k, v in vars_.items()}
        d["porta"] = int(d["porta"]) if d["porta"].isdigit() else porta
        return d

    def _passo_copia(self, c):
        self.titulo.config(text="Informe o endereço da cópia e clique em Concluir.")
        self._campo(c, "Endereço da cópia de segurança (.bkp, .zip, .osb ou .db)", self.var_origem, self._achar_origem)
        self.rotulo_conteudo = ttk.Label(c, text="", style="Suave.TLabel", wraplength=640)
        self.rotulo_conteudo.pack(anchor="w", pady=(4, 0))
        self.var_origem.trace_add("write", self._mostrar_conteudo)
        ttk.Label(c, text="O banco de dados atual será substituído pela cópia informada acima.\n"
                  "A restauração deixará os dados exatamente como estavam quando a cópia foi feita.\n"
                  "O banco atual é guardado ao lado antes de trocar.\n"
                  "Antes, feche o OpenSAC em todos os computadores e pare o servidor: com o banco em uso ela não começa.",
                  wraplength=640).pack(anchor="w", pady=16)

    def _passo_importar(self, c):
        self.titulo.config(text="Informe o backup do Tecnobyte e clique em Concluir.")
        self._campo(c, "Backup do Tecnobyte SAC (.bkp, .fbk ou .fdb)", self.var_origem, self._achar_origem)
        pasta = Path(self.var_banco.get() or "opensac.db").resolve().parent
        self.var_destino_imp = getattr(self, "var_destino_imp", tk.StringVar(value=str(pasta / "opensac_importado.db")))
        self._campo(c, "Banco novo do OpenSAC que será criado (precisa ainda não existir)", self.var_destino_imp,
                    lambda: self.var_destino_imp.set(filedialog.asksaveasfilename(parent=self, defaultextension=".db") or self.var_destino_imp.get()))
        self.var_imp_vendas = getattr(self, "var_imp_vendas", tk.BooleanVar(value=True))
        ttk.Checkbutton(c, text="Importar também as vendas e o crediário", variable=self.var_imp_vendas).pack(anchor="w", pady=(10, 0))
        self.var_imp_desde = getattr(self, "var_imp_desde", tk.StringVar())
        self._campo(c, "Só vendas a partir de (AAAA-MM-DD, vazio = todas)", self.var_imp_desde, None)
        self.rotulo_imp = ttk.Label(c, text="O backup original não é alterado. Pode levar alguns minutos em backups grandes.",
                                    style="Suave.TLabel", wraplength=640)
        self.rotulo_imp.pack(anchor="w", pady=14)

    def _passo_exportar(self, c):
        self.titulo.config(text="Exportar para o Tecnobyte: informe os arquivos e clique em Concluir.")
        self._campo(c, "Último backup do Tecnobyte (o mesmo que foi importado, ou um mais novo sem uso depois)", self.var_origem,
                    self._achar_origem)
        modelo = nucleo.caminho_modelo(self.var_banco.get() or "opensac.db")
        if not self.var_origem.get().strip() and modelo.is_file():
            self.var_origem.set(str(modelo))
        self.var_banco_exp = getattr(self, "var_banco_exp", tk.StringVar(value=self.var_banco.get()))
        self._campo(c, "Banco do OpenSAC", self.var_banco_exp,
                    lambda: self.var_banco_exp.set(filedialog.askopenfilename(parent=self) or self.var_banco_exp.get()))
        pasta = Path(self.var_banco.get() or "opensac.db").resolve().parent
        self.var_destino_exp = getattr(self, "var_destino_exp", tk.StringVar(
            value=str(pasta / f"Backup - Tecnobyte SAC - OpenSAC - {time.strftime('%d.%m.%Y - %H.%M.%S')}.bkp")))
        self._campo(c, "Novo backup que será gerado (.bkp, restaure no SAC pelo Tecnobyte Backup)", self.var_destino_exp,
                    lambda: self.var_destino_exp.set(filedialog.asksaveasfilename(parent=self, defaultextension=".bkp")
                                                     or self.var_destino_exp.get()))
        self.rotulo_imp = ttk.Label(c, text="Precisa do Firebird do SAC instalado neste computador (o servidor do SAC já tem). "
                                    "O backup de origem e o banco do OpenSAC não são alterados: pode exportar de novo quando quiser.",
                                    style="Suave.TLabel", wraplength=640)
        self.rotulo_imp.pack(anchor="w", pady=14)

    def _passo_excluir(self, c):
        self.titulo.config(text="Excluir a empresa: confira, digite EXCLUIR e clique em Concluir.")
        self._campo(c, "Endereço do banco de dados do OpenSAC", self.var_banco, self._achar_banco)
        self.rotulo_empresa = ttk.Label(c, text="", font=(None, 11, "bold"), wraplength=680)
        self.rotulo_empresa.pack(anchor="w", pady=(6, 8))
        self.var_pasta_exc = getattr(self, "var_pasta_exc", tk.StringVar(value=self.pastas[0] if self.pastas else ""))
        self._campo(c, "Antes, guardar uma cópia de tudo nesta pasta", self.var_pasta_exc,
                    lambda: self.var_pasta_exc.set(filedialog.askdirectory(parent=self, title="Pasta da cópia") or self.var_pasta_exc.get()))
        self.var_antigas_exc = tk.BooleanVar()
        ttk.Checkbutton(c, text="Apagar também as cópias antigas que o OpenSAC guardou neste computador", variable=self.var_antigas_exc).pack(anchor="w", pady=(8, 0))
        ttk.Label(c, text="Antes, feche o OpenSAC em todos os computadores e pare o servidor. Se a cópia falhar, nada é excluído. "
                  "O Tecnobyte não é mexido. As chaves do Pix e do banco também saem: anote-as se for voltar com esta cópia.",
                  style="Suave.TLabel", wraplength=680).pack(anchor="w", pady=8)
        linha = ttk.Frame(c)
        linha.pack(fill="x")
        ttk.Label(linha, text="Para confirmar, digite EXCLUIR:").pack(side="left")
        self.var_confirma_exc = tk.StringVar()
        ttk.Entry(linha, textvariable=self.var_confirma_exc, width=14).pack(side="left", padx=8)
        self.var_banco.trace_add("write", self._mostrar_empresa)
        self._mostrar_empresa()

    def _mostrar_empresa(self, *_):
        if not getattr(self, "rotulo_empresa", None) or not self.rotulo_empresa.winfo_exists():
            return
        try:
            r = exclusao.resumo(self.var_banco.get())
        except Exception as e:  # noqa: BLE001 - endereço ainda pela metade: só mostra o motivo
            self.rotulo_empresa.config(text=str(e))
            return
        n = lambda v: f"{v:,}".replace(",", ".")  # noqa: E731
        self.rotulo_empresa.config(text=f"Empresa: {r['empresa']}  ·  {n(r['produtos'])} produtos, {n(r['clientes'])} clientes, {n(r['vendas'])} vendas"
                                   + (f"\nAtenção: {n(r['esperando'])} venda(s) ainda não entraram no Tecnobyte." if r["esperando"] else ""))

    def excluir_empresa(self):
        banco, pasta, palavra, antigas = self.var_banco.get(), self.var_pasta_exc.get(), self.var_confirma_exc.get(), self.var_antigas_exc.get()
        self.rotulo_imp = self.titulo  # o andamento aparece no alto da janela
        self.titulo.config(text="Guardando e conferindo a cópia…")
        for b in (self.b_voltar, self.b_inicio):
            b.state(["disabled"])

        def pronto(r):
            messagebox.showinfo("Excluir a empresa", f"A empresa foi excluída deste computador.\n\nA cópia ficou em:\n{r['copia']}\n\n"
                                "Ligue o servidor para começar uma empresa nova: usuário ADM, senha 12345."
                                + ("\n\nEstes arquivos não puderam ser apagados:\n" + "\n".join(r["ficou"]) if r["ficou"] else ""), parent=self)
            self.ir_inicio()

        def falhou():
            self.titulo.config(text="Nada foi excluído.")
            for b in (self.b_voltar, self.b_inicio):
                b.state(["!disabled"])
        self._em_segundo_plano("Excluir a empresa", lambda _p: exclusao.excluir(banco, pasta, palavra, antigas), pronto, falhou)

    def exportar_tecnobyte(self):
        from opensac_vault.exportar_sac import exportar
        origem, banco = Path(self.var_origem.get().strip()), Path(self.var_banco_exp.get().strip())
        destino = Path(self.var_destino_exp.get().strip())
        if not origem.is_file() or not banco.is_file():
            messagebox.showwarning("Exportar", "Informe o backup do Tecnobyte e o banco do OpenSAC.", parent=self)
            return
        if destino.exists():
            messagebox.showwarning("Exportar", "Esse arquivo já existe e não será sobrescrito. Escolha outro nome.", parent=self)
            return

        def pronto(r):
            avisos = "\n".join(f"• {a}" for a in r["avisos"][:8])
            resumo = (f"{r['vendas_novas']} vendas novas, {r['vendas_estornadas']} canceladas, {r['titulos_baixados']} contas recebidas, "
                      f"{r['compras']} compras, {r['pessoas_novas'] + r['pessoas_alteradas']} pessoas e {r['produtos_novos'] + r['produtos_alterados']} produtos novos ou alterados.")
            fim = f"\n\n{avisos}\n\nBackup gerado em:\n{destino}"
            if r["diferencas"]:  # não esconde: quem decide restaurar precisa saber
                messagebox.showwarning("Exportar", "O backup foi gerado, mas a conferência achou diferença. NÃO restaure antes de resolver:\n"
                                       + "\n".join(f"• {d}" for d in r["diferencas"]) + f"\n\n{resumo}{fim}", parent=self)
            else:
                messagebox.showinfo("Exportar", f"Pronto, e a conferência bateu (estoque, contas, banco e vendas).\n{resumo}{fim}", parent=self)
            self.ir_inicio()

        self._em_segundo_plano("Exportar", lambda progresso: exportar(origem, banco, destino, progresso=progresso), pronto)

    def _em_segundo_plano(self, titulo: str, trabalho, ao_terminar, ao_falhar=None):
        """Roda `trabalho(progresso)` sem travar a janela; mostra o andamento em self.rotulo_imp."""
        import queue
        import threading
        fila: queue.Queue = queue.Queue()
        self.b_avancar.state(["disabled"])

        def rodar():
            try:
                fila.put(("ok", trabalho(lambda t: fila.put(("msg", t)))))
            except Exception as e:  # noqa: BLE001 - mostra qualquer falha ao usuário
                fila.put(("erro", str(e)))

        def olhar():
            fim = None
            while not fila.empty():
                tipo, valor = fila.get()
                if tipo == "msg":
                    self.rotulo_imp.config(text=valor.strip())
                else:
                    fim = (tipo, valor)
            if fim is None:
                self.after(300, olhar)
                return
            self.b_avancar.state(["!disabled"])
            if fim[0] == "erro":
                if ao_falhar:
                    ao_falhar()
                messagebox.showerror(titulo, fim[1], parent=self)
                return
            ao_terminar(fim[1])

        threading.Thread(target=rodar, daemon=True).start()
        self.after(300, olhar)

    def importar_tecnobyte(self):
        from opensac_vault.importar_sac import importar
        origem, destino = Path(self.var_origem.get().strip()), Path(self.var_destino_imp.get().strip())
        if not origem.is_file():
            messagebox.showwarning("Importar", "Informe o arquivo do backup do Tecnobyte.", parent=self)
            return
        if destino.exists():
            messagebox.showwarning("Importar", "Esse banco já existe e não será sobrescrito. Escolha outro nome.", parent=self)
            return
        def pronto(r):
            if origem.suffix.lower() != ".fdb":  # fica ao lado do banco novo: é dele que sai o arquivo único e a exportação
                try:
                    nucleo.guardar_modelo(destino, origem)
                except Exception as e:  # noqa: BLE001 - a importação está feita; só o arquivo único vai pedir o backup de novo
                    messagebox.showwarning("Importar", f"Não consegui guardar uma cópia do backup do Tecnobyte: {e}", parent=self)
            messagebox.showinfo("Importar", f"Pronto: {r['clientes']} clientes, {r['vendedores']} vendedores, {r['produtos']} produtos "
                                f"e {r['vendas']} vendas.\nBanco criado em:\n{destino}", parent=self)
            self.ir_inicio()

        self._em_segundo_plano("Importar", lambda progresso: importar(
            origem, destino, vendas=self.var_imp_vendas.get(), desde=self.var_imp_desde.get().strip() or None, progresso=progresso),
            pronto, lambda: destino.unlink(missing_ok=True))

    def _passo_auto(self, c):
        self.titulo.config(text="Backup automático do servidor.")
        self._montar_automatico(c)

    def _mostrar_conteudo(self, *_):
        try:
            self.rotulo_conteudo.config(text=nucleo.listar(self.var_origem.get()) if self.var_origem.get().strip() else "")
        except tk.TclError:
            pass  # o passo já foi trocado

    # ---------- pastas ----------
    def _recarregar_pastas(self):
        self.grade.delete(*self.grade.get_children())
        for i, p in enumerate(self.pastas):
            self.grade.insert("", "end", iid=str(i), values=(p,))

    def _pasta_escolhida(self):
        sel = self.grade.selection()
        return sel[0] if sel else None

    def pasta_adicionar(self):
        r = filedialog.askdirectory(parent=self, title="Pasta para salvar a cópia", mustexist=False)
        if r and r not in self.pastas:
            self.pastas.append(r)
            self._recarregar_pastas()

    def pasta_editar(self):
        sel = self._pasta_escolhida()
        if sel is None:
            return
        novo = simpledialog.askstring("Editar pasta", "Caminho da pasta:", initialvalue=self.pastas[int(sel)], parent=self)
        if novo and novo.strip():
            self.pastas[int(sel)] = novo.strip()
            self._recarregar_pastas()

    def pasta_excluir(self):
        sel = self._pasta_escolhida()
        if sel is not None:
            del self.pastas[int(sel)]
            self._recarregar_pastas()

    # ---------- concluir ----------
    def concluir(self, nome: str):
        if nome == "auto":
            self.salvar_auto()
        elif nome == "importar":
            self.importar_tecnobyte()
        elif nome == "exportar":
            self.exportar_tecnobyte()
        elif nome == "excluir":
            self.excluir_empresa()
        elif nome in ("pastas", "nuvem", "email", "fim"):
            self.copiar()
        else:
            self.restaurar()

    def _opcao_ftp(self):
        if not self.var_ftp.get():
            return None
        return self._dados(self.dados_ftp, 21)

    def _opcao_email(self):
        if not self.var_email.get():
            return None
        return self._dados(self.dados_email, 587)

    def copiar(self):
        pastas = list(self.pastas) if self.var_pasta_on.get() else []
        if self.var_nuvem_on.get():
            if not self.var_nuvem.get().strip():
                messagebox.showwarning("Backup", "Escolha a pasta da nuvem.", parent=self)
                return
            pastas.append(str(Path(self.var_nuvem.get().strip()) / "OpenSAC Backup"))
        if self.var_pasta_on.get() and not self.pastas:
            messagebox.showwarning("Backup", "Adicione pelo menos uma pasta.", parent=self)
            return
        if self.var_unico.get():
            self._copiar_unico(pastas)
            return
        self.config(cursor="watch")
        self.update_idletasks()
        try:
            resumo = nucleo.fazer_copia_completa(self.var_banco.get(), pastas, self.var_verificar.get(),
                                                 self._opcao_ftp(), self._opcao_email())
        except Exception as e:  # mostra qualquer falha em vez de fechar o programa
            messagebox.showerror("Backup", str(e), parent=self)
            return
        finally:
            self.config(cursor="")
        messagebox.showinfo("Backup", "Cópia concluída.\n\n" + "\n".join(resumo), parent=self)
        self.ir_inicio()

    def _copiar_unico(self, pastas):
        if not nucleo.caminho_modelo(self.var_banco.get()).is_file():
            messagebox.showwarning("Backup", "Falta o backup do Tecnobyte que foi importado.\n"
                                   "Volte ao passo do banco de dados e clique em Escolher…", parent=self)
            return
        self.rotulo_imp = self.titulo  # o andamento aparece no alto da janela
        self.titulo.config(text="Fazendo a cópia… pode continuar usando o OpenSAC.")
        self.b_voltar.state(["disabled"])
        self.b_inicio.state(["disabled"])
        banco, ftp, email = self.var_banco.get(), self._opcao_ftp(), self._opcao_email()

        def pronto(resumo):
            messagebox.showinfo("Backup", "Cópia concluída.\n\n" + "\n".join(resumo), parent=self)
            self.ir_inicio()

        def falhou():
            self.titulo.config(text="A cópia não foi feita.")
            self.b_voltar.state(["!disabled"])
            self.b_inicio.state(["!disabled"])
        self._em_segundo_plano("Backup", lambda progresso: nucleo.fazer_copia_completa(
            banco, pastas, True, ftp, email, unico=True, progresso=progresso), pronto, falhou)

    def restaurar(self):
        origem = self.var_origem.get()
        senha = None
        if nucleo.precisa_senha(origem):
            senha = simpledialog.askstring("Senha", "Senha do backup:", show="•", parent=self)
        if not messagebox.askyesno("Restaurar", "Todos os dados atuais serão substituídos pelos dados desta cópia.\nContinuar?", parent=self):
            return
        try:
            msg = nucleo.restaurar(origem, self.var_banco.get(), senha)
        except Exception as e:
            messagebox.showerror("Restauração", str(e), parent=self)
            return
        messagebox.showinfo("Restauração", msg, parent=self)
        self.ir_inicio()

    # ---------- automático ----------
    def _montar_automatico(self, aba):
        self.var_auto = tk.BooleanVar()
        self.var_cripto = tk.BooleanVar()
        self.var_auto_unico = tk.BooleanVar()
        self.var_hora, self.var_manter, self.var_pasta = tk.StringVar(), tk.StringVar(), tk.StringVar()
        q, c = quadro(aba, "Backup automático")
        q.pack(fill="x")
        linha = ttk.Frame(c, style="Plano.TFrame")
        linha.pack(fill="x")
        ttk.Checkbutton(linha, text="Fazer uma vez por dia, às", variable=self.var_auto).pack(side="left")
        ttk.Entry(linha, textvariable=self.var_hora, width=6).pack(side="left", padx=6)
        ttk.Label(linha, text="(HH:MM)    guardar as últimas", style="CardSuave.TLabel").pack(side="left")
        ttk.Spinbox(linha, from_=1, to=365, textvariable=self.var_manter, width=5).pack(side="left", padx=6)
        ttk.Label(linha, text="cópias", style="CardSuave.TLabel").pack(side="left")
        self._campo(c, "Pasta — caminho completo", self.var_pasta, self._achar_pasta)
        linha2 = ttk.Frame(c, style="Plano.TFrame")
        linha2.pack(fill="x", pady=(8, 0))
        ttk.Checkbutton(linha2, text="Proteger com senha (criptografia)", variable=self.var_cripto).pack(side="left")
        ttk.Button(linha2, text="Definir senha…", command=self.definir_senha).pack(side="left", padx=8)
        ttk.Checkbutton(c, text="Um arquivo só, que também restaura no Tecnobyte", variable=self.var_auto_unico).pack(anchor="w", pady=(8, 0))
        self._linha_modelo(c, "Plano.", "CardSuave.TLabel").pack(fill="x", pady=(2, 0))
        self.rotulo_auto = ttk.Label(c, text="", style="CardSuave.TLabel")
        self.rotulo_auto.pack(anchor="w", pady=(8, 0))
        ttk.Button(aba, text="Salvar", style="Primario.TButton", command=self.salvar_auto).pack(anchor="w", pady=8)
        self.var_banco.trace_add("write", lambda *_: self.carregar_auto())
        self.carregar_auto()

    def carregar_auto(self):
        if not self.rotulo_auto.winfo_exists():
            return  # o banco foi trocado em outro passo: esta tela já fechou
        try:
            v = nucleo.ler_automatico(self.var_banco.get())
        except Exception:  # banco ainda não escolhido ou não abre: deixa os campos como estão
            self.rotulo_auto.config(text="Banco do OpenSAC não achado: clique em Início, “Fazer uma cópia de segurança”, e informe o endereço dele.")
            return
        self.var_auto.set(v["backup_automatico"] == "1")
        self.var_cripto.set(v["backup_criptografado"] == "1")
        self.var_auto_unico.set(v["backup_tecnobyte"] == "1")
        self.var_hora.set(v["backup_hora"])
        self.var_manter.set(v["backup_manter"])
        self.var_pasta.set(v["pasta_completa"])
        ultimo = v["ultimo"].replace("T", " às ") if v["ultimo"] else "nenhum ainda"
        self.rotulo_auto.config(text=f"Último backup do servidor: {ultimo}. " + ("Senha definida." if v["tem_senha"] else "Sem senha."))

    def salvar_auto(self):
        try:
            nucleo.salvar_automatico(self.var_banco.get(), {
                "backup_automatico": self.var_auto.get(), "backup_criptografado": self.var_cripto.get(),
                "backup_tecnobyte": self.var_auto_unico.get(),
                "backup_hora": self.var_hora.get().strip(), "backup_manter": self.var_manter.get().strip(),
                "backup_pasta": self.var_pasta.get().strip()})
        except Exception as e:
            messagebox.showerror("Backup automático", str(e), parent=self)
            return
        self.carregar_auto()
        messagebox.showinfo("Backup automático", "Salvo.", parent=self)

    def definir_senha(self):
        senha = simpledialog.askstring("Senha do backup", "Nova senha (mínimo 10 caracteres):", show="•", parent=self)
        if not senha or senha != simpledialog.askstring("Senha do backup", "Repita a senha:", show="•", parent=self):
            return
        try:
            nucleo.definir_senha(self.var_banco.get(), senha)
        except Exception as e:
            messagebox.showerror("Senha do backup", str(e), parent=self)
            return
        self.carregar_auto()

    def _achar_pasta(self):
        r = filedialog.askdirectory(parent=self, title="Pasta do backup", mustexist=False)
        if r:
            self.var_pasta.set(r)

    def _campo(self, mestre, rotulo, var, procurar):
        ttk.Label(mestre, text=rotulo, style="CardSuave.TLabel").pack(anchor="w")
        linha = ttk.Frame(mestre, style="Plano.TFrame")
        linha.pack(fill="x")
        linha.columnconfigure(0, weight=1)
        ttk.Entry(linha, textvariable=var).grid(row=0, column=0, sticky="ew")
        if procurar:
            ttk.Button(linha, text="Procurar…", command=procurar).grid(row=0, column=1, padx=(6, 0))

    def _achar_banco(self):
        r = filedialog.askopenfilename(parent=self, title="Banco de dados")
        if r:
            self.var_banco.set(r)

    def _achar_origem(self):
        r = filedialog.askopenfilename(parent=self, title="Cópia de segurança")
        if r:
            self.var_origem.set(r)

def main(argv=None):
    import argparse
    p = argparse.ArgumentParser(description="Backup do OpenSAC")
    p.add_argument("--banco", help="caminho do banco; vazio = o último usado")
    p.add_argument("--sem-admin", action="store_true", help="não pedir permissão de administrador (Windows)")
    args = p.parse_args(argv)
    try:
        ultimo = json.loads(ARQ_PREFS.read_text(encoding="utf-8")).get("banco", "opensac.db")
    except (OSError, ValueError):
        ultimo = "opensac.db"
    p_admin = args.sem_admin
    if not p_admin:
        from opensac_backup.elevar import pedir_administrador
        if pedir_administrador(argv if argv is not None else sys.argv[1:]):
            return  # o Windows abriu uma nova janela já com a permissão de administrador
    janela = JanelaBackup(args.banco or ultimo)

    def fechar():
        janela.gravar_preferencias()
        janela.destroy()
    janela.protocol("WM_DELETE_WINDOW", fechar)
    janela.mainloop()
