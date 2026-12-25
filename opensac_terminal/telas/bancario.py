"""Movimento bancário (extrato por conta, entradas, saídas, transferências) e o cadastro das contas (Cadastro > Bancário)."""
import os
import tempfile
import tkinter as tk
from datetime import date
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk

from opensac_terminal.cliente import ErroApi
from opensac_terminal.telas.base import (
    Janela,
    botoes_ok_cancelar,
    brl,
    imprimir_arquivo,
    montar_grade,
    quadro,
)


def _iso(texto: str) -> str:
    """DD/MM/AAAA da tela -> AAAA-MM-DD (aceita também já em ISO)."""
    texto = texto.strip()
    if "/" in texto:
        d, m, a = texto.split("/")
        return f"{int(a):04d}-{int(m):02d}-{int(d):02d}"
    return date.fromisoformat(texto).isoformat()


def _tela(iso: str) -> str:
    return "/".join(reversed(iso.split("-"))) if iso else ""


class _Formulario(tk.Toplevel):
    """Janelinha de campos (rótulo + entrada/combo). `resultado` fica None se cancelar."""

    def __init__(self, pai, titulo: str, campos: list[tuple]):
        super().__init__(pai)
        self.title(titulo)
        self.transient(pai)
        self.resultado = None
        self.vars = {}
        corpo = ttk.Frame(self, padding=14)
        corpo.pack(fill="both", expand=True)
        for n, (chave, rotulo, inicial, opcoes) in enumerate(campos):
            ttk.Label(corpo, text=rotulo, style="Suave.TLabel").grid(row=n, column=0, sticky="w", pady=3, padx=(0, 10))
            self.vars[chave] = tk.StringVar(value=inicial)
            w = (ttk.Combobox(corpo, textvariable=self.vars[chave], state="readonly", values=opcoes, width=30) if opcoes
                 else ttk.Entry(corpo, textvariable=self.vars[chave], width=32))
            w.grid(row=n, column=1, sticky="ew", pady=3)
            if n == 0:
                w.focus_set()
        botoes = ttk.Frame(corpo)
        botoes.grid(row=len(campos), column=0, columnspan=2, sticky="e", pady=(10, 0))
        botoes_ok_cancelar(botoes, self.ok, self.destroy)
        self.bind("<Return>", lambda _e: self.ok())
        self.bind("<Escape>", lambda _e: self.destroy())

    def ok(self):
        self.resultado = {k: v.get().strip() for k, v in self.vars.items()}
        self.destroy()


class JanelaMovimentoBancario(Janela):
    AJUDA = "bancario"
    ATALHOS_TELA = [("F2", "Compensar"), ("Shift + F2", "Estornar a compensação"), ("F5", "Atualizar o extrato"), ("Ctrl + Insert", "Nova entrada"),
                    ("Ctrl + Enter ou duplo clique", "Alterar o lançamento"), ("Delete", "Excluir o lançamento")]

    def __init__(self, app):
        super().__init__(app, "Movimento bancário", "1280x640")
        self.contas: list[dict] = []
        self.dados: dict | None = None
        _q, self.botoes = self.barra([
            ("＋ Entrada", lambda: self.lancar("credito"), "credito"), ("－ Saída", lambda: self.lancar("debito"), "debito"),
            ("⇄ Transferência", self.transferir, "transf"), None, ("✓ Compensar", self.compensar, "comp"),
            ("↶ Estornar compensação", self.estornar_compensacao, "estc"), None, ("Excluir", self.excluir, "exc"),
            ("Opções ▾", self.menu_opcoes, "opcoes"), ("🔄 Atualizar (F5)", self.atualizar, "atu"), None, ("Consultas ▾", self.menu_consultas, "consultas"),
            ("Relatórios ▾", self.menu_relatorios, "relatorios"), ("⤓ Importar extrato (OFX)…", self.importar_ofx, "ofx"), None, ("🏦 Contas…", self.abrir_contas, "contas")])
        q, c = quadro(self, None)
        q.pack(fill="x", padx=12, pady=(6, 4))
        hoje = date.today()
        self.var_conta = tk.StringVar()
        self.var_inicio = tk.StringVar(value=_tela(hoje.replace(day=1).isoformat()))
        self.var_fim = tk.StringVar(value=_tela(hoje.isoformat()))
        for n, (rotulo, w) in enumerate((("Conta", ttk.Combobox(c, textvariable=self.var_conta, state="readonly", width=30)),
                                         ("De", ttk.Entry(c, textvariable=self.var_inicio, width=11)),
                                         ("Até", ttk.Entry(c, textvariable=self.var_fim, width=11)))):
            ttk.Label(c, text=rotulo, style="CardSuave.TLabel").grid(row=0, column=n, sticky="w", padx=(0 if n == 0 else 12, 0))
            w.grid(row=1, column=n, sticky="w", padx=(0 if n == 0 else 12, 0))
            if n == 0:
                self.cb_conta = w
            else:
                w.bind("<Return>", lambda _e: self.atualizar())
        self.cb_conta.bind("<<ComboboxSelected>>", lambda _e: self.atualizar())
        ttk.Button(c, text="Mostrar", command=self.atualizar).grid(row=1, column=3, sticky="w", padx=(12, 0))
        ttk.Label(c, text="Saldo atual da conta", style="CardSuave.TLabel").grid(row=0, column=4, sticky="e", padx=(12, 0))
        self.rotulo_saldo_conta = ttk.Label(c, text="", style="Caixa.TLabel", anchor="e")
        self.rotulo_saldo_conta.grid(row=1, column=4, sticky="e", padx=(12, 0))
        c.columnconfigure(4, weight=1)

        q, c = quadro(self, None)
        q.pack(fill="both", expand=True, padx=12, pady=4)
        self.grade = montar_grade(c, [("data", "Emissão", 90, "center", False), ("venc", "Vencimento", 90, "center", False),
                                      ("descricao", "Histórico", 280, "w", True), ("doc", "Documento", 100, "w", False),
                                      ("entrada", "Entrada", 105, "e", False), ("saida", "Saída", 105, "e", False),
                                      ("saldo", "Saldo", 115, "e", False), ("comp", "Compensado em", 110, "center", False)])
        self.grade.tag_configure("pendente", foreground="#b45309")
        self.grade.tag_configure("negativo", foreground="#c62828")
        rolagem = ttk.Scrollbar(c, orient="vertical", command=self.grade.yview)
        self.grade.configure(yscrollcommand=rolagem.set)
        self.grade.pack(side="left", fill="both", expand=True)
        rolagem.pack(side="right", fill="y")

        q, c = quadro(self, None, padding=10)
        q.pack(fill="x", padx=12, pady=(4, 12))
        self.totais = {}
        for n, (chave, rotulo) in enumerate((("anterior", "Saldo anterior"), ("entradas", "Entradas"), ("saidas", "Saídas"),
                                             ("final", "Saldo final"))):
            ttk.Label(c, text=rotulo, style="CardSuave.TLabel").grid(row=0, column=2 * n, sticky="w", padx=(0 if n == 0 else 10, 4))
            self.totais[chave] = ttk.Label(c, text="0,00", style="Caixa.TLabel", anchor="e")
            self.totais[chave].grid(row=0, column=2 * n + 1, sticky="ew")
            c.columnconfigure(2 * n + 1, weight=1, uniform="totais")
        self.bind("<F5>", lambda _e: self.atualizar())
        self.bind("<F2>", lambda _e: self.compensar())
        self.bind("<Shift-F2>", lambda _e: self.estornar_compensacao())
        self.bind("<Control-Insert>", lambda _e: (self.lancar("credito"), "break")[1])
        self.bind("<Control-Return>", lambda _e: (self.alterar(), "break")[1])
        self.grade.bind("<Double-1>", lambda e: self.alterar() if self.grade.identify_row(e.y) else None)
        self.grade.bind("<Delete>", lambda _e: self.excluir())
        self.carregar_contas()

    # ---------- dados ----------
    def carregar_contas(self, escolher: int | None = None) -> None:
        try:
            self.contas = self.app.api.contas_bancarias(ativas=True)
        except ErroApi as e:
            messagebox.showerror("Movimento bancário", str(e), parent=self)
            return
        self.cb_conta["values"] = [c["nome"] for c in self.contas]
        ids = [c["id"] for c in self.contas]
        if escolher in ids:
            self.cb_conta.current(ids.index(escolher))
        elif self.contas and self.cb_conta.current() < 0:
            self.cb_conta.current(0)
        self.atualizar()

    def conta(self) -> dict | None:
        i = self.cb_conta.current()
        return self.contas[i] if 0 <= i < len(self.contas) else None

    def atualizar(self) -> bool:
        self.grade.delete(*self.grade.get_children())
        conta = self.conta()
        if conta is None:
            self.rotulo_saldo_conta.config(text="Cadastre uma conta em 🏦 Contas…")
            return False
        try:
            self.dados = self.app.api.extrato_bancario(conta["id"], _iso(self.var_inicio.get()), _iso(self.var_fim.get()))
        except ErroApi as e:
            messagebox.showinfo("Movimento bancário", str(e), parent=self)
            return False
        except ValueError:
            messagebox.showinfo("Movimento bancário", "Confira as datas (DD/MM/AAAA).", parent=self)
            return False
        for m in self.dados["movimentos"]:
            v = m["valor"]
            tags = (("negativo",) if m["saldo"] < 0 else ()) + (() if m.get("compensacao") else ("pendente",))
            self.grade.insert("", "end", iid=str(m["id"]), tags=tags, values=(
                _tela(m["data"]), _tela(m.get("vencimento") or ""), m["descricao"], m.get("documento") or "",
                brl(v) if v > 0 else "", brl(-v) if v < 0 else "", brl(m["saldo"]), _tela(m.get("compensacao") or "") or "pendente"))
        d = self.dados
        for chave, valor in (("anterior", d["saldo_anterior"]), ("entradas", d["entradas"]), ("saidas", d["saidas"]),
                             ("final", d["saldo_final"])):
            self.totais[chave].config(text=brl(valor))
        saldo_hoje = next((c["saldo"] for c in self.app.api.contas_bancarias(ativas=True) if c["id"] == conta["id"]), 0)
        self.rotulo_saldo_conta.config(text=brl(saldo_hoje)
                                       + ("  (período longo: mostrando os primeiros lançamentos)" if d["cortado"] else ""))
        return True

    # ---------- ações ----------
    def lancar(self, tipo: str, respostas: dict | None = None) -> int | None:
        conta = self.conta()
        if conta is None:
            messagebox.showinfo("Movimento bancário", "Cadastre uma conta primeiro (🏦 Contas…).", parent=self)
            return None
        if respostas is None:
            f = _Formulario(self, "Entrada (crédito)" if tipo == "credito" else "Saída (débito)",
                            [("descricao", "Histórico", "", None), ("valor", "Valor (R$)", "", None),
                             ("data", "Data emissão", _tela(date.today().isoformat()), None),
                             ("vencimento", "Data vencimento (vazio = emissão)", "", None),
                             ("documento", "Número documento (opcional)", "", None),
                             ("compensacao", "Data compensação (vazio = pendente)", "", None)])
            self.wait_window(f)
            respostas = f.resultado
        if not respostas:
            return None
        try:
            venc, comp = respostas.get("vencimento", ""), respostas.get("compensacao", "")
            mid = self.app.api.lancar_bancario(conta["id"], tipo, respostas["valor"], respostas["descricao"],
                                               _iso(respostas["data"]), respostas.get("documento", ""),
                                               _iso(venc) if venc else "", _iso(comp) if comp else "")
        except (ValueError, ErroApi) as e:
            messagebox.showinfo("Movimento bancário", str(e), parent=self)
            return None
        self.atualizar()
        return mid

    def transferir(self, respostas: dict | None = None) -> bool:
        conta = self.conta()
        outras = [c for c in self.contas if conta and c["id"] != conta["id"]]
        if not outras:
            messagebox.showinfo("Transferência", "É preciso ter pelo menos duas contas ativas.", parent=self)
            return False
        if respostas is None:
            f = _Formulario(self, f"Transferir de {conta['nome']}",
                            [("destino", "Para a conta", outras[0]["nome"], [c["nome"] for c in outras]),
                             ("valor", "Valor (R$)", "", None), ("data", "Data", _tela(date.today().isoformat()), None),
                             ("descricao", "Descrição", "Transferência", None)])
            self.wait_window(f)
            respostas = f.resultado
        if not respostas:
            return False
        destino = next((c for c in outras if c["nome"] == respostas["destino"]), None)
        try:
            self.app.api.transferir_bancario(conta["id"], destino["id"], respostas["valor"], _iso(respostas["data"]),
                                             respostas["descricao"])
        except (ValueError, TypeError, ErroApi) as e:
            messagebox.showinfo("Transferência", str(e), parent=self)
            return False
        self.atualizar()
        return True

    def excluir(self, confirmar: bool = True) -> bool:
        sel = self.grade.selection()
        if not sel:
            return False
        m = next(x for x in self.dados["movimentos"] if str(x["id"]) == sel[0])
        aviso = "\nÉ uma transferência: o lançamento da outra conta também sai." if m.get("transferencia") else ""
        if confirmar and not messagebox.askyesno("Excluir", f"Excluir “{m['descricao']}” de {brl(abs(m['valor']))}?{aviso}", parent=self):
            return False
        try:
            self.app.api.excluir_movimento_bancario(m["id"])
        except ErroApi as e:
            messagebox.showinfo("Excluir", str(e), parent=self)
            return False
        self.atualizar()
        return True

    def alterar(self, respostas: dict | None = None) -> bool:
        """Pendente muda tudo; o que veio de venda, conta ou compra não muda valor nem conta; compensado, só o histórico."""
        m = self._selecionado()
        if m is None:
            messagebox.showinfo("Alterar", "Escolha um lançamento na lista.", parent=self)
            return False
        if respostas is None:
            preso = m.get("transferencia") or any(m.get(c) for c in ("venda_id", "titulo_id", "compra_id", "transporte_da"))
            campos = [("descricao", "Histórico", m["descricao"], None)]
            if not m.get("compensacao"):
                campos += [("data", "Data emissão", _tela(m["data"]), None), ("vencimento", "Data vencimento", _tela(m.get("vencimento") or m["data"]), None),
                           ("documento", "Número documento", m.get("documento") or "", None)]
                if not preso:
                    campos += [("valor", "Valor (R$)", f"{abs(m['valor']):.2f}".replace(".", ","), None),
                               ("tipo", "Sentido", "Crédito" if m["valor"] > 0 else "Débito", ["Crédito", "Débito"]),
                               ("conta", "Conta", self.var_conta.get(), [c["nome"] for c in self.contas])]
            f = _Formulario(self, "Alterar o histórico (já compensado)" if m.get("compensacao") else "Alterar o lançamento", campos)
            self.wait_window(f)
            respostas = f.resultado
        if not respostas:
            return False
        dados = {k: v for k, v in respostas.items() if k in ("descricao", "documento", "valor")}
        try:
            dados.update({k: _iso(respostas[k]) for k in ("data", "vencimento") if respostas.get(k)})
            if respostas.get("tipo"):
                dados["tipo"] = "credito" if respostas["tipo"] == "Crédito" else "debito"
            if respostas.get("conta"):
                dados["conta_id"] = next(c["id"] for c in self.contas if c["nome"] == respostas["conta"])
            self.app.api.alterar_bancario(m["id"], **dados)
        except (ValueError, ErroApi) as e:
            messagebox.showinfo("Alterar", str(e), parent=self)
            return False
        self.atualizar()
        return True

    def cancelar_lancamento(self, confirmar: bool = True) -> bool:
        m = self._selecionado()
        if m is None:
            messagebox.showinfo("Cancelar lançamento", "Escolha um lançamento na lista.", parent=self)
            return False
        aviso = "\nÉ uma transferência: o lançamento da outra conta também é cancelado." if m.get("transferencia") else ""
        if confirmar and not messagebox.askyesno("Cancelar lançamento", f"Confirma o cancelamento de “{m['descricao']}”?{aviso}", default="no", parent=self):
            return False
        try:
            self.app.api.cancelar_bancario(m["id"])
        except ErroApi as e:
            messagebox.showinfo("Cancelar lançamento", str(e), parent=self)
            return False
        self.atualizar()
        return True

    def cancelados(self):
        return JanelaConsultaBancaria(self.app, "Lançamentos cancelados", cancelados=self)

    def origem(self):
        m = self._selecionado()
        if m is None:
            messagebox.showinfo("Consultar origem", "Escolha um lançamento na lista.", parent=self)
            return None
        from opensac_terminal.telas.contas import JanelaItensDaConta
        try:
            return JanelaItensDaConta(self.app, 0, self.app.api.origem_bancaria(m["id"]))
        except ErroApi as e:
            messagebox.showinfo("Consultar origem", str(e), parent=self)
            return None

    # ---------- Opções do original: Compensar / Estornar compensação ----------
    def _selecionado(self) -> dict | None:
        sel = self.grade.selection()
        return next((x for x in (self.dados or {}).get("movimentos", []) if str(x["id"]) == sel[0]), None) if sel else None

    def compensar(self, data: str | None = None) -> bool:
        m = self._selecionado()
        if m is None:
            messagebox.showinfo("Compensar", "Escolha um lançamento na lista.", parent=self)
            return False
        if data is None:
            data = simpledialog.askstring("Compensar", "Data da compensação (como no extrato do banco):",
                                          initialvalue=_tela(date.today().isoformat()), parent=self)
            if data is None:
                return False
        try:
            self.app.api.compensar_bancario(m["id"], _iso(data))
        except (ValueError, ErroApi) as e:
            messagebox.showinfo("Compensar", str(e), parent=self)
            return False
        self.atualizar()
        return True

    def estornar_compensacao(self, confirmar: bool = True) -> bool:
        m = self._selecionado()
        if m is None or not m.get("compensacao"):
            messagebox.showinfo("Estornar compensação", "Escolha um lançamento compensado.", parent=self)
            return False
        if confirmar and not messagebox.askyesno("Estornar compensação", f"Desfazer a compensação de “{m['descricao']}”?", parent=self):
            return False
        try:
            self.app.api.compensar_bancario(m["id"], estornar=True)
        except ErroApi as e:
            messagebox.showinfo("Estornar compensação", str(e), parent=self)
            return False
        self.atualizar()
        return True

    # ---------- Consultas e Relatórios do original ----------
    def importar_ofx(self):
        return JanelaImportarOFX(self)

    def _popup(self, nome: str, itens: list):
        menu = tk.Menu(self, tearoff=0)
        for item in itens:
            if item is None:
                menu.add_separator()
            else:
                menu.add_command(label=item[0], command=item[1])
        botao = getattr(self, "botoes", {}).get(nome)
        x, y = (botao.winfo_rootx(), botao.winfo_rooty() + botao.winfo_height()) if botao else self.winfo_pointerxy()
        menu.tk_popup(x, y)
        return menu

    def menu_opcoes(self):
        return self._popup("opcoes", [("Compensar\tF2", self.compensar), ("Estornar compensação\tShift+F2", self.estornar_compensacao), None,
                                      ("Cancelar lançamento", self.cancelar_lancamento), ("Desfazer cancelamento…", self.cancelados), None,
                                      ("Alterar lançamento…\tCtrl+Enter", self.alterar), ("Importar extrato bancário…", self.importar_ofx)])

    def menu_consultas(self):
        return self._popup("consultas", [("Pendências", self.pendencias), ("Pendências até…", self.pendencias_ate),
                                         ("Consulta personalizada…", self.personalizada), ("Consultar origem", self.origem),
                                         None, ("Lançamentos cancelados", self.cancelados)])

    def menu_relatorios(self):
        return self._popup("relatorios", [("Saldos (todas as contas)", self.saldos), ("Extrato desta conta (imprimir)", self.imprimir_extrato)])

    def pendencias(self):
        return JanelaConsultaBancaria(self.app, "Pendências (não compensados)", pendentes=True)

    def pendencias_ate(self, data: str | None = None):
        if data is None:
            data = simpledialog.askstring("Pendências até", "Vencimento até (dd/mm/aaaa):", initialvalue=_tela(date.today().isoformat()),
                                          parent=self)
            if data is None:
                return None
        try:
            iso = _iso(data)
        except ValueError:
            messagebox.showinfo("Pendências até", "Data inválida (use dd/mm/aaaa).", parent=self)
            return None
        return JanelaConsultaBancaria(self.app, f"Pendências até {_tela(iso)}", pendentes=True, ate=iso)

    def personalizada(self, respostas: dict | None = None):
        if respostas is None:
            contas = ["Todas"] + [c["nome"] for c in self.contas]
            f = _Formulario(self, "Consulta personalizada", [
                ("conta", "Conta", contas[0], contas), ("texto", "Histórico ou documento contém", "", None),
                ("de", "Emissão de (dd/mm/aaaa)", "", None), ("ate", "Emissão até (dd/mm/aaaa)", "", None),
                ("venc_de", "Vencimento de", "", None), ("venc_ate", "Vencimento até", "", None),
                ("comp_de", "Compensação de", "", None), ("comp_ate", "Compensação até", "", None),
                ("valor_min", "Valor de (saída = negativo)", "", None), ("valor_max", "Valor até", "", None),
                ("situacao", "Situação", "Todas", ["Todas", "Pendentes", "Compensados"])])
            self.wait_window(f)
            respostas = f.resultado
        if not respostas:
            return None
        try:
            filtros = {"texto": respostas.get("texto", ""), "valor_min": respostas.get("valor_min", ""),
                       "valor_max": respostas.get("valor_max", ""),
                       **{k: _iso(respostas[k]) if respostas.get(k) else "" for k in ("de", "ate", "venc_de", "venc_ate", "comp_de", "comp_ate")},
                       "conta_id": next((c["id"] for c in self.contas if c["nome"] == respostas.get("conta")), ""),
                       "pendentes": respostas.get("situacao") == "Pendentes"}
        except ValueError:
            messagebox.showinfo("Consulta personalizada", "Data inválida (use dd/mm/aaaa).", parent=self)
            return None
        return JanelaConsultaBancaria(self.app, "Consulta personalizada", so_compensados=respostas.get("situacao") == "Compensados",
                                      **filtros)

    def saldos(self):
        from opensac_terminal.telas.relatorios import JanelaRelatorios
        j = JanelaRelatorios(self.app, "bancario_saldos")
        j.gerar()  # não tem período para escolher: já mostra
        return j

    def imprimir_extrato(self) -> str | None:
        conta = self.conta()
        if conta is None:
            return None
        try:
            dados = self.app.api.relatorio_arquivo("bancario_extrato", "pdf", _iso(self.var_inicio.get()), _iso(self.var_fim.get()),
                                                   conta_id=conta["id"])
        except (ValueError, ErroApi) as e:
            messagebox.showinfo("Extrato", str(e), parent=self)
            return None
        caminho = os.path.join(tempfile.gettempdir(), f"opensac-extrato-{conta['id']}.pdf")
        Path(caminho).write_bytes(dados)
        try:
            imprimir_arquivo(caminho)
        except OSError as e:
            messagebox.showinfo("Extrato", f"PDF salvo em {caminho}, mas não deu para imprimir: {e}", parent=self)
        return caminho

    def abrir_contas(self):
        j = JanelaContasBancarias(self.app)
        self.wait_window(j)
        self.carregar_contas(escolher=(self.conta() or {}).get("id"))


class JanelaContasBancarias(Janela):
    AJUDA = "bancario"

    def __init__(self, app):
        super().__init__(app, "Contas bancárias e caixa", "760x440")
        self.barra([("＋ Nova", self.nova, "nova"), ("✎ Alterar", self.alterar, "alt"), None, ("Excluir", self.excluir, "exc")])
        q, c = quadro(self, None)
        q.pack(fill="both", expand=True, padx=12, pady=(6, 12))
        self.grade = montar_grade(c, [("id", "Código", 60, "center", False), ("nome", "Nome", 170, "w", True),
                                      ("banco", "Banco", 55, "center", False), ("banco_nome", "Nome do banco", 150, "w", True),
                                      ("agencia", "Agência", 70, "w", False), ("numero", "Conta", 90, "w", False),
                                      ("saldo", "Saldo", 110, "e", False), ("ativo", "Ativa", 60, "center", False)])
        self.grade.pack(fill="both", expand=True)
        self.grade.bind("<Double-1>", lambda _e: self.alterar())
        self.bind("<Control-Insert>", lambda _e: (self.nova(), "break")[1])
        self.carregar()

    def carregar(self):
        self.grade.delete(*self.grade.get_children())
        try:
            self.contas = self.app.api.contas_bancarias()
        except ErroApi as e:
            messagebox.showerror("Contas bancárias", str(e), parent=self)
            return
        for c in self.contas:
            self.grade.insert("", "end", iid=str(c["id"]), values=(c["id"], c["nome"], c.get("banco") or "", c.get("banco_nome") or "",
                                                                   c.get("agencia") or "",
                                                                   c.get("numero") or "", brl(c["saldo"]), "Sim" if c["ativo"] else "Não"))

    def _form(self, conta: dict | None, respostas: dict | None = None) -> bool:
        if respostas is None:
            conta = conta or {}
            f = _Formulario(self, "Conta bancária", [
                ("nome", "Nome (ex.: Caixa da loja)", conta.get("nome", ""), None),
                ("banco", "Banco (código e nome)", self._banco_rotulo(conta.get("banco")), self._bancos()),
                ("agencia", "Agência", conta.get("agencia") or "", None), ("numero", "Número da conta", conta.get("numero") or "", None),
                ("saldo_inicial", "Saldo inicial (R$)", f"{conta.get('saldo_inicial', 0):.2f}".replace(".", ","), None),
                ("ativo", "Ativa", "Sim" if conta.get("ativo", 1) else "Não", ["Sim", "Não"])])
            self.wait_window(f)
            respostas = f.resultado
        if not respostas:
            return False
        dados = {**respostas, "ativo": 1 if respostas.get("ativo", "Sim") == "Sim" else 0,
                 "banco": str(respostas.get("banco") or "").split(" · ")[0].strip()}
        if conta and conta.get("id"):
            dados["id"] = conta["id"]
        try:
            self.app.api.salvar_conta_bancaria(dados)
        except ErroApi as e:
            messagebox.showinfo("Conta bancária", str(e), parent=self)
            return False
        self.carregar()
        return True

    def _bancos(self) -> list[str]:
        """Bancos cadastrados (Cadastros > Bancos) como “001 · Banco do Brasil”; o nome vem sozinho pelo código."""
        if not hasattr(self, "_lista_bancos"):
            try:
                self._lista_bancos = [""] + [f"{b['codigo']} · {b['nome']}" for b in self.app.api.codigos("banco")]
            except ErroApi:
                self._lista_bancos = [""]
        return self._lista_bancos

    def _banco_rotulo(self, codigo) -> str:
        codigo = str(codigo or "").strip()
        return next((b for b in self._bancos() if codigo and b.split(" · ")[0] == codigo.zfill(3)), codigo)

    def _escolhida(self) -> dict | None:
        sel = self.grade.selection()
        return next((c for c in self.contas if str(c["id"]) == sel[0]), None) if sel else None

    def nova(self, respostas: dict | None = None) -> bool:
        return self._form(None, respostas)

    def alterar(self, respostas: dict | None = None) -> bool:
        conta = self._escolhida()
        return conta is not None and self._form(conta, respostas)

    def excluir(self, confirmar: bool = True) -> bool:
        conta = self._escolhida()
        if conta is None or (confirmar and not messagebox.askyesno("Excluir", f"Excluir a conta {conta['nome']}?", parent=self)):
            return False
        try:
            self.app.api.excluir_conta_bancaria(conta["id"])
        except ErroApi as e:
            messagebox.showinfo("Excluir", str(e), parent=self)
            return False
        self.carregar()
        return True


class JanelaConsultaBancaria(Janela):
    """Resultado das consultas do movimento bancário (Pendências, Pendências até, Consulta personalizada) e os cancelados."""
    AJUDA = "bancario"

    def __init__(self, app, titulo: str, so_compensados: bool = False, cancelados=None, **filtros):
        super().__init__(app, titulo, "1000x460")
        q, c = quadro(self, None)
        q.pack(fill="both", expand=True, padx=12, pady=(10, 4))
        self.grade = montar_grade(c, [("conta", "Conta", 150, "w", False), ("data", "Emissão", 85, "center", False),
                                      ("venc", "Vencimento", 85, "center", False), ("doc", "Documento", 95, "w", False),
                                      ("descricao", "Histórico", 260, "w", True), ("valor", "Valor", 105, "e", False),
                                      ("comp", "Cancelado em" if cancelados else "Compensado em", 105, "center", False)])
        self.grade.pack(fill="both", expand=True)
        self.dona = cancelados  # tela do Movimento bancário, para atualizar depois de desfazer
        if cancelados:
            pe = ttk.Frame(self, padding=(12, 0, 12, 10))
            pe.pack(side="bottom", fill="x")
            ttk.Button(pe, text="↷ Desfazer cancelamento", style="Primario.TButton", command=self.desfazer).pack(side="right")
        self.rotulo = ttk.Label(self, style="Suave.TLabel", anchor="w")
        self.rotulo.pack(fill="x", padx=14, pady=(0, 10))
        try:
            self.linhas = self.app.api.cancelados_bancario() if cancelados else self.app.api.consulta_bancaria(**filtros)
        except ErroApi as e:
            messagebox.showerror(titulo, str(e), parent=self)
            self.linhas = []
        if so_compensados:
            self.linhas = [m for m in self.linhas if m.get("compensacao")]
        for m in self.linhas:
            self.grade.insert("", "end", iid=str(m["id"]), values=(
                m["conta"], _tela(m["data"]), _tela(m.get("vencimento") or ""), m.get("documento") or "", m["descricao"],
                brl(m["valor"]), _tela(m["cancelado_em"][:10]) if cancelados else _tela(m.get("compensacao") or "") or "pendente"))
        self.rotulo.config(text=f"{len(self.linhas)} lançamento(s) · total {brl(sum(m['valor'] for m in self.linhas))}")


    def desfazer(self, confirmar: bool = True) -> bool:
        sel = self.grade.selection()
        if not sel:
            messagebox.showinfo("Desfazer cancelamento", "Escolha um lançamento na lista.", parent=self)
            return False
        if confirmar and not messagebox.askyesno("Desfazer cancelamento", "Deseja desfazer o cancelamento?", default="no", parent=self):
            return False
        try:
            self.app.api.cancelar_bancario(int(sel[0]), desfazer=True)
            self.linhas = self.app.api.cancelados_bancario()
        except ErroApi as e:
            messagebox.showinfo("Desfazer cancelamento", str(e), parent=self)
            return False
        ficam = {str(m["id"]) for m in self.linhas}
        self.grade.delete(*[i for i in self.grade.get_children() if i not in ficam])  # a transferência volta com as duas pernas
        self.rotulo.config(text=f"{len(self.linhas)} lançamento(s) · total {brl(sum(m['valor'] for m in self.linhas))}")
        if self.dona and self.dona.winfo_exists():
            self.dona.atualizar()
        return True


class JanelaImportarOFX(Janela):
    """Importar extrato bancário de arquivo OFX (como no original): escolhe o arquivo, confere e lança os marcados, já compensados."""
    AJUDA = "bancario"

    def __init__(self, tela):
        super().__init__(tela.app, "Importar extrato do banco (OFX)", "900x560")
        self.minsize(780, 440)
        self.tela, self.arquivo, self.dados = tela, b"", None
        topo = ttk.Frame(self, padding=(14, 12, 14, 4))
        topo.pack(fill="x")
        ttk.Button(topo, text="📂 Selecionar arquivo…", style="Primario.TButton", command=self.escolher).pack(side="left")
        ttk.Label(topo, text="Lançar na conta", style="Suave.TLabel").pack(side="left", padx=(16, 4))
        self.contas = [c for c in tela.contas if c.get("ativo", 1)]
        self.cb = ttk.Combobox(topo, values=[c["nome"] for c in self.contas], state="readonly", width=30)
        atual = tela.conta()
        if self.contas:
            self.cb.current(next((n for n, c in enumerate(self.contas) if atual and c["id"] == atual["id"]), 0))
        self.cb.pack(side="left")
        self.rotulo = ttk.Label(self, style="Suave.TLabel", wraplength=860, justify="left",
                                text="Baixe o extrato no site ou app do banco no formato OFX e selecione o arquivo aqui.")
        self.rotulo.pack(fill="x", padx=14)
        rodape = ttk.Frame(self, padding=12)
        rodape.pack(fill="x", side="bottom")
        ttk.Button(rodape, text="Todas", command=lambda: self.grade.selection_set(self._novos())).pack(side="left")
        ttk.Button(rodape, text="Nenhuma", command=lambda: self.grade.selection_set(())).pack(side="left", padx=6)
        ttk.Button(rodape, text="Fechar", command=self.destroy).pack(side="right")
        ttk.Button(rodape, text="✔ Confirmar (importar as marcadas)", style="Primario.TButton", command=self.importar).pack(side="right", padx=8)
        self.grade = montar_grade(self, [("data", "Data", 90, "center", False), ("descricao", "Histórico", 340, "w", True),
                                         ("documento", "Documento", 120, "w", False), ("valor", "Valor", 110, "e", False),
                                         ("situacao", "Situação", 110, "center", False)], selectmode="extended")
        self.grade.tag_configure("ja", foreground="#8a8a8a")
        self.grade.tag_configure("saida", foreground="#c62828")
        self.grade.pack(fill="both", expand=True, padx=12, pady=6)

    def _novos(self) -> list[str]:
        return [l["chave"] for l in (self.dados or {}).get("lancamentos", []) if not l["importado"]]

    def escolher(self, caminho: str | None = None) -> int:
        caminho = caminho or filedialog.askopenfilename(parent=self, title="Extrato OFX", filetypes=[("Extrato OFX", "*.ofx"), ("Todos", "*.*")])
        if not caminho:
            return 0
        try:
            self.arquivo = Path(caminho).read_bytes()
            self.dados = self.app.api.extrato_ofx(self.arquivo)
        except (ErroApi, OSError) as e:
            messagebox.showerror(self.title(), str(e), parent=self)
            return 0
        self._mostrar()
        return len(self.dados["lancamentos"])

    def _mostrar(self) -> None:
        self.grade.delete(*self.grade.get_children())
        for l in self.dados["lancamentos"]:
            self.grade.insert("", "end", iid=l["chave"], tags=("ja",) if l["importado"] else (("saida",) if l["valor"] < 0 else ()), values=(
                _tela(l["data"]), l["descricao"], l["documento"], brl(l["valor"]), "já importado" if l["importado"] else "novo"))
        novos = self._novos()
        self.grade.selection_set(novos)
        d = self.dados
        self.rotulo.config(text=f"Banco {d['banco'] or '—'}  ·  Agência {d['agencia'] or '—'}  ·  Conta {d['conta'] or '—'}  ·  "
                                f"{len(d['lancamentos'])} lançamento(s), {len(novos)} novo(s). Marque com Ctrl+clique.")

    def importar(self, confirmar: bool = True) -> int:
        novos = set(self._novos())
        chaves = [c for c in self.grade.selection() if c in novos]
        if not chaves or self.cb.current() < 0:
            messagebox.showinfo(self.title(), "Escolha a conta e marque pelo menos um lançamento novo.", parent=self)
            return 0
        conta = self.contas[self.cb.current()]
        if confirmar and not messagebox.askyesno(self.title(), f"Lançar {len(chaves)} movimento(s) na conta {conta['nome']}?", parent=self):
            return 0
        try:
            n = self.app.api.extrato_ofx(self.arquivo, conta["id"], chaves)["importados"]
            self.dados = self.app.api.extrato_ofx(self.arquivo)
        except ErroApi as e:
            messagebox.showerror(self.title(), str(e), parent=self)
            return 0
        self._mostrar()
        self.tela.atualizar()
        return n
