# Instaladores do OpenSAC 1.2.5

Antes de instalar, baixe e rode o **Preparar-o-computador.bat**: ele libera o OpenSAC no antivírus (no Defender, sozinho; no Panda e em outros, mostra o passo a passo).

- **OpenSAC-Setup.exe**: programa completo. Escolha servidor ou terminal.
- **OpenSAC-Portatil-Setup.exe**: só para vender no notebook, fora da loja.
- **OpenSAC-1.2.5.opensac-atualizacao**: para quem já tem o OpenSAC instalado.
- **OpenSAC-1.2.5-Linux.AppImage**: para Linux de 64 bits, um arquivo só.
- **Open-Print-Setup.exe**, **Open-Link-VPN-Setup.exe** e **Open-Remote-Setup.exe**: impressão de PDF, VPN e acesso remoto. Já vêm no OpenSAC-Setup.exe; aqui, para instalar só um deles. Feitos com o SumatraPDF, o NetBird e o RustDesk (veja AVISOS-DE-TERCEIROS.md).

O aplicativo de celular abre em https://opensac.web.app.

Nesta versão: o leitor de código de barras responde na hora e não corta mais o número. No aplicativo, a câmera não trava mais ao dar zoom, e o produto cadastrado no meio de uma contagem de estoque já entra contado. Desconto em porcentagem ou em reais, pagamento de várias contas na mesma janela e venda pendente com o número certo. Vendas, PDV e Compras cabem inteiras em monitor baixo. O instalador fecha o OpenSAC antes de copiar. A estrutura do banco não muda; nada é apagado.

Desde a 1.2.4: a ligação com o Tecnobyte não para mais quando há uma venda no Pix e outra no cartão em seguida. Na quantidade, o decimal é só com vírgula, como no Tecnobyte (1.330 vira 1330; escreva 1,330). A compra já traz a conversão da última (1 caixa = 10 unidades). Telas novas: chaves Pix, planos do cartão por parcela, romaneio de entrega, conferência de compras e histórico de versões. O banco ganha tabelas e campos novos; nada é apagado.

Desde a 1.2.3: o programa inteiro foi revisado, com 11 correções. Boleto recebido e estornado agora entra e sai do banco certo. Conta cancelada não cresce mais ao desfazer uma devolução. O aplicativo não oferece mais produto, cliente e fornecedor inativos e ganhou o cadastro de vendedor.

Desde a 1.2.2: entrada com crachá. Ao digitar, aparece a lista de produtos, clientes, vendedores e fornecedores. O campo do código aceita também o código de barras. Busca nova no celular. Venda em aberto que muda no Tecnobyte ou em outro aparelho não é mais gravada por cima: o programa avisa e pede para abrir de novo.

Desde a 1.2.1: no aplicativo em "Usar só neste aparelho", reabrir a página não perde mais vendas (acontecia da 1.0.7 à 1.2.0). Open Print, Open Link VPN e Open Remote, com ajuda passo a passo e as telas do celular. Trocar de usuário pede sempre a senha. Versão para Linux.

Desde a 1.2.0: venda nunca se repete, mesmo com a rede caindo ou dois cliques. A gravação aguenta falta de luz. Desligar e religar a ligação com o Tecnobyte compara os dois programas e pergunta quando há conflito. Segunda cópia de segurança em HD externo, opcional. Lista de vendas pendentes completa, quadros da tela inicial que abrem a lista e o Portátil que se atualiza sozinho. O "OpenSAC Core" agora se chama "OpenSAC Server".

Quem já tem o OpenSAC instalado pode atualizar pelo aviso dentro do programa. O aviso não traz o Open Print, a VPN nem o Open Remote: para ter os três, rode o OpenSAC-Setup.exe por cima. O Portátil até a 1.1.2 precisa do instalador novo uma vez.

Desde a 1.1.0: vendas, devoluções, cheques, comissão e caixa conferidos de novo e corrigidos. A lista de pedido escolhe unidade, fardo ou caixa, o contato do fornecedor e o cabeçalho. Dá para excluir a empresa do computador (no programa de Backup) ou do aplicativo, com uma cópia guardada antes. Ícones diferentes para vender, vendas, a pagar e a receber.

Desde a 1.0.9: contas mais certas. Devolver venda com desconto devolve exatamente o que foi pago, o parcelamento não cria parcela negativa e o relatório de produto pesado fecha com a venda no centavo.

Desde a 1.0.8: o programa foi usado errado de propósito, e tudo o que apareceu foi consertado. O Solucionador não reabre mais conta cancelada, dois aparelhos não vendem a mesma peça e os avisos de erro dizem o que fazer.

Desde a 1.0.7, desligado de fábrica: o terminal guarda a última cópia do banco, funciona com o servidor desligado e entrega tudo a ele quando voltar. Use a mesma versão no servidor e nos terminais.

Todos os direitos reservados. Instalar e usar depende de autorização do titular: veja o arquivo LICENSE.
