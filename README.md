<p align="center"><img src="opensac_terminal/assets/logo.png" width="128" alt="Logo do OpenSAC"></p>

# OpenSAC ERP e PDV

Sistema de gestão e ponto de venda para o comércio, leve o bastante para computadores simples.
Funciona no Windows e no celular, com os dados guardados no computador da loja.

## O que ele faz

- **Vendas e PDV:** orçamento, desconto, pagamento dividido, crediário, Pix, devolução e troca.
- **Produtos e estoque:** tabelas de preço, promoções, embalagens, inventário e etiquetas.
- **Compras:** entrada de nota, importação de XML, planilha ou foto da lista.
- **Financeiro:** caixa, contas a receber e a pagar, cheques, cartões, boletos e contas bancárias.
- **Cadastros:** clientes, fornecedores, vendedores e usuários com permissões.
- **Relatórios e impressão:** bobina, A4 e etiquetas, com modelos que dá para mudar.
- **App de celular:** consulta e venda, avisos no celular e modo sem servidor, só no aparelho.
- **Ramos de comércio:** já vem com campos prontos para mercado, roupa, oficina, restaurante e outros.
- **Backup:** automático, e com leitura de dados do Tecnobyte SAC.

O OpenSAC não emite nota fiscal (NF-e ou NFC-e).

## Baixar

Versão 1.0.7, para Windows. Clique no nome para baixar:

- [Preparar-o-computador.bat](https://github.com/NOSKCAM/OpenSAC-ERP-PDV/raw/instaladores/Preparar-o-computador.bat): rode primeiro, para o antivírus não bloquear.
- [OpenSAC-Setup.exe](https://github.com/NOSKCAM/OpenSAC-ERP-PDV/raw/instaladores/OpenSAC-Setup.exe): programa completo, para o servidor e os terminais.
- [OpenSAC-Portatil-Setup.exe](https://github.com/NOSKCAM/OpenSAC-ERP-PDV/raw/instaladores/OpenSAC-Portatil-Setup.exe): só para vender no notebook, fora da loja.
- [OpenSAC-1.0.7.opensac-atualizacao](https://github.com/NOSKCAM/OpenSAC-ERP-PDV/raw/instaladores/OpenSAC-1.0.7.opensac-atualizacao): para quem já tem o OpenSAC instalado.

Para instalar e usar é preciso a autorização do titular (veja [Licença](#licença)).

## Partes do programa

| Pasta | O que é |
|---|---|
| `opensac_core` | Regras do sistema e banco de dados (SQLite) |
| `opensac_server` | Servidor da loja e app de celular |
| `opensac_terminal` | Programa do computador |
| `opensac_vendedor` | OpenSAC Portátil, para o vendedor externo |
| `opensac_backup` | Programa de backup |
| `opensac_vault` | Importação e exportação de dados |
| `opensac_printcraft` | Modelos de impressão |
| `instalador` | Montagem do instalador do Windows |

Feito em Python 3.12, com SQLite e Tkinter. O app é um site instalável (PWA).

## Licença

**Copyright (c) 2026 Mackson Gabriel (NOSKCAM). Todos os direitos reservados.** O código está aqui só para consulta. Instalar, usar, copiar, modificar,
mudar o nome ou distribuir, no todo ou em parte, só com autorização por escrito do titular. Veja [LICENSE](LICENSE).

Os componentes de terceiros seguem as próprias licenças: [AVISOS-DE-TERCEIROS.md](AVISOS-DE-TERCEIROS.md).
