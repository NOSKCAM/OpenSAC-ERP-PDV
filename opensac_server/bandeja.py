"""Ícone do servidor na área de notificação do Windows (a "bandeja", perto do relógio).

O servidor (OpenSAC Core) não tem janela. Com a opção ligada (configuração servidor_bandeja, desligada de fábrica), aparece
um ícone que mostra se ele está ligado e quando leu o Tecnobyte, e que abre o OpenSAC. Assim o programa pode ficar fechado e
a leitura continua. Só usa o que já vem no Windows (Shell_NotifyIcon); nos outros sistemas não faz nada."""
from __future__ import annotations

import os
import subprocess
import sys
import threading
from pathlib import Path

from opensac_core import configuracao, tecnobyte
from opensac_core.db import conectar

A_CADA_MS = 5000   # confere a opção e atualiza o texto do ícone
ABRIR, LER, DESLIGAR = 1, 2, 3


def situacao(banco: str) -> dict:
    """{mostrar, tecnobyte, textos}: o que o ícone diz agora."""
    con = conectar(banco)
    try:
        mostrar, op = configuracao.obter(con, "servidor_bandeja") == "1", tecnobyte.opcoes(con)
    finally:
        con.close()
    textos = ["OpenSAC: servidor ligado"]
    if op["ativo"]:
        s = tecnobyte.situacao(banco)
        quando = s.get("atualizado_em") or ""
        lido = f"lido em {quando[8:10]}/{quando[5:7]} às {quando[11:16]}" if quando else "preparando a primeira cópia"
        textos.append("Tecnobyte: sem ligação" + (f" ({lido})" if quando else "") if s.get("erro") else f"Tecnobyte: {lido}")
    return {"mostrar": mostrar, "tecnobyte": op["ativo"], "textos": textos}


def comando_abrir() -> list[str]:
    """Abre a tela do OpenSAC. Pelo Explorer: se o servidor foi ligado pelo instalador (administrador), a tela não herda isso."""
    if getattr(sys, "frozen", False):
        return ["explorer.exe", str(Path(sys.executable).with_name("OpenSAC.exe"))]
    return [sys.executable, "-m", "opensac_terminal"]


def ligar(banco: str, ler, desligar) -> threading.Thread | None:
    """ler(): lê o Tecnobyte agora; desligar(): encerra o servidor. Um erro no ícone nunca derruba o servidor."""
    if os.name != "nt":
        return None

    def rodar():
        try:
            Icone(banco, ler, desligar).rodar()
        except Exception as e:  # noqa: BLE001
            print(f"AVISO: ícone perto do relógio: {type(e).__name__}: {e}")
    t = threading.Thread(target=rodar, daemon=True, name="bandeja")
    t.start()
    return t


if os.name == "nt":
    import ctypes
    from ctypes import wintypes as w

    WM_DESTROY, WM_CLOSE, WM_NULL, WM_TIMER, WM_LBUTTONDBLCLK, WM_RBUTTONUP, WM_AVISO = 2, 16, 0, 0x113, 0x203, 0x205, 0x8001
    INCLUIR, MUDAR, TIRAR = 0, 1, 2
    LRESULT = ctypes.c_ssize_t
    PROC = ctypes.WINFUNCTYPE(LRESULT, w.HWND, w.UINT, w.WPARAM, w.LPARAM)

    class _Classe(ctypes.Structure):
        _fields_ = [("style", w.UINT), ("proc", PROC), ("a", ctypes.c_int), ("b", ctypes.c_int), ("inst", w.HINSTANCE), ("icone", w.HICON),
                    ("cursor", w.HANDLE), ("fundo", w.HBRUSH), ("menu", w.LPCWSTR), ("nome", w.LPCWSTR)]

    class _Dados(ctypes.Structure):  # NOTIFYICONDATAW
        _fields_ = [("cbSize", w.DWORD), ("hWnd", w.HWND), ("uID", w.UINT), ("uFlags", w.UINT), ("uCallbackMessage", w.UINT),
                    ("hIcon", w.HICON), ("szTip", w.WCHAR * 128), ("dwState", w.DWORD), ("dwStateMask", w.DWORD),
                    ("szInfo", w.WCHAR * 256), ("uVersion", w.UINT), ("szInfoTitle", w.WCHAR * 64), ("dwInfoFlags", w.DWORD),
                    ("guidItem", ctypes.c_byte * 16), ("hBalloonIcon", w.HICON)]

    u, k, sh = (ctypes.WinDLL(n, use_last_error=True) for n in ("user32", "kernel32", "shell32"))

    def _tipo(f, volta, *args):
        f.restype, f.argtypes = volta, args
    _tipo(k.GetModuleHandleW, w.HMODULE, w.LPCWSTR)
    _tipo(u.RegisterClassW, w.ATOM, ctypes.POINTER(_Classe))
    _tipo(u.CreateWindowExW, w.HWND, w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD, *[ctypes.c_int] * 4, w.HWND, w.HMENU, w.HINSTANCE, w.LPVOID)
    _tipo(u.DefWindowProcW, LRESULT, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
    _tipo(u.DestroyWindow, w.BOOL, w.HWND)
    _tipo(u.SetTimer, ctypes.c_size_t, w.HWND, ctypes.c_size_t, w.UINT, w.LPVOID)
    _tipo(u.PostMessageW, w.BOOL, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
    _tipo(u.GetMessageW, ctypes.c_int, ctypes.POINTER(w.MSG), w.HWND, w.UINT, w.UINT)
    _tipo(u.DispatchMessageW, LRESULT, ctypes.POINTER(w.MSG))
    _tipo(u.RegisterWindowMessageW, w.UINT, w.LPCWSTR)
    _tipo(u.CreatePopupMenu, w.HMENU)
    _tipo(u.AppendMenuW, w.BOOL, w.HMENU, w.UINT, ctypes.c_size_t, w.LPCWSTR)
    _tipo(u.SetMenuDefaultItem, w.BOOL, w.HMENU, w.UINT, w.UINT)
    _tipo(u.TrackPopupMenu, ctypes.c_int, w.HMENU, w.UINT, ctypes.c_int, ctypes.c_int, ctypes.c_int, w.HWND, w.LPVOID)
    _tipo(u.DestroyMenu, w.BOOL, w.HMENU)
    _tipo(u.GetCursorPos, w.BOOL, ctypes.POINTER(w.POINT))
    _tipo(u.SetForegroundWindow, w.BOOL, w.HWND)
    _tipo(u.LoadIconW, w.HICON, w.HINSTANCE, ctypes.c_void_p)
    _tipo(u.MessageBoxW, ctypes.c_int, w.HWND, w.LPCWSTR, w.LPCWSTR, w.UINT)
    _tipo(sh.ExtractIconExW, w.UINT, w.LPCWSTR, ctypes.c_int, ctypes.POINTER(w.HICON), ctypes.POINTER(w.HICON), w.UINT)
    _tipo(sh.Shell_NotifyIconW, w.BOOL, w.DWORD, ctypes.POINTER(_Dados))

    class Icone:
        def __init__(self, banco: str, ler, desligar):
            self.banco, self.ler, self.desligar, self.visivel, self.agora = banco, ler, desligar, False, {}
            inst = k.GetModuleHandleW(None)
            self._proc = PROC(self._mensagem)  # guardado: o Windows chama enquanto a janela existir
            nome = f"OpenSACBandeja{id(self)}"
            u.RegisterClassW(ctypes.byref(_Classe(proc=self._proc, inst=inst, nome=nome)))
            self.barra_nova = u.RegisterWindowMessageW("TaskbarCreated")  # o Explorer reiniciou: pôr o ícone de novo
            self.janela = u.CreateWindowExW(0, nome, "OpenSAC Core", 0, 0, 0, 0, 0, None, None, inst, None)  # nunca aparece
            if not self.janela:
                raise ctypes.WinError(ctypes.get_last_error())
            pequeno = w.HICON()
            sh.ExtractIconExW(sys.executable, 0, None, ctypes.byref(pequeno), 1)  # o ícone do próprio OpenSAC Core.exe
            self.icone = pequeno.value or u.LoadIconW(None, 32512)

        def rodar(self) -> None:
            u.SetTimer(self.janela, 1, A_CADA_MS, None)
            self.conferir()
            m = w.MSG()
            while u.GetMessageW(ctypes.byref(m), None, 0, 0) > 0:
                u.DispatchMessageW(ctypes.byref(m))

        def _enviar(self, acao: int) -> bool:
            d = _Dados(cbSize=ctypes.sizeof(_Dados), hWnd=self.janela, uID=1, uFlags=7, uCallbackMessage=WM_AVISO, hIcon=self.icone,
                       szTip="\n".join(self.agora.get("textos", []))[:127])
            return bool(sh.Shell_NotifyIconW(acao, ctypes.byref(d)))

        def conferir(self) -> None:
            self.agora = situacao(self.banco)
            if not self.agora["mostrar"]:
                self.tirar()
            elif not (self.visivel and self._enviar(MUDAR)):  # ao ligar o Windows a barra pode demorar: tenta de novo na próxima volta
                self.visivel = self._enviar(INCLUIR)

        def tirar(self) -> None:
            if self.visivel:
                self._enviar(TIRAR)
                self.visivel = False

        def menu(self) -> int:
            h = u.CreatePopupMenu()
            for texto in self.agora.get("textos", []):
                u.AppendMenuW(h, 2, 0, texto)  # só informa
            u.AppendMenuW(h, 0x800, 0, None)
            u.AppendMenuW(h, 0, ABRIR, "Abrir o OpenSAC")
            if self.agora.get("tecnobyte"):
                u.AppendMenuW(h, 0, LER, "Ler o Tecnobyte agora")
            u.AppendMenuW(h, 0x800, 0, None)
            u.AppendMenuW(h, 0, DESLIGAR, "Desligar o servidor…")
            u.SetMenuDefaultItem(h, ABRIR, 0)
            p = w.POINT()
            u.GetCursorPos(ctypes.byref(p))
            u.SetForegroundWindow(self.janela)  # sem isto o menu não fecha ao clicar fora
            escolha = u.TrackPopupMenu(h, 0x100 | 0x2, p.x, p.y, 0, self.janela, None)
            u.PostMessageW(self.janela, WM_NULL, 0, 0)
            u.DestroyMenu(h)
            return escolha

        def fazer(self, escolha: int) -> None:
            if escolha == ABRIR:
                subprocess.Popen(comando_abrir())
            elif escolha == LER:
                self.ler()
            elif escolha == DESLIGAR and u.MessageBoxW(
                    None, "Desligar o servidor do OpenSAC?\n\nOs caixas e o aplicativo param de funcionar e o Tecnobyte deixa de ser lido, "
                    "até ligar de novo (OpenSAC Core ou reiniciar o computador).", "OpenSAC Core (servidor)",
                    0x4 | 0x30 | 0x100 | 0x40000) == 6:  # Sim/Não, com "Não" já marcado e na frente das outras janelas
                self.tirar()
                self.desligar()

        def _mensagem(self, janela, msg, wp, lp):
            try:
                if msg == WM_TIMER:
                    self.conferir()
                    return 0
                if msg == WM_AVISO:
                    if lp == WM_LBUTTONDBLCLK:
                        self.fazer(ABRIR)
                    elif lp == WM_RBUTTONUP:
                        self.fazer(self.menu())
                    return 0
                if msg == self.barra_nova:
                    self.visivel = False
                    self.conferir()
                    return 0
                if msg == WM_CLOSE:
                    self.tirar()
            except Exception as e:  # noqa: BLE001 - banco ocupado, programa não achado: o ícone continua
                print(f"AVISO: ícone perto do relógio: {type(e).__name__}: {e}")
                return 0
            return u.DefWindowProcW(janela, msg, wp, lp)
