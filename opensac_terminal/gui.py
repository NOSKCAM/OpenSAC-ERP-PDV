"""OpenSAC-Terminal: programa de desktop (tkinter) que fala com o OpenSAC-Server.

Estrutura inspirada em sistemas de gestão clássicos (menu, grade de ícones, cadastros com barra
de navegação, venda em três faixas), com visual leve: fundo claro, cartões brancos e o verde do OpenSAC.
Todos os ícones são desenhados em código; nada é copiado de outro programa.
tkinter vem com o Python e é leve, bom para máquinas fracas. A senha nunca é salva.
"""
import gc
import os
import tempfile
import tkinter as tk
from datetime import date
from pathlib import Path
from tkinter import messagebox, ttk

from opensac_core.dinheiro import num_txt
from opensac_terminal import erros
from opensac_terminal.cliente import ClienteApi, ErroApi
from opensac_terminal.opcoes_locais import (
    ajustar_hora,
    dica_aleatoria,
    diferenca_de_hora,
    opcao,
)
from opensac_terminal.telas.ajuda import abrir_ajuda
from opensac_terminal.telas.atualizar import (
    JanelaAtualizar,
    vigiar_atualizacao,
)
from opensac_terminal.telas.bancario import (
    JanelaContasBancarias,
    JanelaMovimentoBancario,
)
from opensac_terminal.telas.bandeiras import JanelaBandeiras
from opensac_terminal.telas.base import (
    ARQ_CONFIG,
    ARQ_FUNDO_MENU,
    COR,
    Icone,
    Rolavel,
    abrir_arquivo,
    aplicar_estilo,
    area_util,
    brl,
    centralizar,
    centralizar_dialogo,
    emoldurar,  # noqa: F401 (reexportados para quem importa de gui)
    imprimir_arquivo,
    ler_casas,
    ler_config,
    ligar_teclado,
    salvar_config,
)
from opensac_terminal.telas.boletos import (
    DialogoReceberBoleto,
    JanelaBoletos,
    JanelaCobrancas,
)
from opensac_terminal.telas.cartoes import JanelaCartoes
from opensac_terminal.telas.cheques import JanelaCheques
from opensac_terminal.telas.classificacoes import JanelaClassificacoes
from opensac_terminal.telas.compras import JanelaCompras
from opensac_terminal.telas.conferencia import JanelaConferencia
from opensac_terminal.telas.config_local import JanelaConfigLocal
from opensac_terminal.telas.consulta_precos import JanelaConsultaPrecos
from opensac_terminal.telas.copia import TITULO as TITULO_COPIA
from opensac_terminal.telas.copia import JanelaCopia, texto_do_resultado
from opensac_terminal.telas.devolucao import JanelaDevolucao
from opensac_terminal.telas.erro import JanelaErro
from opensac_terminal.telas.escolha_visual import JanelaEscolhaVisual, falta_responder
from opensac_terminal.telas.estoque import JanelaBaixa, JanelaBaixas  # noqa: F401
from opensac_terminal.telas.etiquetas import JanelaEtiquetas
from opensac_terminal.telas.ferramentas import (  # noqa: F401
    JanelaAtalhos,
    JanelaCalculadora,
    JanelaConfiguracoes,
    JanelaJanelas,
    pedir_backup_ao_servidor,
)
from opensac_terminal.telas.ferramentas import (
    abrir_programa_backup as ferramentas_abrir_backup,
)
from opensac_terminal.telas.formularios import JanelaFormularios
from opensac_terminal.telas.inventario import JanelaInventario
from opensac_terminal.telas.lembretes import JanelaLembretes, abrir_ao_entrar
from opensac_terminal.telas.lista_telefonica import JanelaListaTelefonica
from opensac_terminal.telas.listas import JanelaListas
from opensac_terminal.telas.maquininha import (
    JanelaMaquininhas,
    JanelaPagamentosMaquininha,
)
from opensac_terminal.telas.pessoas import JanelaPessoas
from opensac_terminal.telas.primeiros_passos import JanelaPrimeirosPassos
from opensac_terminal.telas.promocoes import JanelaPromocoes
from opensac_terminal.telas.ramo import JanelaRamo
from opensac_terminal.telas.registro import REGISTROS, JanelaRegistro
from opensac_terminal.telas.relatorios import JanelaRelatorios
from opensac_terminal.telas.suporte import JanelaSuporte
from opensac_terminal.telas.tabela import JanelaTabela  # noqa: F401
from opensac_terminal.telas.tabelas import JanelaTabelasPreco
from opensac_terminal.telas.tecnobyte import JanelaTecnobyte
from opensac_terminal.telas.tela_solucionador import JanelaSolucionador  # noqa: F401
from opensac_terminal.telas.usuarios import JanelaUsuarios
from opensac_terminal.telas.vendas import (  # noqa: F401
    CampoBusca,
    JanelaPendentes,
    JanelaVenda,
    JanelaVendas,
)


def _fundo_ativo() -> bool:
    """Fundo do menu: só com a imagem escolhida E a opção ligada nas configurações (desligada por padrão)."""
    return ARQ_FUNDO_MENU.exists() and bool(ler_config().get("fundo_menu_ativo", False))


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("OpenSAC")
        self.minsize(640, 300)  # o menu é uma faixa baixa no topo (a tela de entrada abre maior)
        centralizar(self, 860, 640)
        self.familia = aplicar_estilo(self)
        ligar_teclado(self)  # ↑/↓ entre campos e listas prontas para as setas, em todas as janelas
        self.bind_class("Toplevel", "<Map>", centralizar_dialogo, add="+")  # caixinhas abrem no meio da janela
        self.configs = {}
        self.permissoes: set = set()
        if ler_config().get("ponto_para_virgula", False):  # opção do original, que vem desligada: o ponto do teclado numérico vira vírgula
            self.bind_class("TEntry", "<KP_Decimal>", self._ponto_virgula)
            self.bind_class("Entry", "<KP_Decimal>", self._ponto_virgula)
        self.logo = self.logo_grande = None
        try:  # a logo é opcional: sem o arquivo, o programa abre igual
            self.logo = tk.PhotoImage(file=str(Path(__file__).parent / "assets" / "logo.png"))
            self.logo_grande = self.logo.subsample(2)
            self.iconphoto(True, self.logo)
        except tk.TclError:
            self.logo = None
        self.api: ClienteApi | None = None
        self.bind_all("<F12>", lambda _e: JanelaCalculadora(self) if self.api else None)
        self.bind_all("<Control-Alt-c>", lambda _e: JanelaCalculadora(self) if self.api else None)  # também a tecla do original
        self.bind_all("<Control-Alt-j>", lambda _e: self.tela(JanelaJanelas) if self.api else None)
        self.bind_all("<Control-Alt-g>", lambda _e: self.imprimir_bobina(so_gaveta=True) if self.api else None)  # como no original
        self.usuario = ""
        self.papel = ""
        from opensac_terminal.copia import CopiaLocal
        self.copia = CopiaLocal(ARQ_CONFIG.parent / ".opensac_copia")  # a última cópia do banco neste terminal (desligada por padrão)
        self._vigiando = self._perguntando_copia = self._servidor_fora = False
        self.vigiar_copia()
        erros.instalar(lambda t, e, tb: self.after(0, self.mostrar_erro, t, e, tb))
        self._montar_login()

    def report_callback_exception(self, tipo, erro, tb):
        """Qualquer erro dentro de um botão/tecla cai aqui em vez de sumir no terminal."""
        if self.aviso_simples(tipo, erro):
            return
        self.mostrar_erro(tipo, erro, tb)

    def aviso_simples(self, tipo, erro) -> bool:
        """O que não é defeito não abre relatório de erro: servidor que recusou ou caiu, valor digitado errado, janela já fechada."""
        if issubclass(tipo, tk.TclError):
            return any(t in str(erro) for t in ("invalid command name", "bad window path name", "has been destroyed"))
        if issubclass(tipo, ErroApi) or (tipo is ValueError and str(erro).startswith(("data inválida", "isto não é um número"))):
            messagebox.showwarning("OpenSAC", str(erro)[:1].upper() + str(erro)[1:])
            return True
        if issubclass(tipo, OSError) and erro.filename:  # pasta que sumiu, pen drive fora, planilha aberta no Excel
            messagebox.showwarning("OpenSAC", erros.do_arquivo(erro))
            return True
        return False

    def mostrar_erro(self, tipo, erro, tb):
        relatorio = erros.montar_relatorio(tipo, erro, tb)
        try:
            return JanelaErro(self, relatorio)
        except tk.TclError:  # a própria janela não abre (programa fechando): ao menos registra
            erros.registrar(relatorio)
            return None

    # ---------- login ----------
    def _montar_login(self):
        self.quadro = ttk.Frame(self)
        self.quadro.pack(expand=True)
        cartao = self.cartao_login = ttk.Frame(self.quadro, style="Card.TFrame", padding=28)
        cartao.pack()
        cfg = ler_config()
        try:  # logo em cima de uma placa escura (o texto da logo é branco)
            self.logo_login = tk.PhotoImage(file=str(Path(__file__).parent / "assets" / "logo_login.png"))
            self.rotulo_logo_login = tk.Label(cartao, image=self.logo_login, background=COR["card"])
            self.rotulo_logo_login.grid(row=0, columnspan=2, pady=(0, 12))
        except tk.TclError:
            if self.logo is not None:
                tk.Label(cartao, image=self.logo_grande, background=COR["card"]).grid(row=0, columnspan=2, pady=(0, 8))
        self.var_empresa = tk.StringVar(value=cfg.get("empresa") or "OpenSAC")
        ttk.Label(cartao, textvariable=self.var_empresa, style="Titulo.TLabel", background=COR["card"]
                  ).grid(row=1, columnspan=2, pady=(0, 2))
        ttk.Label(cartao, text="Entre para continuar", style="Card.TLabel", foreground=COR["suave"]
                  ).grid(row=2, columnspan=2, pady=(0, 16))
        self.modo = cfg.get("modo", "terminal")  # "servidor" ou "terminal": escolhido na instalação, não na tela
        self.var_servidor = tk.StringVar(value=cfg.get("servidor", "http://192.168.0.10:8080"))
        self.var_login, self.var_senha = tk.StringVar(), tk.StringVar()
        self.rotulo_servidor = ttk.Label(cartao, text="Servidor", style="Card.TLabel", foreground=COR["suave"])
        self.campo_servidor = ttk.Entry(cartao, textvariable=self.var_servidor, width=32)
        self.campo_servidor.bind("<FocusOut>", lambda _e: self._buscar_empresa())
        self.campos_acesso = []  # Usuário e Senha: só aparecem depois que o servidor respondeu
        for linha, (texto, var, oculto) in enumerate([("Usuário", self.var_login, False), ("Senha", self.var_senha, True)], start=5):
            rot = ttk.Label(cartao, text=texto, style="Card.TLabel", foreground=COR["suave"])
            rot.grid(row=linha, column=0, sticky="e", padx=(0, 10), pady=5)
            ent = ttk.Entry(cartao, textvariable=var, width=32, show="•" if oculto else "")
            ent.grid(row=linha, column=1, pady=5)
            self.campos_acesso += [rot, ent]
        self.rotulo_conexao = ttk.Label(cartao, text="Procurando o servidor…", style="Card.TLabel", foreground=COR["suave"],
                                        background=COR["card"], wraplength=320, justify="center")
        self.rotulo_conexao.grid(row=6, columnspan=2, pady=4)
        for w in self.campos_acesso:  # até o servidor responder, só “Procurando o servidor…”
            w.grid_remove()
        self.rotulo_erro = ttk.Label(cartao, style="Erro.TLabel", background=COR["card"], wraplength=300)
        self.rotulo_erro.grid(row=7, columnspan=2, pady=4)
        self.conectado = False
        self._tentar_de_novo = None
        self.botao_entrar = ttk.Button(cartao, text="Entrar", style="Primario.TButton", command=self.entrar)
        self.botao_entrar.grid(row=8, columnspan=2, sticky="ew", pady=(6, 0))
        ttk.Button(cartao, text="Problemas para conectar?", style="Barra.TButton",
                   command=self.solucionar_conexao).grid(row=9, columnspan=2, pady=(10, 0))
        self.botao_copia = ttk.Button(cartao, text="", command=self.usar_copia)
        self.botao_copia.grid(row=10, columnspan=2, sticky="ew", pady=(10, 0))
        self.botao_copia.grid_remove()
        self.bind("<Return>", self._enter)
        self._alternar_servidor()
        if not cfg.get("ja_entrou"):  # 1ª vez neste computador: diz o usuário e a senha de fábrica
            self.rotulo_primeiro = ttk.Label(
                cartao, text="Primeiro acesso: usuário ADM e senha 12345.\nDepois troque a senha em ⚙ > Alterar minha senha.",
                style="Card.TLabel", foreground=COR["acento_escuro"], justify="center", wraplength=320)
            self.rotulo_primeiro.grid(row=3, columnspan=2, pady=(0, 10))
            self.var_login.set("ADM")
            self.after(500, lambda: messagebox.showinfo(
                "Primeiro acesso", "Bem-vindo ao OpenSAC!\n\nUsuário: ADM\nSenha: 12345\n\n"
                "Depois de entrar, troque a senha em ⚙ > Alterar minha senha, para ninguém mais entrar com ela.", parent=self))

    def _mostrar_conexao(self, ok: bool):
        """Como no original: primeiro acha o servidor (o banco de dados está lá); só então pede usuário e senha.
        Sem servidor, a tela mostra só o endereço e o botão Conectar, e tenta de novo sozinha a cada 5 segundos."""
        self.conectado = ok
        if self._tentar_de_novo:
            self.after_cancel(self._tentar_de_novo)
            self._tentar_de_novo = None
        if ok:
            for w in self.campos_acesso:
                w.grid()
            self.rotulo_conexao.grid_remove()
            self.botao_copia.grid_remove()
            if self.copia.url:
                self.rotulo_erro.config(text=f"Última cópia do banco: {self.copia.de}. O servidor está desligado; o que for feito aqui entra "
                                        "nele quando ele voltar.")
            self.botao_entrar.config(text="Entrar")
            if self.focus_get() is None or self.focus_get() is self or self.focus_get() is self.botao_entrar:
                self.campos_acesso[3 if self.var_login.get() else 1].focus_set()
            return
        for w in self.campos_acesso:
            w.grid_remove()
        if self.modo == "servidor":
            texto = "O servidor deste computador ainda não respondeu (pode estar ligando). Tentando de novo…"
        else:
            texto = ("Não achei o servidor neste endereço. Confira se o computador do servidor está ligado e o endereço "
                     "está certo, e clique em Conectar.")
        self.rotulo_conexao.config(text=texto, foreground=COR["acento_escuro"])
        self.rotulo_conexao.grid()
        self.botao_entrar.config(text="Conectar")
        if self.copia.pronta:
            self.botao_copia.config(text=f"Usar a última cópia ({self.copia.de})")
            self.botao_copia.grid()
        self._tentar_de_novo = self.after(5000, self._buscar_empresa)

    ENDERECO_LOCAL = "http://127.0.0.1:8080"

    def _endereco(self) -> str:
        """No computador do servidor o endereço é o próprio computador; nos outros, o digitado (ou a última cópia, se aberta)."""
        if self.copia.url:
            return self.copia.url
        if self.modo == "servidor":
            return self.ENDERECO_LOCAL
        endereco = self.var_servidor.get().strip()
        return endereco if endereco.lower().startswith(("http://", "https://")) else f"http://{endereco}"  # quem digita só o IP

    def _alternar_servidor(self):
        if self.modo == "servidor":  # instalação servidor: o endereço é este próprio computador
            self.rotulo_servidor.grid_remove()
            self.campo_servidor.grid_remove()
        else:
            self.rotulo_servidor.grid(row=4, column=0, sticky="e", padx=(0, 10), pady=5)
            self.campo_servidor.grid(row=4, column=1, pady=5)
        self._buscar_empresa()

    def _buscar_empresa(self):
        """Nome e logo da empresa vindos do servidor. A rede fica numa linha separada: a tela de entrada aparece na
        hora e não trava esperando o servidor (que pode estar ligando ou longe)."""
        import threading
        endereco = self._endereco()
        resultado: dict = {}

        def buscar():
            try:
                api = ClienteApi(endereco, timeout=1.5)
                dados = api.publico()
                resultado["ok"] = True
                resultado["nome"] = dados.get("empresa")
                resultado["png"] = api.logo_da_empresa() if dados.get("logo") else None
            except ErroApi:
                pass
            resultado["fim"] = True
        threading.Thread(target=buscar, daemon=True).start()
        self.after(150, self._aplicar_empresa, resultado, 40)

    def _aplicar_empresa(self, resultado: dict, tentativas: int):
        if not resultado.get("fim"):
            if tentativas > 0:
                self.after(150, self._aplicar_empresa, resultado, tentativas - 1)
            return
        if not getattr(self, "rotulo_erro", None) or not self.rotulo_erro.winfo_exists():
            return  # já entrou: a tela de entrada não existe mais
        self._mostrar_conexao(bool(resultado.get("ok")))
        if resultado.get("nome"):
            self.var_empresa.set(resultado["nome"])
            salvar_config(empresa=resultado["nome"])
        png = resultado.get("png")
        if png:
            try:
                import base64
                img = tk.PhotoImage(data=base64.b64encode(png))
                while img.height() > 110:
                    img = img.subsample(2)
                self.logo_login = img
                if getattr(self, "rotulo_logo_login", None) is not None:
                    self.rotulo_logo_login.configure(image=img, background=COR["card"])
            except tk.TclError:
                pass

    # ---------- última cópia do banco (servidor desligado) ----------
    def vigiar_copia(self) -> None:
        """Ligada: atualiza a cópia e entrega o que foi feito nela, sozinha, enquanto o programa está aberto."""
        if self._vigiando or not self.copia.ativa:
            return
        self._vigiando = True
        self.copia.vigiar()
        self.after(2000, self._avisos_copia)

    def _avisos_copia(self) -> None:
        import queue
        try:
            texto = texto_do_resultado(self.copia.avisos.get_nowait())
            if texto:
                messagebox.showinfo("O servidor voltou", texto, parent=self)
        except queue.Empty:
            pass
        if self.winfo_exists():
            self.after(2000, self._avisos_copia)

    def usar_copia(self) -> bool:
        self.config(cursor="watch")
        self.update_idletasks()
        try:
            self.copia.abrir()
        except Exception as e:  # noqa: BLE001 - disco cheio, arquivo preso...: a tela de entrada continua aberta
            messagebox.showerror(TITULO_COPIA, f"Não consegui abrir a cópia: {e}", parent=self)
            return False
        finally:
            self.config(cursor="")
        gc.disable()
        self._faxina()
        self.campo_servidor.config(state="disabled")
        self._buscar_empresa()
        return True

    def _faxina(self, volta: int = 0) -> None:
        """Na cópia, o servidor roda dentro deste programa. A limpeza de memória do Python mexe em peças da tela: se acontecesse na
        parte do servidor enquanto a tela espera a resposta dele, os dois se esperariam para sempre. Então ela roda só aqui."""
        if not self.copia.url:
            gc.enable()
            return
        gc.collect(1 if volta % 12 else 2)
        self.after(5000, self._faxina, volta + 1)

    def _servidor_caiu(self) -> None:
        """Estava no servidor e ele desligou: oferece a última cópia (uma vez a cada queda)."""
        if self._perguntando_copia or not self._servidor_fora or not self.copia.pronta or self.copia.url or self.api is None:
            return
        self._perguntando_copia = True
        if messagebox.askyesno("Servidor desligado", f"O servidor não responde.\n\nContinuar na última cópia do banco ({self.copia.de})? É preciso entrar de novo. "
                               "O que ainda não foi concluído nas telas abertas se perde.", parent=self) and self._telas_deixam_sair():
            self.trocar_usuario()
            self.usar_copia()

    def _servidor_voltou(self) -> None:
        if self._perguntando_copia or not self.copia.url or self.api is None:
            return
        self._perguntando_copia = True
        n = self.copia.esperando()
        if messagebox.askyesno("O servidor voltou", "O servidor está ligado de novo.\n\nVoltar para ele agora?"
                               + (f" O que foi feito na cópia ({n}) entra nele." if n else "") + " É preciso entrar de novo.", parent=self) and self._telas_deixam_sair():
            self.trocar_usuario()

    def solucionar_conexao(self):
        JanelaSolucionador(self, so_conexao=True, endereco=self._endereco())

    def solucionador(self):
        JanelaSolucionador(self)

    def codigos(self, tipo: str):
        from opensac_terminal.telas.classificacoes import JanelaCodigos
        return JanelaCodigos(self, tipo)

    def vendedor_externo(self):
        from opensac_terminal.telas.vendedor_externo import JanelaVendedorExterno
        return JanelaVendedorExterno(self)

    def consulta_sql(self):
        from opensac_terminal.telas.filtro_sql import JanelaConsultaSql
        return JanelaConsultaSql(self)

    def cadastros_mudaram(self):
        """Produto ou pessoa salvo: as telas de Vendas/PDV abertas releem (sem fechar e abrir de novo)."""
        for w in self.winfo_children():
            if hasattr(w, "cadastros_mudaram") and w is not self:
                w.after_idle(w.cadastros_mudaram)

    def ajustar_geradores(self, perguntar=None, mostrar=None):
        """Ferramentas > Ajustar geradores de códigos (manual): pede confirmação e reajusta a contagem de cada área."""
        if not (perguntar or messagebox.askyesno)("Ajustar geradores de códigos",
                                                  "Reajustar os geradores de códigos a partir do último código cadastrado "
                                                  "em cada área?\n\nSó é preciso se der problema na numeração automática."):
            return None
        try:
            ajustados = self.api.ajustar_geradores()
        except ErroApi as e:
            (mostrar or messagebox.showerror)("Ajustar geradores de códigos", str(e))
            return None
        texto = "\n".join(f"{a['area']}: {a['antes']} → {a['agora']}" for a in ajustados) or "Todos os geradores já estavam certos."
        (mostrar or messagebox.showinfo)("Ajustar geradores de códigos", texto)
        return ajustados

    def _receber_impressoes(self):
        """Impressões pedidas pelo celular para as impressoras deste computador (Configurações locais > Geral)."""
        if self.copia.url or not opcao("receber_impressoes") or not getattr(self.api, "token", None):
            return
        from opensac_terminal.impressao_celular import Recebedor
        self.recebedor = Recebedor(self.api.base_url, self.api.token)
        self.recebedor.start()

    def _atender_remoto(self):
        """Acesso remoto pedido pelo administrador no celular (Configurações locais > Geral para desligar)."""
        if self.copia.url or not opcao("aceitar_remoto") or not getattr(self.api, "token", None):
            return
        from opensac_terminal.remoto import Atendente
        self.atendente_remoto = Atendente(self.api.base_url, self.api.token, registrar=not opcao("receber_impressoes"))
        self.atendente_remoto.start()
        self._avisos_remoto()

    def _avisos_remoto(self):
        """Quem está no computador vê quando o administrador pediu acesso (nada acontece escondido)."""
        import queue
        try:
            texto = self.atendente_remoto.avisos.get_nowait()
            messagebox.showinfo("Acesso remoto", texto, parent=self)
        except queue.Empty:
            pass
        if self.winfo_exists():
            self.after(2_000, self._avisos_remoto)

    def _enter(self, _e):
        if self.api is None:
            self.entrar()

    def entrar(self) -> bool:
        api = ClienteApi(self._endereco())
        if not self.conectado:  # Conectar: confere o servidor agora; achando, pede usuário e senha
            try:
                ClienteApi(self._endereco(), timeout=3).publico()
            except ErroApi:
                self._mostrar_conexao(False)  # a explicação simples já aparece; detalhes em “Problemas para conectar?”
                self.rotulo_erro.config(text="")
                return False
            self.rotulo_erro.config(text="")
            self._mostrar_conexao(True)
            self._buscar_empresa()  # nome e logo da empresa
            if not self.var_login.get().strip() or not self.var_senha.get():
                return False
        try:
            api.entrar(self.var_login.get().strip(), self.var_senha.get())
            eu = api.eu()
        except ErroApi as e:
            self.rotulo_erro.config(text=str(e))
            return False
        problema = diferenca_de_hora(eu.get("hora"))
        if problema and opcao("hora_ajustar") and ajustar_hora(eu.get("hora")):  # Configurações locais > Geral
            problema = ""
        if problema and opcao("hora_bloquear"):  # como no original: relógio errado não entra
            self.rotulo_erro.config(text=problema + " Acerte o relógio deste computador "
                                    "(ou desligue a verificação em Configurações locais > Geral).")
            api.sair()
            return False
        self.api, self.usuario, self.papel = api, eu["login"], eu["papel"]
        self.permissoes = set(eu.get("permissoes") or [])
        self.vendedor_do_usuario = eu.get("vendedor_id")  # vem escolhido na venda nova
        api.pedir_autorizacao = self._pedir_autorizacao
        try:
            self.prefs = api.preferencias()
        except ErroApi:
            self.prefs = {}
        ler_casas(self.prefs)
        senha_padrao = (self.var_login.get().strip(), self.var_senha.get()) == ("ADM", "12345")
        self.var_senha.set("")
        salvar_config(self.var_servidor.get().strip(), servidor_local=bool(self.modo == "servidor"), ja_entrou=True)
        self.quadro.destroy()
        self._montar_principal()
        if getattr(self, "abrir_ao_entrar", "") == "layouts":  # OpenSAC PrintCraft.exe: vai direto ao editor de layout
            from opensac_terminal.telas.editor_etiqueta import JanelaEditorEtiqueta
            self.after(300, lambda: JanelaEditorEtiqueta(self))
        self._receber_impressoes()
        self._atender_remoto()
        if getattr(self, "abrir_ao_entrar", "") == "layouts":
            self._avisos_ao_entrar(senha_padrao)
        elif eu.get("primeiros_passos"):  # loja nova: dados da empresa, ramo e senha vêm antes de tudo
            self.after(200, lambda: self._primeiros_passos(senha_padrao))
        else:
            self._perguntar_visual(senha_padrao)
        return True

    def _primeiros_passos(self, senha_padrao: bool) -> None:
        try:
            JanelaPrimeirosPassos(self, ao_fechar=lambda trocou: self._perguntar_visual(senha_padrao and not trocou))
        except ErroApi:  # sem rede bem nesta hora: pergunta na próxima entrada
            self._perguntar_visual(senha_padrao)

    def _perguntar_visual(self, senha_padrao: bool) -> None:
        if falta_responder() and getattr(self, "abrir_ao_entrar", "") != "layouts":  # 1ª vez neste computador: a pergunta vem antes dos avisos
            self.after(200, lambda: JanelaEscolhaVisual(self, ao_fechar=lambda: self._avisos_ao_entrar(senha_padrao)))
        else:
            self._avisos_ao_entrar(senha_padrao)

    def _avisos_ao_entrar(self, senha_padrao: bool) -> None:
        self.after(1500, self.lembrar_backup)
        self.after(4000, lambda: vigiar_atualizacao(self))  # o servidor foi atualizado: oferece aqui
        if senha_padrao:  # banco novo: lembra de trocar a senha de fábrica (não obriga, como no original)
            self.after(600, lambda: messagebox.showwarning(
                "Senha padrão", "Você entrou com a senha de fábrica (ADM / 12345).\n"
                "Troque em ⚙ > Alterar minha senha, para ninguém mais entrar com ela.", parent=self))
        self.after(900, lambda: abrir_ao_entrar(self))  # como no original: lembra contas e aniversários ao entrar
        if opcao("dica_iniciar"):
            self.after(2500, self.dica_do_dia)

    def dica_do_dia(self, mostrar=None) -> str:
        """Configurações locais > Geral > "Exibir dica ao iniciar": uma dica da Central de ajuda a cada entrada."""
        dica = dica_aleatoria()
        (mostrar or messagebox.showinfo)("Dica do dia", dica + "\n\n(Para não ver mais: Configurações locais > Geral.)")
        return dica

    def lembrar_backup(self, perguntar=None) -> bool | None:
        """Passou 24 h sem backup: pergunta (só a quem pode fazer). Repete a cada hora enquanto não fizer."""
        if self.copia.url or self.papel != "admin" or not hasattr(self, "api") or not ler_config().get("aviso_backup", True):
            return None  # Configurações locais > Geral: "Exibir aviso de backup desatualizado"
        self.after(3_600_000, self.lembrar_backup)
        try:
            s = self.api.situacao_backup()
        except ErroApi:
            return None
        if not s["pedir"]:
            return False
        quando = f"O último backup foi há {num_txt(s['horas'])} horas." if s["ultimo"] else "Nenhum backup foi feito ainda."
        if not (perguntar or messagebox.askyesno)("Backup", f"{quando}\n\nFazer um backup agora?\n(Pasta{'' if self.neste_servidor() else ' no servidor'}: {s['pasta']})"):
            return False
        return self.fazer_backup()

    def neste_servidor(self) -> bool:
        """Este computador é o que guarda os dados? (instalado como servidor, ou ligado no próprio endereço)"""
        from urllib.parse import urlparse
        if self.copia.url:
            return False
        return self.modo == "servidor" or urlparse(self.api.base_url).hostname in ("127.0.0.1", "localhost", "::1")

    def fazer_backup(self, janela=None) -> bool:
        """No servidor abre o OpenSAC Vault; no terminal, que não tem os dados, pede para o servidor fazer a cópia."""
        return ferramentas_abrir_backup() if self.neste_servidor() else pedir_backup_ao_servidor(self, janela)

    # ---------- janela principal ----------
    def _montar_principal(self):
        try:
            self.configs = self.api.configuracoes()  # só quem pode ver as configurações recebe; os outros ficam sem
        except ErroApi:
            self.configs = {}
        TEMA_AJUDA = {"fundo": COR["fundo"], "card": COR["card"], "texto": COR["texto"], "suave": COR["suave"],
                      "destaque": COR["verde_logo"]}
        menu = tk.Menu(self)
        for nome, itens in [
            ("Cadastro", [
                ("Fabricantes", lambda: self.tela(JanelaClassificacoes, "fabricante")),
                ("Grupos de produtos", lambda: self.tela(JanelaClassificacoes, "grupo")),
                ("Produtos", lambda: self.abrir("produtos")),
                ("Promoções", lambda: self.tela(JanelaPromocoes)),
                ("Tabelas de preço", lambda: self.tela(JanelaTabelasPreco)),
                ("Consultar preços", lambda: self.tela(JanelaConsultaPrecos)),
                ("NCM", lambda: self.codigos("ncm")),
                None,
                ("Países", lambda: self.tela(JanelaClassificacoes, "pais")),
                ("Unidades federativas", lambda: self.codigos("uf")),
                ("Localidades (cidades)", lambda: self.tela(JanelaClassificacoes, "localidade")),
                None,
                ("Profissões", lambda: self.tela(JanelaClassificacoes, "profissao")),
                ("Grupos de pessoas", lambda: self.tela(JanelaClassificacoes, "grupo_pessoa")),
                ("Pessoas (clientes, fornecedores, vendedores…)", lambda: self.tela(JanelaPessoas)),
                ("Lista telefônica", lambda: self.tela(JanelaListaTelefonica)),
                None,
                ("Bancos", lambda: self.codigos("banco")),
                ("Bancário (contas e caixa)", lambda: self.tela(JanelaContasBancarias)),
                ("Cartões e bandeiras", lambda: self.tela(JanelaBandeiras)),
                None,
                ("Maquininhas pela internet", lambda: self.tela(JanelaMaquininhas)),
                ("Cobranças bancárias (boleto)", lambda: self.tela(JanelaCobrancas)),
            ]),
            ("Movimentação", [
                ("Contas a receber", lambda: self.abrir("receber")),
                ("Contas a pagar", lambda: self.abrir("pagar")),
                ("Movimento bancário", lambda: self.tela(JanelaMovimentoBancario)),
                ("Cheques recebidos", lambda: self.tela(JanelaCheques)),
                None,
                ("Orçamento", lambda: self.nova_venda(True)),
                ("Vendas", self.nova_venda),
                ("Compras", lambda: self.tela(JanelaCompras)),
                ("Devolução de produto", lambda: self.tela(JanelaDevolucao)),
                None,
                ("Outras saídas (perdas, consumo e doações)", lambda: self.tela(JanelaBaixas)),
                ("Inventário de estoque", lambda: self.tela(JanelaInventario)),
                ("Conferência de mercadoria", lambda: self.tela(JanelaConferencia)),
                None,
                ("Conciliação de cartões e Pix", lambda: self.tela(JanelaCartoes)),
                None,
                ("Vendas realizadas", lambda: self.tela(JanelaVendas)),
                ("PDV (frente de caixa)", self.abrir_pdv),
                ("Caixa (abertura, sangria, suprimento e fechamento)", self.abrir_caixa_tela),
                ("Contas de um cliente…", self.contas_de_um_cliente),
                ("Listas de pedido (WhatsApp)", lambda: self.tela(JanelaListas)),
                ("Receber boleto…", lambda: DialogoReceberBoleto(self, self).esperar()),
                ("Boletos bancários (consulta)", lambda: self.tela(JanelaBoletos)),
                ("Pagamentos na maquininha", lambda: self.tela(JanelaPagamentosMaquininha)),
            ]),
            ("Relatórios", [
                ("Relatórios gerais…", lambda: self.tela(JanelaRelatorios)),
                None,
                ("Recebimentos por forma de pagamento (mês, semana, dia)", lambda: self.tela(JanelaRelatorios, "recebimentos")),
                ("Vendas no cartão, Pix, crediário… (imprimir várias formas)", lambda: self.tela(JanelaRelatorios, "vendas_por_forma")),
                ("Etiquetas (várias por folha)…", lambda: self.tela(JanelaEtiquetas)),
                ("Contas em atraso", lambda: self.abrir("atrasos")),
            ]),
            ("Ferramentas", [
                ("Configurações locais (este computador)", lambda: self.tela(JanelaConfigLocal)),
                ("Configurações gerais", self.configuracoes),
                ("Backup (cópia de segurança)", self.fazer_backup),
                None,
                ("Usuários e permissões", lambda: self.tela(JanelaUsuarios)),
                ("Alterar minha senha", self.alterar_senha),
                ("Trocar de usuário", self.pedir_troca),
                None,
                ("Consulta SQL (administrador)", self.consulta_sql),
                ("Recibo, promissória, duplicata e carnê", lambda: self.tela(JanelaFormularios)),
                ("Enviar e-mail", self.enviar_email),
                ("Lembretes (contas vencendo e aniversariantes)", lambda: self.tela(JanelaLembretes)),
                None,
                ("OpenSAC Portátil (exportar / importar)", self.vendedor_externo),
                ("Ramo da loja", lambda: self.tela(JanelaRamo)),
                ("Primeiros passos (dados da loja)", lambda: self.tela(JanelaPrimeirosPassos)),
                ("Tecnobyte ao vivo", lambda: self.tela(JanelaTecnobyte)),
                (TITULO_COPIA, lambda: self.tela(JanelaCopia)),
                None,
                ("Calculadora (F12)", lambda: self.tela(JanelaCalculadora)),
                ("Abrir gaveta (Ctrl+Alt+G)", lambda: self.imprimir_bobina(so_gaveta=True)),
                ("Janelas (Ctrl+Alt+J)", lambda: self.tela(JanelaJanelas)),
                ("Solucionador de problemas", self.solucionador),
                ("Suporte técnico (ferramentas, informações, rede)", lambda: self.tela(JanelaSuporte)),
                ("Sair de todos os aparelhos", self.sair_de_todos),
                ("Ajustar geradores de códigos", self.ajustar_geradores),
                ("Atualizar o OpenSAC…", lambda: self.tela(JanelaAtualizar)),
            ]),
            ("Ajuda", [
                ("Central de ajuda (pesquisar)…", lambda: abrir_ajuda(self, TEMA_AJUDA)),
                ("Teclas de atalho", lambda: self.tela(JanelaAtalhos)),
                ("Suporte técnico", lambda: self.tela(JanelaSuporte)),
                ("Sobre o OpenSAC", self.sobre),
            ]),
        ]:
            sub = tk.Menu(menu, tearoff=0)
            for item in itens:  # na ordem do original; os nossos ficam no fim (None = linha separadora)
                sub.add_command(label=item[0], command=item[1]) if item else sub.add_separator()
            menu.add_cascade(label=nome, menu=sub)
        self.config(menu=menu)

        self._sw, self._sh = area_util(self)
        self.geometry(f"{self._sw - 16}x{min(560, self._sh - 40)}+0+0")  # como no original: faixa no topo, largura do monitor
        self._barra_topo()
        self.quadro = ttk.Frame(self, padding=20)
        self.quadro.pack(fill="both", expand=True)
        # tudo fica sobre um "fundo": a imagem escolhida pelo usuário ou a cor do tema
        self.fundo_img = None
        self._icones_menu = []  # as imagens precisam ficar guardadas, senão o Tk apaga
        grande = opcao("menu_botoes") == "grande"  # Configurações locais > Aparência
        mestre_host = self.quadro
        self.rolagem_menu = None
        if self.quadro:  # janela baixa ou botões grandes: rolagem que só aparece quando algo ficaria cortado
            self.rolagem_menu = Rolavel(self.quadro, so_quando_precisa=True)
            self.rolagem_menu.pack(fill="both", expand=True)
            self.rolagem_menu.corpo.configure(padding=0)
            mestre_host = self.rolagem_menu.corpo
        self.host = tk.Label(mestre_host, background=COR["fundo"], borderwidth=0)
        self.host.pack(fill="both", expand=True)
        self.host.bind("<Configure>", self._ajustar_fundo)
        for c in range(6):
            self.host.columnconfigure(c, weight=1, uniform="col")
        self._cabecalho_menu(self.host)
        self.painel_quadro = ttk.Frame(self.host)
        self.painel_quadro.grid(row=1, column=0, columnspan=6, sticky="ew", pady=(0, 10))
        self.atualizar_painel()
        blocos = [
            ("Produtos", "produtos", COR["acento"], lambda: self.abrir("produtos")),
            ("Promoções", "promocoes", COR["ambar"], lambda: self.tela(JanelaPromocoes)),
            ("Pessoas", "pessoas", COR["azul"], lambda: self.tela(JanelaPessoas)),
            ("Vendas", "venda", COR["ambar"], self.nova_venda),
            ("Orçamento", "orcamento", COR["roxo"], lambda: self.nova_venda(True)),
            ("A receber", "receber", COR["acento_escuro"], lambda: self.abrir("receber")),
            ("A pagar", "pagar", COR["rosa"], lambda: self.abrir("pagar")),
            ("Em atraso", "atraso", COR["vermelho"], lambda: self.abrir("atrasos")),
            ("Devolução", "devolucao", COR["ciano"], lambda: self.tela(JanelaDevolucao)),
            ("Compras", "compras", COR["ambar"], lambda: self.tela(JanelaCompras)),
            ("Movimento bancário", "movimento_bancario", COR["azul"], lambda: self.tela(JanelaMovimentoBancario)),
            ("Consultar preços", "consultar_precos", COR["ciano"], lambda: self.tela(JanelaConsultaPrecos)),
            ("Listas", "listas", COR["acento"], lambda: self.tela(JanelaListas)),
            ("Telefones", "telefones", COR["rosa"], lambda: self.tela(JanelaListaTelefonica)),
            ("Manual do usuário", "manual", COR["roxo"], lambda: abrir_ajuda(self, TEMA_AJUDA)),
        ]
        if not opcao("menu_manual"):  # Configurações locais > Geral: ícone do manual na janela principal
            blocos = [b for b in blocos if b[1] != "manual"]
        self._blocos_menu, self._grande_menu, self._tam_icone = blocos, grande, None
        self._cartoes_menu = []
        self.grade_menu = tk.Frame(self.host, background=COR["fundo"])
        self.grade_menu.grid(row=2, column=0, columnspan=6, sticky="ew")
        self._montar_cartoes(*self._layout_que_cabe(altura_livre=10_000))  # na abertura: uma fileira, se couber

        barra = tk.Frame(self, background=COR["fundo_escuro"], padx=12, pady=7)
        barra.pack(fill="x", side="bottom")
        tk.Label(barra, text=f"{self.usuario} ({self.papel})", background=COR["fundo_escuro"], foreground="white").pack(side="left")
        tk.Label(barra, text=self._texto_ultimo_backup(), background=COR["fundo_escuro"],
                 foreground=COR["cinza_logo"]).pack(side="left", padx=24)
        tk.Label(barra, text="OpenSAC", background=COR["fundo_escuro"], foreground=COR["destaque"],
                 font=(self.familia, 10, "bold")).pack(side="right")
        self._barra_baixo = barra
        self._ajustar_altura_menu()
        self.quadro.bind("<Configure>", lambda _e: self._reajustar_menu(), add="+")

    def _ajustar_altura_menu(self):
        """Altura só do que os cartões precisam: a janela fica uma faixa no topo, sem sobrar nem cortar."""
        self.update_idletasks()
        topo = sum(w.winfo_reqheight() for w in self.winfo_children()
                   if isinstance(w, tk.Frame) and w.cget("background") == COR["fundo_escuro"])
        precisa = topo + 40 + 26 + self.host.grid_bbox(0, 0, 5, 1)[3] + self.grade_menu.winfo_reqheight()
        self.geometry(f"{self._sw - 16}x{min(precisa, self._sh - 40)}+0+0")

    def _barra_topo(self):
        """Faixa escura no topo: logotipo à esquerda; usuário, computador, data/hora e conexão à direita."""
        import platform
        topo = tk.Frame(self, background=COR["fundo_escuro"], padx=14, pady=8)
        topo.pack(fill="x", side="top")
        try:
            self._logo_topo = tk.PhotoImage(file=str(Path(__file__).parent / "assets" / "logo_transp.png")).subsample(5)
            tk.Label(topo, image=self._logo_topo, background=COR["fundo_escuro"]).pack(side="left")
        except tk.TclError:
            tk.Label(topo, text="OpenSAC", background=COR["fundo_escuro"], foreground="white",
                     font=(self.familia, 14, "bold")).pack(side="left")
        self.rotulo_conexao = tk.Label(topo, text="", background=COR["fundo_escuro"], font=(self.familia, 10, "bold"))
        self.rotulo_conexao.pack(side="right")
        self.rotulo_topo = tk.Label(topo, text="", background=COR["fundo_escuro"], foreground="#e6edf3")
        self.rotulo_topo.pack(side="right", padx=(0, 14))
        self._computador = platform.node() or "este computador"
        self._online = True
        self._atualizar_topo()
        self._tique_relogio()
        self.after(60_000, self._verificar_conexao)

    def _tique_relogio(self) -> None:
        """Relógio com segundos no topo: troca só o texto, uma vez por segundo (leve até em PC fraco)."""
        if not getattr(self, "rotulo_topo", None) or not self.rotulo_topo.winfo_exists():
            return
        from datetime import datetime
        agora = datetime.now()
        self.rotulo_topo.config(text=f"{self.usuario}  |  {self._computador}  |  {agora:%d/%m/%Y %H:%M:%S}")
        self.after(1000 - agora.microsecond // 1000, self._tique_relogio)  # acerta no começo do próximo segundo

    def _atualizar_topo(self) -> None:
        """Relógio e conexão. Para sozinho quando a tela inicial é desmontada."""
        if not getattr(self, "rotulo_topo", None) or not self.rotulo_topo.winfo_exists():
            return
        from datetime import datetime
        self.rotulo_topo.config(text=f"{self.usuario}  |  {self._computador}  |  {datetime.now():%d/%m/%Y %H:%M:%S}")
        if self.copia.url:
            n = self.copia.esperando()
            self.rotulo_conexao.config(text=f"● Última cópia: {self.copia.de}" + (f"  ({n} para entrar no servidor)" if n else ""), foreground=COR["ambar"])
            return
        self.rotulo_conexao.config(text="● Conectado" if self._online else "● Sem conexão com o servidor",
                                   foreground=COR["destaque"] if self._online else "#f87171")

    def _verificar_conexao(self) -> None:
        """Pergunta ao servidor numa linha separada (a tela não trava se a rede cair) e mostra o resultado."""
        if not getattr(self, "rotulo_topo", None) or not self.rotulo_topo.winfo_exists() or self.api is None:
            return
        import threading
        api = self.api

        def perguntar():
            if self.copia.url:
                self._online = self.copia.servidor_ligado()
                return
            try:
                api.eu()
                self._online = True
            except Exception:  # noqa: BLE001 - qualquer falha de rede conta como "sem conexão"
                self._online = False
                self._servidor_fora = self.copia.pronta and not self.copia.servidor_ligado()  # (sessão vencida não é servidor desligado)
        threading.Thread(target=perguntar, daemon=True).start()
        self.after(5_000, self._olhar_servidor)
        self.after(60_000, self._verificar_conexao)

    def _olhar_servidor(self) -> None:
        self._atualizar_topo()
        if bool(self.copia.url) != self._online:  # no servidor e ligado, ou na cópia e desligado: tudo como estava
            self._perguntando_copia = False
        elif self._online:
            self._servidor_voltou()
        else:
            self._servidor_caiu()

    def _texto_ultimo_backup(self) -> str:
        """“Último backup: …” na barra de baixo (só quem cuida do backup consegue ver; os outros não veem nada)."""
        from datetime import datetime
        try:
            ultimo = self.api.situacao_backup().get("ultimo")
        except ErroApi:
            return ""
        if not ultimo:
            return "Último backup: nunca"
        quando = datetime.fromisoformat(ultimo)
        dia = "hoje" if quando.date() == date.today() else quando.strftime("%d/%m/%Y")
        return f"Último backup: {dia} às {quando:%H:%M}"

    def _cabecalho_menu(self, host):
        """Esquerda: trocar de usuário, nome e engrenagem. Direita: nome e logo da empresa."""
        sobre_imagem = _fundo_ativo()  # com imagem de fundo, o cabeçalho vira um cartão para continuar legível
        fb = COR["card"] if sobre_imagem else COR["fundo"]
        estilo, folga = ("Card.TFrame", (10, 6)) if sobre_imagem else ("TFrame", 0)
        esq = ttk.Frame(host, style=estilo, padding=folga)
        esq.grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 12))
        try:
            img = tk.PhotoImage(file=str(Path(__file__).parent / "assets" / "icones" / "menu" / "trocar_usuario_32.png"))
            self._icones_menu.append(img)
            botao = tk.Label(esq, image=img, background=fb, cursor="hand2")
        except tk.TclError:
            botao = tk.Label(esq, text="⇄", background=fb, cursor="hand2")
        botao.grid(row=0, column=0, rowspan=2, padx=(0, 8))
        botao.bind("<Button-1>", lambda _e: self.pedir_troca())
        ttk.Label(esq, text=f"Olá, {self.usuario}", style="Titulo.TLabel", background=fb).grid(row=0, column=1, sticky="w")
        ttk.Label(esq, text="O que você quer fazer?", style="Suave.TLabel", background=fb).grid(row=1, column=1, sticky="w")
        menu = tk.Menu(self, tearoff=0)
        for rotulo, cmd in (("Configurações gerais", self.configuracoes), ("Solucionador de problemas", self.solucionador),
                            ("Alterar minha senha", self.alterar_senha), ("Sair de todos os aparelhos", self.sair_de_todos),
                            ("Central de ajuda", lambda: abrir_ajuda(self)), ("Trocar de usuário", self.pedir_troca)):
            menu.add_command(label=rotulo, command=cmd)
        engrenagem = ttk.Button(esq, text="⚙", style="Barra.TButton", width=3,
                                command=lambda: menu.tk_popup(engrenagem.winfo_rootx(), engrenagem.winfo_rooty() + engrenagem.winfo_height()))
        engrenagem.grid(row=0, column=2, rowspan=2, padx=(12, 0))
        self.botao_engrenagem = engrenagem
        # empresa à direita
        dir_ = ttk.Frame(host, style=estilo, padding=folga)
        dir_.grid(row=0, column=3, columnspan=3, sticky="e", pady=(0, 12))
        self.logo_menu = None
        try:
            png = self.api.logo_da_empresa()
            if png:
                import base64
                self.logo_menu = tk.PhotoImage(data=base64.b64encode(png))
                while self.logo_menu.height() > 56:  # cabe na faixa do topo
                    self.logo_menu = self.logo_menu.subsample(2)
        except (ErroApi, tk.TclError):
            self.logo_menu = None
        self.rotulo_empresa = ttk.Label(dir_, style="Titulo.TLabel", background=fb)
        self.rotulo_empresa.grid(row=0, column=0, padx=(0, 10))
        self.mostrar_empresa()
        if self.logo_menu is not None:
            tk.Label(dir_, image=self.logo_menu, background=fb).grid(row=0, column=1)

    def mostrar_empresa(self) -> None:
        if getattr(self, "rotulo_empresa", None) is not None and self.rotulo_empresa.winfo_exists():
            self.rotulo_empresa.config(text=(self.prefs or {}).get("empresa_nome") or "OpenSAC")

    def _ajustar_fundo(self, _e=None):
        """Imagem de fundo escolhida pelo usuário, ajustada ao tamanho da janela (se houver e se o Pillow existir)."""
        if not _fundo_ativo():
            return
        largura, altura = self.host.winfo_width(), self.host.winfo_height()
        if largura < 50 or altura < 50 or getattr(self, "_fundo_tam", None) == (largura, altura):
            return
        self._fundo_tam = (largura, altura)
        try:
            from opensac_terminal import imagens
            self.fundo_img = imagens.fundo_ajustado(ARQ_FUNDO_MENU, largura, altura)
            self.host.configure(image=self.fundo_img)
        except Exception:  # noqa: BLE001 - fundo é enfeite: qualquer problema deixa a cor lisa
            self.host.configure(image="")

    ICONES_PNG = {"pessoas": "clientes", "produtos": "produtos", "clientes": "clientes", "fornecedores": "fornecedores", "venda": "vendas",
                  "orcamento": "orcamentos", "receber": "contas_receber", "pagar": "contas_pagar", "devolucao": "devolucao",
                  "listas": "listas", "atraso": "em_atraso", "compras": "compras", "manual": "manual",
                  "movimento_bancario": "movimento_bancario", "consultar_precos": "consultar_precos", "telefones": "telefones",
                  "promocoes": "promocoes"}

    def _mover_no_menu(self, indice: int, passo: int):
        """Setas no menu inicial: anda pelos cartões (↑/↓ pulam uma fileira)."""
        destino = indice + passo
        if 0 <= destino < len(self._cartoes_menu):
            self._cartoes_menu[destino].focus_set()
        return "break"

    TAMANHOS_ICONE = (40, 48, 56, 64)            # normal: o maior que couber (como no original, tudo dentro da janela)
    TAMANHOS_ICONE_GRANDE = (48, 56, 64, 72, 100)  # Aparência > botões grandes

    def _layout_que_cabe(self, altura_livre: int | None = None) -> tuple[int, int]:
        """(tamanho do ícone, colunas): o maior ícone com que todas as fileiras cabem na janela."""
        tamanhos = self.TAMANHOS_ICONE_GRANDE if self._grande_menu else self.TAMANHOS_ICONE
        self.update_idletasks()
        largura, altura = self.quadro.winfo_width(), self.quadro.winfo_height()
        if largura < 50:  # ainda não desenhou: usa o tamanho de abertura
            largura, altura = self.winfo_width() - 40, self.winfo_height() - 130
        livre = altura_livre if altura_livre is not None else altura - 40 - self.host.grid_bbox(0, 0, 5, 1)[3]
        n = len(self._blocos_menu)
        topo = tamanhos[:3] if altura_livre is not None else tamanhos  # abrindo: ícones médios, numa fileira só
        for t in reversed(topo):
            colunas = max(1, min(n, largura // max(t + 46, self._largura_nome())))
            if -(-n // colunas) * (t + 74) <= livre and (altura_livre is None or colunas == n or t == topo[0]):
                return t, colunas
        t = tamanhos[0]
        return t, max(1, min(n, largura // max(t + 46, self._largura_nome())))

    def _largura_nome(self) -> int:
        """Largura do cartão para o nome mais comprido caber sem cortar (ex.: "Orçamento", "Devolução")."""
        from tkinter import font as tkfont
        f = tkfont.nametofont("TkDefaultFont")
        maior = max(f.measure(p) for b in self._blocos_menu for p in b[0].split())
        return maior + 22

    def _tamanho_que_cabe(self) -> int:
        return self._layout_que_cabe()[0]

    def _reajustar_menu(self):
        """Ao mudar o tamanho da janela, troca o tamanho dos ícones (só quando muda de faixa: leve no PC fraco)."""
        if getattr(self, "_reajuste", None):
            self.after_cancel(self._reajuste)
        def fazer():
            self._reajuste = None
            t, colunas = self._layout_que_cabe()
            if t != self._tam_icone or -(-len(self._blocos_menu) // colunas) != self._fileiras:
                self._montar_cartoes(t, colunas)
        self._reajuste = self.after(200, fazer)

    def _montar_cartoes(self, tamanho: int, colunas: int = 6):
        for c in self._cartoes_menu:
            c.destroy()
        colunas = -(-len(self._blocos_menu) // -(-len(self._blocos_menu) // colunas))  # fileiras iguais: nada sozinho embaixo
        self._cartoes_menu, self._tam_icone, self._colunas = [], tamanho, colunas
        self._fileiras = -(-len(self._blocos_menu) // colunas)
        for c in range(16):
            self.grade_menu.columnconfigure(c, weight=1 if c < colunas else 0, uniform="col" if c < colunas else "")
        folga = max(6, tamanho // 6)
        for n, (rotulo, glifo, cor, cmd) in enumerate(self._blocos_menu):
            cartao = ttk.Frame(self.grade_menu, style="Card.TFrame", padding=(2, folga))
            cartao.grid(row=n // colunas, column=n % colunas, padx=2 if colunas > 8 else 6, pady=4, sticky="nsew")
            icone = self._icone_do_menu(cartao, cor, glifo, tamanho)
            icone.pack()
            texto = ttk.Label(cartao, text=rotulo, style="Card.TLabel", justify="center", wraplength=120 if tamanho > 72 else 84,
                              font=(self.familia, 11, "bold") if tamanho > 72 else None)
            texto.pack(pady=(6, 0))
            for w in (cartao, icone, texto):
                w.bind("<Button-1>", lambda _e, c=cmd: c())
                w.configure(cursor="hand2")
            # teclado: Tab/Shift+Tab e as setas passam pelos cartões (borda verde no escolhido); Enter ou espaço abre
            cartao.configure(takefocus=1)
            cartao.bind("<FocusIn>", lambda _e, c=cartao: c.state(["focus"]))
            cartao.bind("<FocusOut>", lambda _e, c=cartao: c.state(["!focus"]))
            for tecla in ("<Return>", "<KP_Enter>", "<space>"):
                cartao.bind(tecla, lambda _e, c=cmd: (c(), "break")[1])
            self._cartoes_menu.append(cartao)
            cartao.bind("<Right>", lambda _e, i=n: self._mover_no_menu(i, 1))
            cartao.bind("<Left>", lambda _e, i=n: self._mover_no_menu(i, -1))
            cartao.bind("<Down>", lambda _e, i=n: self._mover_no_menu(i, self._colunas))
            cartao.bind("<Up>", lambda _e, i=n: self._mover_no_menu(i, -self._colunas))

    def _icone_do_menu(self, mestre, cor, glifo, tamanho: int = 72):
        """Ícone desenhado por nós (PNG de 40 a 100 px já prontos: nada é redimensionado na hora); sem o arquivo, o desenhado em código."""
        nome = self.ICONES_PNG.get(glifo)
        arq = Path(__file__).parent / "assets" / "icones" / "menu" / f"{nome}_{tamanho}.png"
        if nome and arq.exists():
            try:
                img = tk.PhotoImage(file=str(arq))
                self._icones_menu.append(img)
                return tk.Label(mestre, image=img, background=COR["card"])
            except tk.TclError:
                pass
        return Icone(mestre, cor, glifo)

    def atualizar_painel(self) -> list[tuple[str, str]]:
        """Resumo do dia na tela inicial. Quem não pode ver vendas simplesmente não vê o painel."""
        for w in self.painel_quadro.winfo_children():
            w.destroy()
        try:
            p = self.api.painel()
        except ErroApi:
            return []
        cartoes = [
            ("Vendas hoje", f"{p['vendas_hoje']['quantidade']} · {brl(p['vendas_hoje']['total'])}", COR["acento"]),
            ("A receber hoje", f"{p['receber_hoje']['quantidade']} · {brl(p['receber_hoje']['valor'])}", COR["azul"]),
            ("Em atraso", f"{p['receber_atrasado']['quantidade']} · {brl(p['receber_atrasado']['valor'])}",
             COR["vermelho"] if p["receber_atrasado"]["quantidade"] else COR["suave"]),
            ("A pagar hoje", f"{p['pagar_hoje']['quantidade']} · {brl(p['pagar_hoje']['valor'])}", COR["ambar"]),
            ("Estoque baixo", f"{len(p['estoque_baixo'])} produto(s)",
             COR["vermelho"] if p["estoque_baixo"] else COR["suave"]),
        ]
        for n, (rotulo, valor, cor) in enumerate(cartoes):
            c = ttk.Frame(self.painel_quadro, style="Card.TFrame", padding=(10, 8))
            c.grid(row=0, column=n, padx=4, sticky="nsew")
            ttk.Label(c, text=rotulo, style="CardSuave.TLabel").pack(anchor="w")
            ttk.Label(c, text=valor, style="Card.TLabel", foreground=cor, font=(self.familia, 12, "bold")).pack(anchor="w")
            self.painel_quadro.columnconfigure(n, weight=1, uniform="p")
        return [(r, v) for r, v, _c in cartoes]

    def configuracoes(self):
        JanelaConfiguracoes(self)

    # ---------- ações ----------
    def preferencia(self, chave: str, padrao: str = "1") -> bool:
        return getattr(self, "prefs", {}).get(chave, padrao) == "1"

    def enviar_email(self, destinatarios=None, assunto: str = "", texto: str = "", anexos=None):
        from opensac_terminal.telas.email import JanelaEmail
        return JanelaEmail(self, destinatarios, assunto, texto, anexos)

    def _pedir_autorizacao(self, motivo: str):
        """Janela “Autorização requerida” (como no original): quem tem a permissão digita login e senha
        e libera só esta operação. Devolve (login, senha) ou None."""
        import threading
        if threading.current_thread() is not threading.main_thread():
            return None  # chamadas em segundo plano não abrem janela
        from opensac_terminal.telas.contas import DialogoAutorizacao
        pai = self.focus_get().winfo_toplevel() if self.focus_get() else self
        return DialogoAutorizacao(pai, motivo).esperar()

    def _sem_descricao(self, prefixo: str) -> bool:
        """Configurações locais > Orçamentos: pergunta se o orçamento sai com a descrição dos itens, como no original."""
        return prefixo == "orc" and bool(opcao("orc_sem_descricao")) and not messagebox.askyesno(
            "Orçamento", "Imprimir a descrição dos itens?")

    def imprimir_venda(self, venda_id: int, papel: str = "", prefixo: str = "ven") -> str | None:
        from opensac_terminal.opcoes_locais import opcoes_bobina
        try:  # Configurações gerais > Crediário: verifica a situação do cliente ao imprimir (só avisa)
            aviso = self.api.aviso_situacao(venda_id)
        except ErroApi:
            aviso = ""
        if aviso:
            messagebox.showwarning("Aviso sobre o cliente", aviso)
        sem_descricao = self._sem_descricao(prefixo)
        if not papel and not sem_descricao and opcoes_bobina()["ativo"]:  # Configurações locais > Bobina: direto na térmica, sem PDF
            return "bobina" if self.imprimir_bobina(venda_id) else None
        caminho = self.salvar_pdf(venda_id, abrir=False, papel=papel, prefixo=prefixo, sem_descricao=sem_descricao)
        if caminho:
            try:
                imprimir_arquivo(caminho)
            except OSError as e:  # sem impressora configurada, por exemplo
                messagebox.showwarning("Imprimir", f"Não foi possível imprimir: {e}\nO pedido ficou salvo em {caminho}")
        return caminho

    def imprimir_bobina(self, venda_id: int | None = None, so_gaveta: bool = False) -> bool:
        """Cupom da venda (ou só o pulso da gaveta) na impressora de bobina deste computador."""
        import subprocess

        from opensac_terminal import bobina
        from opensac_terminal.opcoes_locais import opcoes_bobina
        cfg = opcoes_bobina()
        try:
            if so_gaveta:
                dados = bobina.so_gaveta()
            else:
                linhas = self.api.cupom_bobina(venda_id, cfg["colunas"])
                dados = bobina.montar(linhas, acentos=cfg["acentos"], avanco=cfg["avanco"], cortar=cfg["cortar"], gaveta=cfg["gaveta"],
                                     vias=cfg["vias"], inicio=cfg["inicio"], copias=cfg["copias"], fim=cfg["fim"])
            bobina.enviar(dados, cfg["porta"], cfg["velocidade"])
        except ErroApi as e:
            messagebox.showerror("Bobina", str(e))
            return False
        except (OSError, ValueError, subprocess.SubprocessError) as e:
            messagebox.showwarning("Bobina", f"Não foi possível imprimir na bobina: {e}\n"
                                   "Confira Ferramentas > Configurações locais > Bobina.")
            return False
        return True

    def salvar_pdf(self, venda_id: int, destino: str | None = None, abrir: bool = True, papel: str = "",
                   prefixo: str = "ven", sem_valores: bool = False, sem_descricao: bool | None = None) -> str | None:
        from opensac_terminal.opcoes_locais import opcoes_pedido
        if sem_descricao is None:
            sem_descricao = self._sem_descricao(prefixo)
        try:
            opcoes = {**(opcoes_pedido(prefixo) or {}), **({"sem_valores": "1"} if sem_valores else {}),
                      **({"sem_descricao": "1"} if sem_descricao else {})}
            dados = self.api.pdf_venda(venda_id, papel, opcoes)
        except ErroApi as e:
            messagebox.showerror("Pedido em PDF", str(e))
            return None
        destino = destino or os.path.join(tempfile.gettempdir(), f"opensac-pedido-{venda_id}.pdf")
        Path(destino).write_bytes(dados)
        if abrir:
            abrir_arquivo(destino)
        return destino

    def desfazer_venda(self, venda_id: int) -> bool:
        try:
            self.api.estornar_venda(venda_id)
        except ErroApi as e:
            messagebox.showerror("Desfazer venda", str(e))
            return False
        return True

    def venda_concluida(self, resp: dict, orcamento: bool = False, vendedor_id: int | None = None, produto_ids=()):
        """Depois de concluir: fica na venda concluída, como no original; por opção, imprime sozinho e já abre a próxima venda."""
        if not orcamento:
            self.perguntar_reposicao(produto_ids)
        if not orcamento and self.preferencia("venda_imprimir_ao_concluir", "0"):
            self.imprimir_venda(resp["id"])
        if self.preferencia("venda_nova_apos_concluir", "0"):
            return JanelaVenda(self, orcamento, vendedor_id=vendedor_id, anterior=resp)
        janela = JanelaVenda(self, orcamento, vendedor_id=vendedor_id)
        janela.mostrar_venda(resp["id"])
        return janela

    def perguntar_reposicao(self, produto_ids, parent=None) -> list[dict]:
        """Produtos marcados "Avisar para repor" que zeraram ou chegaram no estoque mínimo nesta venda: pergunta se
        vão para a lista de pedido do fornecedor (uma lista aberta por fornecedor, que vai juntando os itens)."""
        try:
            repor = self.api.produtos_para_repor(produto_ids) if produto_ids else []
        except ErroApi:
            return []
        if not repor:
            return []
        linhas = []
        for r in repor[:15]:
            estoque = f"{num_txt(r['estoque'])}".replace(".", ",")
            minimo = f", mínimo {num_txt(r['estoque_minimo'])}".replace(".", ",") if r["estoque_minimo"] else ""
            linhas.append(f"• {r['descricao']} (estoque {estoque}{minimo}) → {r['fornecedor'] or 'sem fornecedor'}")
        if len(repor) > 15:
            linhas.append(f"… e mais {len(repor) - 15}")
        if not messagebox.askyesno("Repor estoque", "Estes produtos zeraram ou chegaram no estoque mínimo:\n\n"
                                   + "\n".join(linhas) + "\n\nPôr na lista de pedido do fornecedor?", parent=parent or self):
            return []
        try:
            feitos = self.api.por_na_lista([{"produto_id": r["produto_id"], "quantidade": r["quantidade"]} for r in repor])
        except ErroApi as e:
            messagebox.showerror("Repor estoque", str(e), parent=parent or self)
            return []
        listas = {}
        for f in feitos:
            listas.setdefault((f["lista"], f["nova"]), 0)
            listas[(f["lista"], f["nova"])] += 1
        messagebox.showinfo("Repor estoque", "Na lista de pedido:\n" + "\n".join(
            f"• {nome}: {n} item(ns){' (lista nova)' if nova else ''}" for (nome, nova), n in listas.items())
            + "\n\nVeja em Movimentação > Listas de pedido.", parent=parent or self)
        return feitos

    def perguntar(self, titulo: str, pergunta: str) -> str | None:
        from tkinter import simpledialog
        return simpledialog.askstring(titulo, pergunta, parent=self)

    def abrir(self, chave: str):
        if chave in REGISTROS:
            return self.tela(JanelaRegistro, chave)
        if chave in ("receber", "pagar"):
            from opensac_terminal.telas.contas import JanelaContas
            return self.tela(JanelaContas, chave)
        return self.tela(JanelaTabela, chave)

    def _tela_aberta(self, classe, *args):
        """A janela dessa tela que já está aberta, trazida para a frente (ou None)."""
        if opcao("janelas_repetidas"):
            return None
        janela = self.__dict__.setdefault("_telas_abertas", {}).get((classe, args))
        if (janela is None or not janela.winfo_exists()) and classe.__name__ in ("JanelaVenda", "JanelaPDV"):
            # Vendas ↔ PDV e “próxima venda” abrem a janela por conta própria: conta como a mesma tela
            janela = next((w for w in self.winfo_children() if type(w) is classe and bool(getattr(w, "orcamento", False)) == bool(args)), None)
        if janela is None or not janela.winfo_exists():
            return None
        if janela.state() in ("iconic", "withdrawn"):
            janela.deiconify()
        janela.lift()
        janela.focus_lastfor().focus_set()
        return janela

    def tela(self, classe, *args):
        """Como no original: cada tela abre uma vez só; pedir de novo traz a que já está aberta, do jeito que foi deixada."""
        janela = self._tela_aberta(classe, *args)
        if janela is None:
            janela = classe(self, *args)
            self.__dict__.setdefault("_telas_abertas", {})[(classe, args)] = janela
        return janela

    def abrir_pdv(self):
        from opensac_terminal.telas.pdv import JanelaPDV
        return self.tela(JanelaPDV)

    def abrir_caixa_tela(self):
        from opensac_terminal.telas.caixa import JanelaCaixa
        return self.tela(JanelaCaixa)

    def contas_de_um_cliente(self):
        """Procura o cliente e abre as contas dele."""
        from opensac_terminal.telas.contas import abrir_contas_da_parte
        from opensac_terminal.telas.localizar import JanelaLocalizarPessoa
        j = JanelaLocalizarPessoa(self, "cliente")
        self.wait_window(j)
        return abrir_contas_da_parte(self, "receber", j.escolhido["id"], j.escolhido["nome"]) if j.escolhido else None

    def nova_venda(self, orcamento: bool = False):
        """Vendas: com vendas não concluídas, mostra a lista para escolher; sem nenhuma, abre em branco."""
        if orcamento:
            self.tela(JanelaVenda, True)
            return
        if self._tela_aberta(JanelaVenda):
            return
        try:  # Configurações locais > Vendas: "Exibir vendas não concluídas" ao abrir
            pendentes = [v for v in self.api.vendas(abertas=True) if v["situacao"] == "não concluída"] if opcao("ven_nao_concluidas") else []
        except ErroApi:
            pendentes = []
        escolha = None
        if pendentes:
            sel = JanelaPendentes(self, pendentes)
            self.wait_window(sel)
            if sel.escolha is False:
                return
            escolha = sel.escolha
        janela = self.tela(JanelaVenda)
        if escolha:
            janela.retomar(escolha)

    def alterar_senha(self):
        from tkinter import simpledialog
        atual = simpledialog.askstring("Alterar senha", "Senha atual:", show="•", parent=self)
        if not atual:
            return
        nova = simpledialog.askstring("Alterar senha", "Nova senha (mínimo 10 caracteres):", show="•", parent=self)
        if not nova:
            return
        try:
            self.api.trocar_senha(atual, nova)
        except ErroApi as e:
            messagebox.showerror("Alterar senha", str(e))
            return
        messagebox.showinfo("Alterar senha", "Senha alterada. Entre de novo com a nova senha.")
        self.trocar_usuario(avisar=False)

    def trocar_usuario(self, avisar: bool = True):
        if self.api:
            self.api.sair()
        self.api = None
        for filho in self.winfo_children():
            filho.destroy()
        self.config(menu=tk.Menu(self))
        self.copia.fechar()  # estava na última cópia: a entrada procura o servidor primeiro
        self._perguntando_copia = False
        self._montar_login()

    def sair_de_todos(self):
        if not messagebox.askyesno("Sair de todos os aparelhos",
                                   "Você será desconectado em todos os aparelhos, inclusive neste. Continuar?"):
            return
        try:
            self.api.sair_de_todos()
        except ErroApi as e:
            messagebox.showerror("Sair de todos os aparelhos", str(e))
            return
        self.trocar_usuario()

    def sobre(self):
        from opensac_core.atualizacao import versao_em_uso
        messagebox.showinfo("OpenSAC", f"OpenSAC Terminal {versao_em_uso()}\nSistema de gestão leve e aberto.")

    @staticmethod
    def _ponto_virgula(evento):
        evento.widget.insert("insert", ",")
        return "break"

    def _telas_deixam_sair(self) -> bool:
        """Sair do programa com cadastro, compra ou lista pela metade pergunta antes, como ao fechar a própria tela."""
        for janela in self.winfo_children():
            pode = getattr(janela, "sair_da_edicao", None) or getattr(janela, "pode_sair", None)
            if pode and janela.winfo_exists() and not pode():
                return False
        return True

    def pedir_troca(self) -> None:
        if self._telas_deixam_sair():
            self.trocar_usuario()

    def sair(self):
        if self.api and not self._telas_deixam_sair():
            return
        if self.api and not self.copia.url and (getattr(self, "configs", None) or {}).get("backup_sugerir_ao_sair") == "1":
            if messagebox.askyesno("Backup", "Quer fazer uma cópia de segurança (backup) antes de sair?\n"
                                   + ("O programa de backup vai abrir." if self.neste_servidor() else "O servidor faz a cópia agora.")):
                self.fazer_backup()
        if getattr(self, "recebedor", None):
            self.recebedor.parar.set()
        if self.api:
            self.api.sair()
        self.copia.parar.set()
        self.copia.fechar()
        self.destroy()


def _programa_separado(app, qual: str) -> None:
    """OpenSAC PrintCraft.exe e OpenSAC Fix.exe: o mesmo programa, com nome, ícone e tela inicial próprios."""
    titulo, icone = {"layouts": ("OpenSAC PrintCraft", "printcraft"), "solucionador": ("OpenSAC Fix", "fix")}[qual]
    app.title(titulo)
    try:
        app.icone_programa = tk.PhotoImage(file=str(Path(__file__).parent / "assets" / "icones" / "programas" / f"{icone}.png"))
        app.iconphoto(True, app.icone_programa)
    except tk.TclError:
        pass
    if qual == "layouts":
        app.abrir_ao_entrar = "layouts"
    else:  # o Fix funciona sem entrar (conexão, recuperar admin, suporte, manual); entrando, confere também o banco
        app.withdraw()  # só o solucionador aparece (sem a tela de entrada por trás); fechá-lo encerra o Fix

        def abrir_fix():
            janela = JanelaSolucionador(app, endereco=app._endereco())
            janela.protocol("WM_DELETE_WINDOW", app.destroy)
        app.after(50, abrir_fix)


def main(argv: list[str] | None = None) -> None:
    import argparse
    p = argparse.ArgumentParser(prog="opensac_terminal")
    p.add_argument("--modo", choices=("servidor", "terminal"),
                   help="tipo da instalação neste computador (o instalador define; fica guardado)")
    p.add_argument("--abrir", choices=("layouts", "solucionador"),
                   help="OpenSAC PrintCraft.exe: editor de layout depois de entrar; OpenSAC Fix.exe: solucionador já na abertura")
    args = p.parse_args(argv)
    if args.modo:
        salvar_config(modo=args.modo)
    from opensac_terminal.opcoes_locais import aplicar_proxy
    cfg = ler_config()
    aplicar_proxy(cfg, cfg.get("servidor", ""))  # Configurações locais > Internet (o servidor da loja fica fora do proxy)
    app = App()
    if args.abrir:
        _programa_separado(app, args.abrir)
    app.protocol("WM_DELETE_WINDOW", app.sair)
    app.mainloop()
    if app.copia.ativa and app.modo != "servidor":  # a janela já fechou: leva a última venda para a cópia antes de encerrar
        import contextlib
        with contextlib.suppress(Exception):
            if app.copia.servidor_ligado():
                app.copia.atualizar()


if __name__ == "__main__":
    main()
