<p align="center"><img src="logo.png" width="128" alt="Logo do OpenSAC"></p>

# OpenSAC ERP e PDV

Sistema de gestão e ponto de venda para o comércio, leve o bastante para computadores simples.
Funciona no Windows, no Linux e no celular, com os dados guardados no computador da loja.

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

Versão 1.2.5. Clique no nome para baixar:

**Windows**

- [Preparar-o-computador.bat](https://github.com/NOSKCAM/OpenSAC-ERP-PDV/raw/instaladores/Preparar-o-computador.bat): rode primeiro, para o antivírus não bloquear.
- [OpenSAC-Setup.exe](https://github.com/NOSKCAM/OpenSAC-ERP-PDV/raw/instaladores/OpenSAC-Setup.exe): programa completo, para o servidor e os terminais.
- [OpenSAC-Portatil-Setup.exe](https://github.com/NOSKCAM/OpenSAC-ERP-PDV/raw/instaladores/OpenSAC-Portatil-Setup.exe): só para vender no notebook, fora da loja.
- [OpenSAC-1.2.5.opensac-atualizacao](https://github.com/NOSKCAM/OpenSAC-ERP-PDV/raw/instaladores/OpenSAC-1.2.5.opensac-atualizacao): para quem já tem o OpenSAC instalado.

**Linux de 64 bits**

- [OpenSAC-1.2.5-Linux.AppImage](https://github.com/NOSKCAM/OpenSAC-ERP-PDV/raw/instaladores/OpenSAC-1.2.5-Linux.AppImage): um arquivo só, para qualquer distribuição.

**Programas de apoio** (já vêm no `OpenSAC-Setup.exe`; aqui, para instalar só um deles)

- [Open-Print-Setup.exe](https://github.com/NOSKCAM/OpenSAC-ERP-PDV/raw/instaladores/Open-Print-Setup.exe): ler e imprimir PDF sem abrir janela. Feito com o SumatraPDF.
- [Open-Link-VPN-Setup.exe](https://github.com/NOSKCAM/OpenSAC-ERP-PDV/raw/instaladores/Open-Link-VPN-Setup.exe): ligar os aparelhos fora da loja, sem abrir porta no roteador. Feito com o NetBird.
- [Open-Remote-Setup.exe](https://github.com/NOSKCAM/OpenSAC-ERP-PDV/raw/instaladores/Open-Remote-Setup.exe): acesso remoto para suporte. Feito com o RustDesk.

Os três conversam com os programas originais. No celular, use os aplicativos oficiais NetBird e RustDesk.

Para instalar e usar é preciso a autorização do titular (veja [Licença](#licença)).

## Licença

**Copyright (c) 2026 Mackson Gabriel (NOSKCAM). Todos os direitos reservados.** Aqui ficam só os instaladores: o código-fonte não é público. Instalar, usar, copiar, modificar,
mudar o nome ou distribuir, no todo ou em parte, só com autorização por escrito do titular. Veja [LICENSE](LICENSE).

Os componentes de terceiros seguem as próprias licenças: [AVISOS-DE-TERCEIROS.md](AVISOS-DE-TERCEIROS.md).
O Open Print e o Open Remote são feitos de programas livres. As licenças deles (GPL 3 e AGPL 3) pedem que as mudanças fiquem à disposição:
estão neste [pacote](instalador/marcas/Codigo-livre-Open-Print-e-Open-Remote.zip), que não tem nada do OpenSAC.
