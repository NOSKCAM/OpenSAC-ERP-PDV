"""Ferramentas > OpenSAC Portátil (vendedor externo): gerar o arquivo de cada vendedor e importar os pedidos que ele mandar de volta."""
import tkinter as tk
from datetime import date, timedelta
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from opensac_terminal.cliente import ErroApi
from opensac_terminal.telas.base import Janela, abrir_arquivo, brl, montar_grade, quadro

# as opções da janela de exportação do original, com os mesmos nomes
MARCAS = [("cadastrar_clientes", "Cadastrar clientes"), ("preco_menor", "Alterar o preço para menor"),
          ("alterar_data", "Alterar a data do pedido"), ("preco_maior", "Alterar o preço para maior"),
          ("ver_custo", "Ver o preço de custo"), ("todas_tabelas", "Todas tabelas de preços")]
LISTAS = [("clientes", "Exportar clientes", (("todos", "Todos"), ("vinculados", "Clientes vinculados ao vendedor"),
                                             ("sem_outros", "Todos exceto de outros vendedores"))),
          ("produtos", "Exportar produtos", (("todos", "Todos"), ("vinculados", "Produtos vinculados ao vendedor"),
                                             ("sem_outros", "Todos exceto de outros vendedores"))),
          ("estoque", "Estoque de produtos", (("todos", "Todos"), ("positivo", "Produtos com estoque positivo"),
                                              ("disponivel", "Produtos com estoque disponível positivo")))]


def pasta_padrao() -> Path:
    """Área de trabalho > Arquivos do OpenSAC (como o original), ou a pasta do usuário se não houver área de trabalho."""
    casa = Path.home()
    mesa = next((casa / n for n in ("Desktop", "Área de Trabalho", "Área de trabalho") if (casa / n).is_dir()), casa)
    return mesa / "Arquivos do OpenSAC"


class JanelaVendedorExterno(Janela):
    AJUDA = "vendedor_externo"
    ATALHOS_TELA = [("Esc", "Fechar")]

    def __init__(self, app):
        super().__init__(app, "OpenSAC Portátil: exportar e importar", "1000x660")
        try:
            self.vendedores = [v for v in app.api.vendedores() if v.get("ativo", 1)]
        except ErroApi as e:
            messagebox.showerror("OpenSAC Portátil", str(e))
            self.after(0, self.destroy)
            return
        q, c = quadro(self, "Exportar para o vendedor")
        q.pack(fill="x", padx=12, pady=(22, 6))

        def rotulo(texto, linha, coluna):
            ttk.Label(c, text=texto, style="CardSuave.TLabel").grid(row=linha, column=coluna, sticky="w", padx=(0 if coluna == 0 else 16, 6), pady=3)
        rotulo("Vendedor", 0, 0)
        self.cb = ttk.Combobox(c, state="readonly", width=34, values=[f"{v['id']} · {v['nome']}" for v in self.vendedores])
        self.cb.grid(row=0, column=1, sticky="w")
        self.cb.bind("<<ComboboxSelected>>", lambda _e: self.carregar_regras())
        self.listas = {}
        for n, (k, texto, opcoes) in enumerate(LISTAS, start=1):
            rotulo(texto, n, 0)
            self.listas[k] = ttk.Combobox(c, state="readonly", width=34, values=[t for _v, t in opcoes])
            self.listas[k].current(0)
            self.listas[k].grid(row=n, column=1, sticky="w")
        rotulo("Desconto máximo (%)", 1, 2)
        self.var_desc = tk.StringVar(value="0")
        ttk.Entry(c, textvariable=self.var_desc, width=7).grid(row=1, column=3, sticky="w")
        rotulo("Validade dos dados (dias)", 2, 2)
        self.var_validade = tk.StringVar(value="30")
        linha = ttk.Frame(c, style="Plano.TFrame")
        linha.grid(row=2, column=3, sticky="w")
        ttk.Entry(linha, textvariable=self.var_validade, width=7).pack(side="left")
        self.rotulo_validade = ttk.Label(linha, text="", style="CardSuave.TLabel")
        self.rotulo_validade.pack(side="left", padx=6)
        self.var_validade.trace_add("write", lambda *_a: self._mostrar_validade())
        rotulo("Senha do vendedor (opcional)", 3, 2)
        self.var_senha = tk.StringVar()
        ttk.Entry(c, textvariable=self.var_senha, show="•", width=20).grid(row=3, column=3, sticky="w")
        rotulo("Permitir ao vendedor", 4, 0)
        self.marcas = {k: tk.BooleanVar(value=k == "cadastrar_clientes") for k, _t in MARCAS}
        permitir = ttk.Frame(c, style="Plano.TFrame")
        permitir.grid(row=4, column=1, columnspan=3, rowspan=2, sticky="w", pady=4)
        for n, (k, texto) in enumerate(MARCAS):
            ttk.Checkbutton(permitir, text=texto, variable=self.marcas[k]).grid(row=n % 2, column=n // 2, sticky="w", padx=(0, 18))
        rotulo("Pasta destino", 6, 0)
        self.var_pasta = tk.StringVar(value=str(pasta_padrao()))
        ttk.Entry(c, textvariable=self.var_pasta, width=50).grid(row=6, column=1, columnspan=2, sticky="ew")
        fim = ttk.Frame(c, style="Plano.TFrame")
        fim.grid(row=6, column=3, sticky="w", padx=(6, 0))
        ttk.Button(fim, text="…", width=3, command=self.escolher_pasta).pack(side="left")
        ttk.Button(fim, text="⇪ Exportar", style="Primario.TButton", command=self.exportar).pack(side="left", padx=8)
        self._mostrar_validade()
        q2, c2 = quadro(self, "Importar do vendedor e vendas importadas")
        q2.pack(fill="both", expand=True, padx=12, pady=(6, 12))
        barra = ttk.Frame(c2, style="Plano.TFrame")
        barra.pack(fill="x")
        ttk.Button(barra, text="⇩ Importar arquivo de pedidos…", command=self.importar).pack(side="left")
        ttk.Button(barra, text="⟳ Atualizar", command=self.carregar).pack(side="left", padx=6)
        self.aviso = ttk.Label(c2, text="", style="CardSuave.TLabel", wraplength=880)
        self.aviso.pack(anchor="w", pady=(4, 0))
        self.grade = montar_grade(c2, [("id", "Venda", 70, "e", False), ("pedido", "Pedido", 70, "e", False), ("data", "Data", 100, "center", False),
                                       ("vendedor", "Vendedor", 160, "w", False), ("cliente", "Cliente", 220, "w", True),
                                       ("total", "Total", 110, "e", False), ("situacao", "Situação", 130, "w", False)])
        self.grade.pack(fill="both", expand=True, pady=(6, 0))
        self.bind("<Escape>", lambda _e: self.destroy())
        self.carregar()

    def _vendedor_id(self) -> int | None:
        i = self.cb.current()
        return self.vendedores[i]["id"] if i >= 0 else None

    def _mostrar_validade(self):
        try:
            dias = int(self.var_validade.get().strip() or 0)
            texto = f"até {(date.today() + timedelta(days=dias)).strftime('%d/%m/%Y')}" if dias > 0 else "não vence"
        except (ValueError, OverflowError):
            texto = ""
        self.rotulo_validade.config(text=texto)

    def carregar_regras(self):
        """Ao escolher o vendedor, as regras do último arquivo dele voltam para a tela."""
        try:
            r = self.app.api.vendedor_externo(self._vendedor_id())
        except ErroApi:
            return
        self.var_desc.set(f"{r['desconto_max']:g}".replace(".", ","))
        self.var_validade.set(str(r.get("validade_dias", 30)))
        for k, var in self.marcas.items():
            var.set(bool(r.get(k)))
        for k, _t, opcoes in LISTAS:
            self.listas[k].current([v for v, _r in opcoes].index(r.get(k, "todos")))

    def escolher_pasta(self):
        pasta = filedialog.askdirectory(parent=self, title="Pasta destino", initialdir=self.var_pasta.get())
        if pasta:
            self.var_pasta.set(pasta)

    def exportar(self, abrir=True) -> Path | None:
        vid = self._vendedor_id()
        if vid is None:
            messagebox.showinfo("OpenSAC Portátil", "Escolha o vendedor.", parent=self)
            return None
        opcoes = {k: v.get() for k, v in self.marcas.items()} | {
            "desconto_max": self.var_desc.get().strip() or "0", "validade_dias": self.var_validade.get().strip() or "0",
            **{k: opcoes[self.listas[k].current()][0] for k, _t, opcoes in LISTAS}}
        try:
            r = self.app.api.exportar_vendedor(vid, opcoes, self.var_senha.get())
            pasta = Path(self.var_pasta.get()).expanduser()
            pasta.mkdir(parents=True, exist_ok=True)
            arq = pasta / r["nome"]
            arq.write_text(r["conteudo"], encoding="utf-8")
        except (ErroApi, OSError) as e:
            messagebox.showerror("OpenSAC Portátil", str(e), parent=self)
            return None
        self.aviso.config(text=f"Gerado: {arq.name}. Mande para o vendedor (e-mail, pen-drive, rede).")
        if abrir:
            abrir_arquivo(str(pasta))
        return arq

    def importar(self, caminho: str | None = None) -> dict | None:
        caminho = caminho or filedialog.askopenfilename(parent=self, title="Arquivo de pedidos do vendedor",
                                                       filetypes=[("Pedidos do vendedor", "*.osp"), ("Todos", "*.*")])
        if not caminho:
            return None
        try:
            r = self.app.api.importar_vendedor(Path(caminho).read_text(encoding="utf-8"))
        except (ErroApi, OSError, UnicodeDecodeError) as e:
            messagebox.showerror("Importar", str(e), parent=self)
            return None
        texto = (f"{r['pedidos']} pedido(s) importado(s) como vendas não concluídas e {r['clientes_novos']} cliente(s) novo(s)."
                 + (f"\n{r['repetidos']} pedido(s) já tinham sido importados antes e ficaram de fora." if r["repetidos"] else "")
                 + (f"\n\nIMPORTADO PARCIALMENTE: {len(r['falhas'])} pedido(s) não entraram:\n"
                    + "\n".join(f"• Pedido {f['pedido']}: {f['erro']}" for f in r["falhas"][:10])
                    + "\nResolva e importe o mesmo arquivo de novo: só entra o que faltou." if r.get("falhas") else "")
                 + "\n\nPara concluir: Vendas > Consultas > Vendas importadas.")
        (messagebox.showwarning if r.get("falhas") else messagebox.showinfo)("Importar", texto, parent=self)
        self.carregar()
        return r

    def carregar(self):
        try:
            vendas = self.app.api.vendas_importadas()
        except ErroApi as e:
            self.aviso.config(text=str(e))
            return
        self.grade.delete(*self.grade.get_children())
        for v in vendas:
            situacao = ("estornada" if v["estornada"] else "concluída" if v["convertido_em"] or not v["orcamento"]
                        else "não concluída")
            self.grade.insert("", "end", values=(v["id"], v["pedido"], "/".join(reversed(v["data"].split("-"))), v["vendedor"],
                                                 v["cliente"] or "consumidor", brl(v["total"]), situacao))
