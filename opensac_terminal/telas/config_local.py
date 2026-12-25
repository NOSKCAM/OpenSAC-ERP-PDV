"""Configurações locais: valem só para ESTE computador (como no original). Qualquer usuário pode abrir.

Árvore de páginas à esquerda (com pesquisa), página escolhida à direita, OK e Cancelar embaixo.
Tudo fica no arquivo de preferências do computador (ler_config/salvar_config); nada vai para o servidor.
"""
import subprocess
import tkinter as tk
import urllib.request
from tkinter import colorchooser, filedialog, messagebox, ttk

from opensac_terminal import bobina, email_envio
from opensac_terminal.opcoes_locais import (
    BLOCOS_APARENCIA,
    NOVIDADES,
    PADROES,
    opcao,
    opcoes_bobina,
    url_proxy,
)
from opensac_terminal.opcoes_locais import PAGINAS as PAGINAS_OPCOES
from opensac_terminal.telas.base import (
    ARQ_FUNDO_MENU,
    COR,
    FUNDOS,
    TEMAS,
    Janela,
    Rolavel,
    botoes_ok_cancelar,
    ler_config,
    quadro,
    salvar_config,
)
from opensac_terminal.telas.lembretes import OPCOES as OPCOES_LEMBRETES

# (página, página-mãe ou None); a ordem é a da árvore. Páginas com blocos são desenhadas a partir dos dados.
PAGINAS = [(nome, mae) for nome, mae, _b in PAGINAS_OPCOES]
BLOCOS = {nome: blocos for nome, _m, blocos in PAGINAS_OPCOES if blocos}


class JanelaConfigLocal(Janela):
    ABRE_SEM_SERVIDOR = True
    AJUDA = "config_local"

    def __init__(self, app, pagina: str = "Geral"):
        super().__init__(app, "Configurações locais", "840x600")
        cfg = ler_config()
        self.vars = {k: (tk.BooleanVar if isinstance(v, bool) else tk.StringVar)(value=opcao(k, cfg)) for k, v in PADROES.items()}
        self.var_servidor = tk.StringVar(value=cfg.get("servidor", ""))
        self.var_tema = tk.StringVar(value=TEMAS.get(cfg.get("tema", "logo"), TEMAS["logo"])[0])
        self.var_fundo = tk.StringVar(value=FUNDOS.get(cfg.get("fundo", "verde"), FUNDOS["verde"])[0])
        self.var_fundo_ativo = tk.BooleanVar(value=bool(cfg.get("fundo_menu_ativo", False)))
        self.cores = dict(cfg.get("cores") or {"principal": "#16a34a", "cabecalho": "#0e151d"})
        self.var_lembretes = {k: tk.BooleanVar(value=bool(cfg.get(k, True))) for k in OPCOES_LEMBRETES}
        self.var_senha_smtp = tk.StringVar()  # vazio = mantém a senha já guardada
        self.senha_smtp_guardada = str(cfg.get("smtp_senha") or "")
        self.senhas = {"smtp_senha": self.var_senha_smtp, "proxy_senha": tk.StringVar()}  # campos de senha protegida
        self.senhas_guardadas = {k: str(cfg.get(k) or "") for k in self.senhas}

        rodape = ttk.Frame(self)
        rodape.pack(side="bottom", fill="x", padx=12, pady=(6, 12))
        botoes_ok_cancelar(rodape, self.ok, self.destroy)

        divisor = ttk.PanedWindow(self, orient="horizontal")
        divisor.pack(fill="both", expand=True, padx=12, pady=(18, 0))
        esq = ttk.Frame(divisor, style="Card.TFrame", padding=6)
        dir_ = ttk.Frame(divisor, style="Card.TFrame", padding=6)
        divisor.add(esq, weight=0)
        divisor.add(dir_, weight=1)
        self.var_busca = tk.StringVar()
        busca = ttk.Entry(esq, textvariable=self.var_busca, width=24)
        busca.pack(fill="x")
        busca.bind("<KeyRelease>", lambda _e: self._montar_arvore())
        dica = tk.Label(busca, text="(pesquisar configuração)", foreground=COR["suave"], background=COR["card"], cursor="xterm")
        dica.place(x=8, rely=0.5, anchor="w")
        dica.bind("<Button-1>", lambda _e: busca.focus_set())
        self.var_busca.trace_add("write", lambda *_a: dica.place_forget() if self.var_busca.get() else dica.place(x=8, rely=0.5, anchor="w"))
        busca.bind("<FocusIn>", lambda _e: dica.place_forget())
        busca.bind("<FocusOut>", lambda _e: None if self.var_busca.get() else dica.place(x=8, rely=0.5, anchor="w"))
        self.arvore = ttk.Treeview(esq, show="tree", selectmode="browse", height=14)
        self.arvore.column("#0", width=190)
        self.arvore.pack(fill="both", expand=True, pady=(6, 0))
        self.arvore.bind("<<TreeviewSelect>>", lambda _e: self._trocar())

        self.titulo = tk.Label(dir_, text="", background=COR["verde_logo"], foreground="white",
                               font=(app.familia, 11, "bold"), pady=6)
        self.titulo.pack(fill="x")
        self.rolagem = Rolavel(dir_)  # páginas longas (Bobina) rolam em vez de esconder as últimas opções
        self.rolagem.pack(fill="both", expand=True)
        self.rolagem.tela.configure(background=COR["card"])
        self.rolagem.corpo.configure(style="Plano.TFrame")
        self.area = ttk.Frame(self.rolagem.corpo, style="Plano.TFrame", padding=(10, 10))
        self.area.pack(fill="both", expand=True)
        self.paginas = {nome: (lambda a, n=nome: self._desenhar(a, BLOCOS[n])) if nome in BLOCOS else
                        getattr(self, "_pg_" + nome.lower().replace(" ", "_").replace("ê", "e").replace("ã", "a"))
                        for nome, _mae in PAGINAS}
        self._montar_arvore()
        self.ir(pagina)
        self.bind("<Escape>", lambda _e: self.destroy())

    # ---------- árvore ----------
    def _montar_arvore(self):
        termo = self.var_busca.get().strip().lower()
        self.arvore.delete(*self.arvore.get_children())
        for nome, mae in PAGINAS:
            if termo and termo not in nome.lower() and not (mae and termo in mae.lower()):
                continue
            pai = mae if mae and self.arvore.exists(mae) else ""
            self.arvore.insert(pai, "end", iid=nome, text=nome, open=True)

    def ir(self, pagina: str) -> None:
        if not self.arvore.exists(pagina):
            self.var_busca.set("")
            self._montar_arvore()
        self.arvore.selection_set(pagina)
        self.arvore.see(pagina)
        self._trocar()

    def _trocar(self):
        sel = self.arvore.selection()
        if not sel:
            return
        for filho in self.area.winfo_children():
            filho.destroy()
        self.pagina = sel[0]
        self.titulo.config(text=self.pagina)
        self.paginas[self.pagina](self.area)
        self.rolagem.tela.yview_moveto(0)

    # ---------- páginas ----------
    def _desenhar(self, a, blocos: list) -> None:
        """Desenha os blocos de uma página (marcar, escolher um, texto, nota) ligados às variáveis da janela."""
        for bloco in blocos:
            tipo = bloco[0]
            if tipo == "nota":
                ttk.Label(a, text=bloco[1], style="CardSuave.TLabel", wraplength=440, justify="left").pack(anchor="w", pady=(8, 0))
                continue
            if tipo == "botoes":
                linha = ttk.Frame(a, style="Plano.TFrame")
                linha.pack(anchor="w", pady=(4, 0))
                for rotulo, metodo in bloco[1]:
                    ttk.Button(linha, text=rotulo, command=getattr(self, metodo)).pack(side="left", padx=(0, 8))
                continue
            if tipo == "senha":
                rotulo = bloco[1] + ("  (guardada: deixe vazio para manter)" if self.senhas_guardadas[bloco[2]] else "")
                ttk.Label(a, text=rotulo, style="CardSuave.TLabel").pack(anchor="w", pady=(6, 0))
                ttk.Entry(a, textvariable=self.senhas[bloco[2]], width=bloco[3], show="•").pack(anchor="w")
                continue
            if tipo == "texto":
                ttk.Label(a, text=bloco[1], style="CardSuave.TLabel").pack(anchor="w", pady=(6, 0))
                ttk.Entry(a, textvariable=self.vars[bloco[2]], width=bloco[4]).pack(anchor="w")
                continue
            titulo = bloco[1]
            if titulo:
                q, c = quadro(a, titulo)
                q.pack(fill="x", pady=(0, 8))
            else:
                c = ttk.Frame(a, style="Plano.TFrame")
                c.pack(fill="x", pady=(0, 8))
            if tipo == "checks":
                colunas = bloco[2]
                for n, (chave, rotulo, _p) in enumerate(bloco[3]):
                    ttk.Checkbutton(c, text=rotulo, variable=self.vars[chave]).grid(
                        row=n // colunas, column=n % colunas, sticky="w", padx=(0, 18), pady=1)
            elif tipo == "radio":
                em_pe = sum(len(r) for _v, r in bloco[3]) > 60  # opções compridas: uma embaixo da outra (nada cortado)
                for n, (valor, rotulo) in enumerate(bloco[3]):
                    ttk.Radiobutton(c, text=rotulo, value=valor, variable=self.vars[bloco[2]]).grid(
                        row=n if em_pe else 0, column=0 if em_pe else n, sticky="w", padx=(0, 24))

    def tudo_original(self) -> None:
        """Desliga tudo o que o OpenSAC trouxe de novo (programa igual ao original). Vale ao clicar em OK."""
        for chave, _r, _p in NOVIDADES:
            self.vars[chave].set(False)

    def tudo_opensac(self) -> None:
        for chave, _r, _p in NOVIDADES:
            self.vars[chave].set(True)

    def _email_agora(self) -> dict:
        """Configuração do e-mail como está na tela (mesmo antes de clicar OK)."""
        cfg = {k: v.get() for k, v in self.vars.items() if k.startswith("smtp_")}
        digitada = self.var_senha_smtp.get()
        cfg["smtp_senha"] = email_envio.proteger_senha(digitada) if digitada else self.senha_smtp_guardada
        return cfg

    def testar_email(self, para: str | None = None) -> str | None:
        self.config(cursor="watch"); self.update_idletasks()
        try:
            msg = email_envio.testar(self._email_agora(), para)
        except email_envio.ErroEmail as e:
            messagebox.showerror("E-mail", str(e), parent=self)
            return None
        finally:
            self.config(cursor="")
        messagebox.showinfo("E-mail", msg, parent=self)
        return msg

    def enviar_teste_email(self) -> str | None:
        from tkinter import simpledialog
        cfg = self._email_agora()
        para = simpledialog.askstring("E-mail de teste", "Mandar o teste para qual e-mail?", parent=self,
                                      initialvalue=cfg.get("smtp_remetente") or cfg.get("smtp_usuario") or "")
        return self.testar_email(para.strip()) if para and para.strip() else None

    def _bobina_agora(self) -> dict:
        """Configuração da bobina como está na tela (mesmo antes de clicar OK)."""
        return opcoes_bobina({k: v.get() for k, v in self.vars.items()})

    def testar_bobina(self) -> bytes | None:
        cfg = self._bobina_agora()
        try:
            dados = bobina.montar(bobina.teste(cfg["colunas"]), acentos=cfg["acentos"], avanco=cfg["avanco"],
                                  cortar=cfg["cortar"], gaveta=cfg["gaveta"], inicio=cfg["inicio"], fim=cfg["fim"])
        except ValueError as e:
            messagebox.showwarning("Bobina", str(e), parent=self)
            return None
        return self._mandar_bobina(dados, cfg, "Teste enviado. Confira se a régua coube numa linha só.")

    def abrir_gaveta(self) -> bytes | None:
        cfg = self._bobina_agora()
        return self._mandar_bobina(bobina.so_gaveta(), cfg, "Comando de abrir a gaveta enviado.")

    def _mandar_bobina(self, dados: bytes, cfg: dict, ok: str) -> bytes | None:
        try:
            bobina.enviar(dados, cfg["porta"], cfg["velocidade"])
        except (OSError, subprocess.SubprocessError) as e:
            messagebox.showerror("Bobina", f"Não consegui imprimir: {e}", parent=self)
            return None
        messagebox.showinfo("Bobina", ok, parent=self)
        return dados

    def _pg_aparencia(self, a):
        ttk.Label(a, text="Tema", style="CardSuave.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Label(a, text="Fundo das janelas", style="CardSuave.TLabel").grid(row=0, column=1, sticky="w", padx=12)
        ttk.Combobox(a, textvariable=self.var_tema, state="readonly", width=26,
                     values=[t[0] for t in TEMAS.values()]).grid(row=1, column=0, sticky="w")
        ttk.Combobox(a, textvariable=self.var_fundo, state="readonly", width=14,
                     values=[f[0] for f in FUNDOS.values()]).grid(row=1, column=1, sticky="w", padx=12)
        cores = ttk.Frame(a, style="Plano.TFrame")
        cores.grid(row=2, column=0, columnspan=2, sticky="w", pady=(12, 0))
        self.amostras = {}
        for chave, rotulo in (("principal", "Cor principal…"), ("cabecalho", "Cor do cabeçalho…")):
            self.amostras[chave] = tk.Label(cores, width=3, background=self.cores[chave], relief="solid", borderwidth=1)
            self.amostras[chave].pack(side="left")
            ttk.Button(cores, text=rotulo, command=lambda k=chave: self.escolher_cor(k)).pack(side="left", padx=(4, 14))
        ttk.Label(a, text="Escolher uma cor muda o tema para “Personalizado”.", style="CardSuave.TLabel",
                  wraplength=420).grid(row=3, column=0, columnspan=2, sticky="w", pady=(4, 0))
        q, c = quadro(a, "Imagem de fundo do menu inicial")
        q.grid(row=4, column=0, columnspan=2, sticky="ew", pady=(14, 0))
        linha = ttk.Frame(c, style="Plano.TFrame")
        linha.pack(fill="x")
        ttk.Button(linha, text="Escolher…", command=self.escolher_fundo).pack(side="left")
        ttk.Button(linha, text="Remover", command=self.remover_fundo).pack(side="left", padx=6)
        self.rotulo_fundo = ttk.Label(c, text="Definida." if ARQ_FUNDO_MENU.exists() else "Sem imagem de fundo.",
                                      style="CardSuave.TLabel", wraplength=420)
        self.rotulo_fundo.pack(anchor="w", pady=(4, 0))
        ttk.Checkbutton(c, text="Usar a imagem no menu inicial (em teste)", variable=self.var_fundo_ativo).pack(anchor="w", pady=(4, 0))
        botoes = ttk.Frame(a, style="Plano.TFrame")
        botoes.grid(row=5, column=0, columnspan=2, sticky="ew", pady=(14, 0))
        self._desenhar(botoes, BLOCOS_APARENCIA)
        ttk.Label(a, text="Tema, fundo, cores e tamanho dos botões valem ao abrir o OpenSAC de novo.", style="CardSuave.TLabel",
                  wraplength=420, justify="left").grid(
            row=6, column=0, columnspan=2, sticky="w", pady=(10, 0))

    def _pg_conexao(self, a):
        ttk.Label(a, text="Endereço do servidor do OpenSAC", style="CardSuave.TLabel").pack(anchor="w")
        ttk.Entry(a, textvariable=self.var_servidor, width=40).pack(anchor="w", fill="x")
        ttk.Label(a, text="Ex.: http://192.168.0.10:8080. Também dá para trocar na tela de entrada.",
                  style="CardSuave.TLabel", wraplength=420).pack(anchor="w", pady=(4, 0))

    def _pg_teste_de_conexao(self, a):
        ttk.Label(a, text="Confere se este computador alcança o servidor do OpenSAC e a internet.",
                  style="CardSuave.TLabel", wraplength=420).pack(anchor="w")
        ttk.Button(a, text="Testar agora", command=self.testar).pack(anchor="w", pady=(8, 0))
        self.rotulo_teste = ttk.Label(a, text="", style="CardSuave.TLabel", wraplength=420, justify="left")
        self.rotulo_teste.pack(anchor="w", pady=(8, 0))

    def _pg_lembretes(self, a):
        for chave, rotulo in OPCOES_LEMBRETES.items():
            ttk.Checkbutton(a, text=rotulo, variable=self.var_lembretes[chave]).pack(anchor="w", pady=(0, 4))
        ttk.Label(a, text="A janela Lembretes abre ao entrar no sistema quando há contas vencidas, vencendo hoje "
                  "ou aniversariantes. Também fica no menu Ferramentas.", style="CardSuave.TLabel",
                  wraplength=420).pack(anchor="w", pady=(6, 0))

    # ---------- ações ----------
    def escolher_cor(self, chave: str, cor: str | None = None) -> None:
        cor = cor or colorchooser.askcolor(color=self.cores[chave], parent=self, title="Escolha a cor")[1]
        if cor:
            self.cores[chave] = cor
            if chave in getattr(self, "amostras", {}) and self.amostras[chave].winfo_exists():
                self.amostras[chave].config(background=cor)
            self.var_tema.set(TEMAS["personalizado"][0])

    def escolher_fundo(self):
        from opensac_terminal import imagens
        arq = filedialog.askopenfilename(parent=self, title="Imagem de fundo do menu inicial",
                                         filetypes=[("Imagens", "*.png *.jpg *.jpeg *.gif *.bmp *.webp"), ("Todos", "*.*")])
        if not arq:
            return
        try:
            imagens.salvar_fundo(arq, ARQ_FUNDO_MENU)
        except (imagens.ErroImagem, OSError) as e:
            messagebox.showerror("Fundo", str(e), parent=self)
            return
        self.rotulo_fundo.config(text="Definida. Aparece na próxima vez que entrar.")

    def remover_fundo(self):
        ARQ_FUNDO_MENU.unlink(missing_ok=True)
        self.rotulo_fundo.config(text="Sem imagem de fundo.")

    def _abridor(self, internet: bool):
        """Para a internet usa o proxy escrito na página Internet (mesmo antes do OK); o servidor da loja vai direto."""
        host = self.vars["proxy_servidor"].get().strip()
        if not internet:
            return urllib.request.build_opener(urllib.request.ProxyHandler({}))
        if not (self.vars["proxy_usar"].get() and host):
            return urllib.request.build_opener()  # proxy do sistema, se houver
        senha = self.senhas["proxy_senha"].get() or email_envio.ler_senha(self.senhas_guardadas["proxy_senha"])
        url = url_proxy(host, self.vars["proxy_porta"].get(), self.vars["proxy_usuario"].get(), senha)
        return urllib.request.build_opener(urllib.request.ProxyHandler({"http": url, "https": url}))

    def testar(self) -> dict:
        """Servidor: pede /api/publico (sem senha). Internet: abre um site público conhecido. Não envia nada do usuário."""
        resultado = {}
        endereco = self.var_servidor.get().strip().rstrip("/")
        for nome, url in (("Servidor do OpenSAC", endereco + "/api/publico" if endereco else ""),
                          ("Internet", "https://pypi.org/")):
            if not url:
                resultado[nome] = "endereço não informado"
                continue
            try:
                with self._abridor(nome == "Internet").open(url, timeout=4):  # noqa: S310 (endereço digitado pelo próprio usuário)
                    resultado[nome] = "ok"
            except Exception as e:  # noqa: BLE001 (qualquer falha vira texto para o usuário)
                resultado[nome] = f"falhou ({getattr(e, 'reason', e)})"
        if getattr(self, "rotulo_teste", None) is not None and self.rotulo_teste.winfo_exists():
            self.rotulo_teste.config(text="\n".join(f"{'✔' if v == 'ok' else '✖'} {k}: {v}" for k, v in resultado.items()))
        return resultado

    def ok(self) -> bool:
        tema = next((k for k, t in TEMAS.items() if t[0] == self.var_tema.get()), "logo")
        fundo = next((k for k, f in FUNDOS.items() if f[0] == self.var_fundo.get()), "verde")
        extra = {"servidor": self.var_servidor.get().strip()} if self.var_servidor.get().strip() else {}
        salvar_config(**extra, **{k: v.get() for k, v in self.vars.items()}, tema=tema, fundo=fundo, cores=self.cores,
                      fundo_menu_ativo=bool(self.var_fundo_ativo.get()), visual_escolhido=True,
                      **{k: bool(v.get()) for k, v in self.var_lembretes.items()},
                      **{k: email_envio.proteger_senha(v.get()) for k, v in self.senhas.items() if v.get()})
        self.destroy()
        return True
