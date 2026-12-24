"""Gera o arquivo de atualização assinado (quem faz as correções roda isto; o cliente só aplica o arquivo).

    python instalador/gerar_atualizacao.py 1.0.1 "o que mudou"  ->  instalador/Output/OpenSAC-1.0.1.opensac-atualizacao

Precisa de chaves/atualizacao_privada.chave (nunca vai no instalador)."""
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
from opensac_core.atualizacao import gerar_pacote  # noqa: E402


def main() -> None:
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    versao, notas = sys.argv[1], " ".join(sys.argv[2:])
    privada = (RAIZ / "chaves" / "atualizacao_privada.chave").read_bytes()
    saida = RAIZ / "instalador" / "Output"
    saida.mkdir(parents=True, exist_ok=True)
    print(gerar_pacote(RAIZ, versao, privada, saida, notas=notas))


if __name__ == "__main__":
    main()
