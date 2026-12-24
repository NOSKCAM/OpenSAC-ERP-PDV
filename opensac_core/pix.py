"""Pix "copia e cola" (BR Code estático). Só monta o texto: a confirmação do pagamento é feita por quem recebe."""
import unicodedata

from opensac_core.servicos import ErroNegocio


def _limpar(texto: str, tamanho: int) -> str:
    sem_acento = unicodedata.normalize("NFD", texto).encode("ascii", "ignore").decode()
    return " ".join(sem_acento.split())[:tamanho]


def _campo(id_: str, valor: str) -> str:
    return f"{id_}{len(valor):02d}{valor}"


def crc16(texto: str) -> str:
    crc = 0xFFFF
    for byte in texto.encode():
        crc ^= byte << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return f"{crc:04X}"


def payload(chave: str, nome: str, cidade: str, valor: float | None = None, txid: str = "***") -> str:
    chave = chave.strip()
    if not chave or not nome.strip() or not cidade.strip():
        raise ErroNegocio("configure chave, nome e cidade do Pix em Configurações gerais")
    conta = _campo("00", "br.gov.bcb.pix") + _campo("01", chave)
    corpo = (_campo("00", "01") + _campo("26", conta) + _campo("52", "0000") + _campo("53", "986")
             + (_campo("54", f"{valor:.2f}") if valor else "") + _campo("58", "BR")
             + _campo("59", _limpar(nome, 25)) + _campo("60", _limpar(cidade, 15))
             + _campo("62", _campo("05", _limpar(txid, 25).replace(" ", "") or "***")))
    corpo += "6304"
    return corpo + crc16(corpo)


def matriz_qr(texto: str):
    """Matriz do QR Code (linhas de 0/1), com o segno que vai junto no programa; None se não der para gerar."""
    import sys
    from pathlib import Path
    pasta = str(Path(__file__).resolve().parents[1] / "opensac_terminal" / "_vendor")
    sys.path.insert(0, pasta)
    try:
        import segno
        return [[1 if v else 0 for v in linha] for linha in segno.make(texto, error="m", micro=False).matrix]
    except Exception:  # noqa: BLE001 - sem QR ainda dá para usar o copia e cola
        return None
    finally:
        sys.path.remove(pasta)
