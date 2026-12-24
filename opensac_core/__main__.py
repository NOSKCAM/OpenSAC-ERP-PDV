"""Linha de comando do OpenSAC-Core.

Exemplos:
  python3 -m opensac_core --banco opensac.db criar-usuario ana senha123 --admin
  python3 -m opensac_core --banco opensac.db produto P1 "Caneta" 10 --custo 4 --estoque 0
  python3 -m opensac_core --banco opensac.db contas receber
"""
import argparse
import sys
from pathlib import Path

from opensac_core import diagnostico, seguranca
from opensac_core import servicos as s
from opensac_core.db import conectar
from opensac_core.servicos import ErroNegocio


def _montar_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="opensac-core", description="OpenSAC-Core")
    p.add_argument("--banco", default="opensac.db", help="arquivo do banco SQLite")
    sub = p.add_subparsers(dest="comando", required=True)

    d = sub.add_parser("diagnostico", help="solucionador de problemas do banco")
    d.add_argument("--corrigir", action="store_true", help="aplica as correções seguras (faz cópia antes)")
    d.add_argument("--backups", help="pasta onde ficam os backups, para conferir se estão em dia")
    d.add_argument("--saida", help="grava o relatório neste arquivo")

    r = sub.add_parser("recuperar-admin", help="redefine a senha de um admin (precisa de acesso ao PC do servidor)")
    r.add_argument("login", help="usuário a recuperar; se não existir, é criado como admin")
    r.add_argument("--senha", help="nova senha (se omitir, é pedida sem aparecer na tela)")

    ab = sub.add_parser("abrir-backup", help="descriptografa um backup .osb com a senha do backup")
    ab.add_argument("arquivo", help="backup criptografado (.osb)")
    ab.add_argument("destino", help="banco a criar (não pode existir)")

    u = sub.add_parser("criar-usuario")
    u.add_argument("login")
    u.add_argument("senha")
    u.add_argument("--admin", action="store_true")
    u.add_argument("--papel", choices=s.seguranca.PAPEIS, help="papel do usuário (padrão: leitura)")

    pr = sub.add_parser("produto")
    pr.add_argument("codigo")
    pr.add_argument("descricao")
    pr.add_argument("preco", type=float)
    pr.add_argument("--custo", type=float, default=0.0)
    pr.add_argument("--ncm")
    pr.add_argument("--estoque", type=float, default=0.0)

    cl = sub.add_parser("cliente")
    cl.add_argument("nome")
    cl.add_argument("--documento")
    cl.add_argument("--email")
    cl.add_argument("--grupo")

    v = sub.add_parser("venda")
    v.add_argument("cliente_id", type=int)
    v.add_argument("--item", action="append", required=True,
                   help="produto_id:quantidade (repetível)")
    v.add_argument("--parcelas", type=int, default=1)
    v.add_argument("--orcamento", action="store_true")

    c = sub.add_parser("contas")
    c.add_argument("tipo", choices=["receber", "pagar"])

    pg = sub.add_parser("pagar")
    pg.add_argument("titulo_id", type=int)
    pg.add_argument("valor", type=float)

    return p


def _pedir_senha() -> str:
    import getpass
    senha = getpass.getpass("Nova senha: ")
    if senha != getpass.getpass("Repita a senha: "):
        raise ErroNegocio("as senhas não conferem")
    return senha


def main(argv=None) -> int:
    args = _montar_parser().parse_args(argv)
    if args.comando == "abrir-backup":  # não mexe em banco nenhum: só lê o arquivo e grava o destino
        import getpass

        from opensac_core.backup import descriptografar
        try:
            print("banco restaurado em", descriptografar(args.arquivo, getpass.getpass("Senha do backup: "), args.destino))
        except ErroNegocio as e:
            print(f"erro: {e}", file=sys.stderr)
            return 1
        return 0
    con = conectar(args.banco)
    try:
        if args.comando == "recuperar-admin":
            senha = args.senha or _pedir_senha()
            existia = s.recuperar_admin(con, args.login, senha)
            seguranca.registrar_auditoria(con, args.login, "recuperacao-admin", "pela linha de comando", "cli")
            print(f"senha de {args.login} redefinida e papel admin garantido" if existia else f"admin {args.login} criado")
            print("Reinicie o servidor: isso encerra as sessões abertas e zera o bloqueio de tentativas.")
        elif args.comando == "criar-usuario":
            s.criar_usuario(con, args.login, args.senha, admin=args.admin, papel=args.papel)
            print(f"usuário {args.login} criado")
        elif args.comando == "diagnostico":
            achados = diagnostico.diagnosticar(con, args.banco, args.backups)
            if args.corrigir:
                r = diagnostico.corrigir(con, args.banco)
                print("\n".join(r["feito"]) or "Nada a corrigir automaticamente.")
                if r["copia"]:
                    print(f"Cópia de segurança antes da correção: {r['copia']}")
                achados = diagnostico.diagnosticar(con, args.banco, args.backups)
            texto = diagnostico.relatorio(achados)
            print(texto)
            if args.saida:
                Path(args.saida).write_text(texto + "\n", encoding="utf-8")
            return 1 if any(a.status == diagnostico.ERRO for a in achados) else 0
        elif args.comando == "produto":
            pid = s.cadastrar_produto(con, args.codigo, args.descricao, args.preco,
                                      custo=args.custo, ncm=args.ncm)
            if args.estoque:
                con.execute("UPDATE produtos SET estoque = ? WHERE id = ?", (args.estoque, pid))
                con.commit()
            print(f"produto {pid} cadastrado")
        elif args.comando == "cliente":
            cid = s.cadastrar_cliente(con, args.nome, args.documento, args.email, args.grupo)
            print(f"cliente {cid} cadastrado")
        elif args.comando == "venda":
            itens = []
            for item in args.item:
                pid, qtd = item.split(":")
                itens.append((int(pid), float(qtd)))
            vid = s.registrar_venda(con, args.cliente_id, itens,
                                    orcamento=args.orcamento, parcelas=args.parcelas)
            print(f"venda {vid} registrada")
        elif args.comando == "contas":
            for t in s.contas_em_aberto(con, args.tipo):
                print(f"{t['id']}\t{t['vencimento']}\t{t['valor']:.2f}\t{t['pago']:.2f}")
        elif args.comando == "pagar":
            saldo = s.receber(con, args.titulo_id, args.valor)
            print(f"saldo restante: {saldo:.2f}")
    except (ErroNegocio, ValueError) as e:
        print(f"erro: {e}", file=sys.stderr)
        if getattr(e, "sugestao", None):
            print(f"sugestão: use o código {e.sugestao}", file=sys.stderr)
        return 1
    finally:
        con.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
