"""Conteúdo da Central de ajuda. Só o que não é óbvio: cada tópico explica o que a opção faz e quando mexer nela.

Blocos: ("p", texto) · ("h", subtítulo) · ("l", [itens]) · ("dica", texto) ·
        ("img", arquivo, largura_original, [(x, y, w, h)...], [legenda de cada marca])
As marcas ficam em coordenadas da imagem original (largura_original); o desenho ajusta se a imagem foi reduzida.
"""

import unicodedata

TOPICOS = [
    {"id": "primeiros_passos", "cat": "Começando", "titulo": "Primeiros passos: configurar a loja nova",
     "chaves": "primeira vez comecar loja nova empresa nome cnpj cpf endereco telefone ramo senha configurar inicio assistente",
     "blocos": [("p", "Na primeira vez que o administrador entra, o OpenSAC pergunta os dados da loja, o ramo, como você quer trabalhar e uma senha nova. "
                      "Quando terminar, é só usar."),
                ("l", ["Nada é obrigatório: “Pular esta parte” deixa como vem de fábrica, igual ao original.",
                       "Fechou no meio? Na próxima entrada ele volta com o que você já respondeu.",
                       "É uma vez só por loja: respondido num computador ou no celular, não aparece nos outros.",
                       "Quem traz os dados do Tecnobyte já encontra os dados da empresa preenchidos. É só conferir.",
                       "Para mudar depois: Ferramentas > Primeiros passos, ou direto em Configurações gerais e Ramo da loja."])]},
    {"id": "conexao", "cat": "Começando", "titulo": "Conectar ao servidor (endereço, porta, IP)",
     "chaves": "servidor ip porta rede 8080 conectar login entrar firewall https terminal",
     "blocos": [
         ("p", "O OpenSAC funciona em dois pedaços. O servidor guarda o banco de dados e fica ligado em um computador. "
               "Os terminais são os programas que as pessoas usam e que conversam com o servidor pela rede. "
               "Se você usa tudo no mesmo computador, o servidor também é esse computador."),
         ("img", "login", 820, [(290, 224, 312, 36), (316, 448, 190, 22)],
          ["Endereço do servidor: http://IP-do-servidor:porta", "Se não conectar, abre o Solucionador, que testa e explica o problema"]),
         ("h", "Instalação servidor ou terminal"),
         ("p", "Isso é definido na instalação, não na tela de entrada. Na instalação servidor o campo Servidor não aparece: o programa usa "
               "o próprio computador (porta 8080). Na instalação terminal o campo aparece e você digita o endereço do servidor. "
               "Para trocar o tipo neste computador, instale de novo escolhendo Servidor ou Terminal."),
         ("h", "Como preencher o endereço"),
         ("l", ["No mesmo computador do servidor: http://127.0.0.1:8080",
                "Em outro computador da rede: http://IP-do-servidor:8080 (ex.: http://192.168.0.10:8080)",
                "8080 é a porta padrão. Só mude se outro programa já usa essa porta; o servidor e o terminal precisam usar a mesma."]),
         ("h", "Como descobrir o IP do servidor"),
         ("p", "No computador servidor, abra o Menu Iniciar, digite cmd e Enter. Na tela preta digite ipconfig e Enter. "
               "Procure “Endereço IPv4”, algo como 192.168.0.10. Dica: peça ao técnico para deixar esse IP fixo, "
               "senão ele pode mudar quando o computador reiniciar e os terminais param de achar o servidor."),
         ("dica", "Na primeira vez, o Windows pergunta se o programa pode usar a rede. Responda que sim (rede privada), "
                  "senão o firewall bloqueia os terminais."),
         ("dica", "Fora da loja, use uma VPN como o Tailscale (veja “3. Terminal fora da loja”): em rede aberta a senha "
                  "viaja sem proteção.")]},
    {"id": "instalacao", "cat": "Passo a passo", "titulo": "1. Instalar o OpenSAC (servidor e terminais)",
     "chaves": "instalar instalacao setup servidor terminal adm 12345 senha ip fixo programas core vault printcraft fix",
     "blocos": [
         ("h", "Baixar"),
         ("l", ["Baixe o OpenSAC-Setup.exe na página do OpenSAC, na parte “Baixar”."]),
         ("link", "Abrir a página para baixar o OpenSAC", "https://github.com/NOSKCAM/OpenSAC-ERP-PDV#baixar"),
         ("dica", "Se o antivírus ou o Windows bloquear, veja o passo a passo “2. Antivírus e Windows”."),
         ("h", "No computador servidor"),
         ("l", ["Abra o instalador e escolha “Servidor”. Ele instala o OpenSAC Core (guarda os dados e liga sozinho com "
                "o Windows) e o OpenSAC (para vender também neste computador).",
                "Entre com o usuário ADM e a senha 12345 (padrão de fábrica, como no original).",
                "Troque a senha logo: ⚙ > Alterar minha senha. Depois cadastre os outros usuários.",
                "Descubra o IP deste computador: Menu Iniciar > digite cmd > Enter > digite ipconfig > Enter. "
                "Anote o “Endereço IPv4” (ex.: 192.168.0.10) e peça para deixá-lo fixo no roteador."]),
         ("h", "Nos outros computadores (terminais)"),
         ("l", ["Rode o mesmo OpenSAC-Setup.exe e escolha “Terminal”.",
                "Na tela de entrada, em Servidor, digite o IP do servidor com a porta (ex.: 192.168.0.10:8080).",
                "Se não conectar, abra o OpenSAC Fix: ele testa a rede e diz o que fazer."]),
         ("h", "Os programas que vêm junto (menu Iniciar)"),
         ("l", ["OpenSAC: vender, cadastrar e consultar (o terminal).",
                "OpenSAC Core: o servidor, sem janela. Só no computador servidor. Dois cliques nele mostram se está ligado e o endereço para os terminais.",
                "OpenSAC Vault: backup, restauração e importar/exportar do SAC original. Só no computador servidor.",
                "OpenSAC PrintCraft: editor de layouts (etiquetas, cupom, carnê, promissória, recibo).",
                "OpenSAC Fix: solucionador de problemas e estes passo a passo.",
                "No instalador, em Tarefas adicionais, você marca quais deles ganham atalho na Área de Trabalho.",
                "OpenSAC Portátil (vender fora da loja, no notebook, sem servidor e sem internet) tem instalador separado e pequeno: OpenSAC-Portatil-Setup.exe, na mesma página de versões."]),
         ("h", "Atualizações"),
         ("p", "Saiu versão nova? O computador do servidor avisa sozinho, com o programa aberto, e pergunta se quer atualizar. "
               "Clique em Sim e ele faz tudo. Os terminais avisam em seguida e pegam a mesma versão do servidor."),
         ("dica", "Mantenha o computador servidor ligado: sem ele, terminais e celulares não funcionam.")]},
    {"id": "antivirus", "cat": "Passo a passo", "titulo": "2. Antivírus e Windows sem bloquear o OpenSAC",
     "chaves": "antivirus panda defender seguranca windows smartscreen bloqueado suspeito excluir exclusao firewall "
               "acesso negado erro 5 temporario quarentena",
     "blocos": [
         ("p", "O OpenSAC é novo e não tem assinatura digital paga, então alguns antivírus desconfiam dele. É falso alarme. "
               "A solução é colocar o programa nas exclusões (lista de confiança) do antivírus."),
         ("h", "O que colocar nas exclusões"),
         ("l", ["A pasta do programa: C:\\Program Files\\OpenSAC",
                "A pasta dos dados: C:\\ProgramData\\OpenSAC",
                "O instalador baixado (OpenSAC-Setup.exe), antes de instalar."]),
         ("h", "Windows (Segurança do Windows / Defender)"),
         ("l", ["Clique no link abaixo. Em “Configurações de proteção contra vírus e ameaças”, clique em Gerenciar "
                "configurações.",
                "Role até o fim, em Exclusões, clique em “Adicionar ou remover exclusões” > Adicionar uma exclusão > "
                "Pasta, e escolha as duas pastas acima."]),
         ("link", "Abrir a proteção contra vírus do Windows", "windowsdefender://threatsettings/"),
         ("link", "Abrir a Segurança do Windows (se o link acima não abrir)", "ms-settings:windowsdefender"),
         ("p", "Se aparecer “O Windows protegeu o computador” (tela azul) ao abrir o instalador: clique em "
               "“Mais informações” e depois em “Executar assim mesmo”."),
         ("h", "Panda Dome"),
         ("l", ["Se aparecer “Arquivo suspeito detectado”, não clique em Neutralizar nem em Excluir.",
                "Abra o Panda (ícone perto do relógio) > Antivírus > ⚙ Configurações > Exclusões.",
                "Adicione as duas pastas e o instalador (lista acima).",
                "Veja também em Quarentena: se o Panda guardou algum arquivo do OpenSAC, restaure.",
                "Sem achar as exclusões: desligue a proteção do Panda por 10 minutos, instale e ligue de novo."]),
         ("h", "Outros antivírus (Avast, AVG, Kaspersky, Norton…)"),
         ("p", "Procure em Configurações por “Exceções” ou “Exclusões” e adicione as mesmas pastas."),
         ("h", "Firewall (terminais não acham o servidor)"),
         ("p", "O instalador já libera a porta 8080 para a rede da loja. Se ainda bloquear, no computador servidor abra o "
               "firewall, clique em “Permitir um aplicativo…” e marque o OpenSAC Core em Rede particular."),
         ("link", "Abrir o Firewall do Windows", "firewall.cpl"),
         ("dica", "Erro “Incapaz de executar o arquivo no diretório temporário… Erro 5: Acesso negado” ao instalar é o "
                  "antivírus bloqueando o instalador: faça as exclusões e rode de novo.")]},
    {"id": "vpn", "cat": "Passo a passo", "titulo": "3. Terminal fora da loja (VPN)",
     "chaves": "fora da loja casa internet vpn tailscale remoto outra rede acesso externo terminal anydesk",
     "blocos": [
         ("p", "Para usar o OpenSAC (programa) de casa ou de outra loja, ligue os computadores por uma VPN. "
               "Não abra a porta 8080 do roteador para a internet: a senha viajaria sem proteção."),
         ("h", "Com o Tailscale (grátis, o mais simples)"),
         ("l", ["No computador servidor: baixe e instale o Tailscale e entre com uma conta (Google, Microsoft…).",
                "No computador de fora: instale o Tailscale e entre com a MESMA conta.",
                "No servidor, clique no ícone do Tailscale (perto do relógio) e copie o endereço dele (começa com 100., "
                "ex.: 100.64.0.5).",
                "No computador de fora, abra o OpenSAC e em Servidor digite esse endereço com a porta: 100.64.0.5:8080.",
                "Entre com o seu usuário. Pronto: funciona como se estivesse na loja."]),
         ("link", "Baixar o Tailscale", "https://tailscale.com/download"),
         ("dica", "O Tailscale precisa estar ligado nos dois computadores. Se não conectar, abra o OpenSAC Fix no "
                  "computador de fora e teste o endereço."),
         ("h", "Só para dar suporte (controlar o computador da loja)"),
         ("p", "O AnyDesk não liga o programa, mas deixa ver e controlar o computador da loja de longe."),
         ("link", "Baixar o AnyDesk", "https://anydesk.com/pt/downloads")]},
    {"id": "remoto", "cat": "Passo a passo", "titulo": "Acesso remoto (OpenSAC Assist)",
     "chaves": "acesso remoto opensac assist rustdesk teamviewer anydesk suporte tela distancia id senha administrador",
     "blocos": [
         ("p", "O OpenSAC Assist é o nosso acesso remoto: deixa ver e usar a tela de um computador à distância. "
               "Por dentro é o RustDesk, programa livre (licença AGPL-3.0), sem alterações; por isso a janela dele "
               "aparece com o nome RustDesk. Ele vem no instalador do OpenSAC (item “Acesso remoto do OpenSAC”, já marcado). "
               "No celular, instale o app RustDesk da loja para conectar."),
         ("l", ["Só o administrador vê, no app do celular, Mais > Acesso remoto.",
                "Escolha o computador (o servidor ou um terminal com o OpenSAC aberto).",
                "O computador abre o OpenSAC Assist, troca a senha por uma nova e manda o ID e a senha para o celular. "
                "Toque em “Abrir no RustDesk deste aparelho” ou digite o ID no RustDesk de outro computador.",
                "A senha vale 2 horas; depois o OpenSAC troca de novo e a antiga deixa de funcionar.",
                "Quem estiver no computador vê um aviso. Para não aceitar pedidos num computador: Configurações locais > "
                "Geral > “Aceitar acesso remoto”.",
                "Para a senha ser trocada sozinha, o OpenSAC Assist precisa estar instalado (não só aberto) e o OpenSAC com "
                "permissão de administrador no Windows; sem isso, o app mostra o ID e você usa a senha que aparece na tela do OpenSAC Assist."])]},
    {"id": "celular", "cat": "Passo a passo", "titulo": "4. Usar no celular (site e app)",
     "chaves": "celular camera codigo de barras zoom foco lanterna telefone site app pwa tela inicial chrome safari iphone android firebase ngrok tunnel https internet imprimir impressora sumatra senha manual backup relogio notificacao aviso push iphone",
     "blocos": [
         ("p", "O servidor já traz o site do OpenSAC para celular: painel do dia, vendas, produtos (com pedido que vira "
               "orçamento), clientes com WhatsApp e contas."),
         ("p", "Ler código pela câmera (Produtos e Vender): aponte o código para dentro do quadro. Se não ler: puxe o Zoom, "
               "toque na imagem (ou em Focar) para focar, ligue a Lanterna em lugar escuro ou toque em Trocar câmera "
               "(celular com várias lentes às vezes abre a que não foca de perto; a escolha fica guardada). Código não "
               "cadastrado: aparece “Cadastrar produto com o código…”, que abre o cadastro já com o código de barras."),
         ("h", "Na loja (mesmo Wi-Fi)"),
         ("l", ["No celular, abra o Chrome (Android) ou o Safari (iPhone).",
                "Digite o endereço do servidor: http://IP-do-servidor:8080 (ex.: http://192.168.0.10:8080).",
                "Entre com o seu usuário e senha."]),
         ("h", "Fora da loja"),
         ("l", ["Instale o Tailscale no celular e entre com a mesma conta do servidor (veja “3. Terminal fora da loja”).",
                "Com o Tailscale ligado, digite no navegador: http://100.64.0.5:8080 (o endereço do Tailscale do servidor)."]),
         ("link", "Baixar o Tailscale", "https://tailscale.com/download"),
         ("h", "Virar app na tela inicial"),
         ("l", ["Android (Chrome): toque em ⋮ > “Adicionar à tela inicial” (ou “Instalar app”).",
                "iPhone (Safari): toque em Compartilhar > “Adicionar à Tela de Início”.",
                "O ícone do OpenSAC aparece junto dos outros apps e abre em tela cheia."]),
         ("h", "App pela internet, sem instalar nada no celular (ngrok)"),
         ("p", "O app fica em https://opensac.web.app e conversa com o servidor da loja por um endereço https "
               "do ngrok (grátis, sem domínio e sem abrir porta no roteador)."),
         ("l", ["Crie a conta grátis em ngrok.com (pode entrar com o Google).",
                "No painel do ngrok, em Domains, pegue o domínio grátis (ex.: minhaloja.ngrok-free.app).",
                "No computador servidor: baixe e instale o ngrok. Em Your Authtoken, copie o comando "
                "“ngrok config add-authtoken …” e rode no Prompt de Comando (uma vez só).",
                "Para ligar: ngrok http --url=minhaloja.ngrok-free.app 8080 (deixe a janela aberta).",
                "No celular: abra https://opensac.web.app, informe o endereço https://minhaloja.ngrok-free.app "
                "e entre com o seu usuário."]),
         ("dica", "O authtoken do ngrok é uma senha: não mande para ninguém."),
         ("link", "Criar conta no ngrok", "https://dashboard.ngrok.com/signup"),
         ("link", "Baixar o ngrok", "https://ngrok.com/download"),
         ("h", "Imprimir pelo celular"),
         ("p", "Nas vendas, no caixa e nos relatórios há o botão Imprimir: escolha a impressora do servidor ou de um "
               "computador do caixa. O computador precisa estar com o OpenSAC aberto e com “Imprimir aqui o que for pedido "
               "pelo app de celular” ligado (Configurações locais > Geral). Para imprimir sem abrir janela, deixe marcada no "
               "instalador a “Impressão silenciosa do OpenSAC” (é o SumatraPDF, programa livre, que vem junto): ela só abre "
               "quando chega um pedido, imprime e fecha sozinha."),
         ("h", "Avisos no celular (notificações)"),
         ("p", "Em Mais > Notificações, toque em “Ativar neste celular” e escolha os avisos: venda grande (a partir do valor "
               "que você escolher), venda estornada, caixa aberto e fechado, contas do dia (às 08:00, muda em Configurações), "
               "estoque baixo, impressão com erro, tentativa fora do horário e backup. Chegam mesmo com o app fechado. "
               "Cada um só vê os assuntos que a permissão dele deixa. Ao sair do app, o aparelho para de receber."),
         ("p", "No iPhone (iOS 16.4 ou mais novo): abra o site no Safari, toque em Compartilhar (□↑) > “Adicionar à Tela de "
               "Início”, abra o OpenSAC pelo ícone novo, entre e ative em Mais > Notificações; toque em Permitir. Pelo Safari "
               "comum (sem o ícone) o iPhone não deixa receber avisos. Se não aparecer: Ajustes > Notificações > OpenSAC. "
               "O servidor da loja precisa de internet para mandar os avisos."),
         ("h", "Configurações e manual pelo celular"),
         ("p", "Só o administrador vê Configurações. Para salvar qualquer mudança lá (ou os horários de um usuário), o app "
               "pede a senha de quem está usando: toque sem querer não muda nada; feche a janelinha para desistir. "
               "“Fazer backup agora” faz a cópia no computador servidor, não no celular. Em Mais > Manual do OpenSAC "
               "abre este mesmo manual. Ao sair, o app apaga do celular o acesso e o que estava na tela.")]},
    {"id": "desempenho", "cat": "Passo a passo", "titulo": "5. Deixar o OpenSAC mais leve (PC fraco)",
     "chaves": "lento lentidao pesado travando cpu desempenho leve rapido simbolos cantos fundo",
     "blocos": [
         ("p", "O OpenSAC já vem no modo mais leve. Se algum computador estiver lento, abra o OpenSAC Fix > "
               "⚡ Desempenho e aparência."),
         ("l", ["Cantos arredondados: leve (padrão: ligado).",
                "Símbolos coloridos nos botões: leve; em PC fraco cada tela leva uns 0,1–0,3 s a mais só na 1ª vez (padrão: ligado).",
                "Imagem de fundo no menu: pesado em PC fraco (padrão: desligado)."]),
         ("dica", "“Voltar ao padrão (leve)” desfaz tudo. As mudanças valem ao abrir o OpenSAC de novo."),
         ("p", "Se mesmo assim travar, veja “2. Antivírus”: o antivírus examinando cada arquivo do programa também deixa lento.")]},
    {"id": "pagamento", "cat": "Vendas", "titulo": "Formas de pagamento, taxas e Pix",
     "chaves": "pix taxa credito debito cartao qr chave pagamento f2 crediario parcelas recebido troco resto pendente menor",
     "blocos": [
         ("p", "Valor menor que o total: o OpenSAC pergunta “Informar outra forma de pagamento?”. Sim: escolha a próxima forma "
               "(repete até completar). Não: como no original, a venda fica PENDENTE (não concluída, sem baixar estoque), com o que "
               "foi informado e o resto anotados nas observações, e a próxima venda já abre. Conclua depois em 📋 Em aberto (F4) "
               "ou, no PDV, Ctrl+O. O valor informado não entra no caixa enquanto a venda estiver pendente."),
         ("p", "Pagamento dividido: digite em “Valor nesta forma” (ou, no dinheiro, o valor entregue) menos do que falta e tecle "
               "Enter. A parte fica lançada no alto da janela e você escolhe a próxima forma: Pix + dinheiro, Pix de duas pessoas, "
               "cartão + crediário… Ctrl+Z desfaz a última parte. Cada parte entra no relatório da sua forma, e a venda "
               "aberta mostra tudo em Consultas > Formas de pagamento desta venda."),
         ("p", "Em Ferramentas > Configurações gerais > “Pagamento dividido” você escolhe: Igual ao original (o que já vem marcado: "
               "várias formas, mas só um crediário e sempre no nome do cliente da venda), Livre (vários crediários; e, quando o "
               "pagamento está dividido, “Outro cliente” põe aquela parte na conta de outra pessoa) ou Desligado (uma forma só por venda)."),
         ("p", "Na venda, F2 abre a janela de pagamento. A taxa do cartão é somada ao total (quem paga a taxa é o cliente) e fica registrada na venda."),
         ("img", "pix", 700, [(28, 114, 106, 36), (28, 182, 188, 36)],
          ["Taxas em % de cada forma. Crédito vem com 5%, débito e Pix com 0", "Dados do Pix: chave, nome de quem recebe e cidade"]),
         ("h", "Pix"),
         ("p", "Com a chave, o nome e a cidade preenchidos, a janela mostra um QR Code para o cliente pagar. É um Pix estático: "
               "o valor vai no QR, mas o sistema não consegue saber sozinho se o dinheiro entrou. Você confere no app do banco e confirma na tela."),
         ("p", "Confirmação automática precisa de um provedor de pagamento com API (cobrança dinâmica). Não está pronta."),
         ("h", "Crediário"),
         ("p", "Gera parcelas mensais para o cliente. Precisa de cliente cadastrado e respeita o limite de crédito dele.")]},
    {"id": "regras", "cat": "Vendas", "titulo": "Regras da venda: sem estoque, desconto máximo, juros, casas decimais",
     "chaves": "estoque negativo desconto maximo juros atraso casas decimais vendedor obrigatorio regras configuracoes",
     "blocos": [
         ("img", "config_geral", 700, [(28, 358, 400, 24), (253, 380, 90, 38), (270, 428, 76, 34), (228, 470, 90, 38)],
          ["Vender sem estoque", "Desconto máximo por item (%)", "Casas decimais do preço unitário", "Juros por atraso (% ao mês)"]),
         ("l", ["Vender sem estoque (desligado): deixa vender mesmo com estoque zero; o estoque fica negativo e volta ao certo quando você lança a compra. Útil quando a mercadoria chegou e a nota ainda não foi lançada.",
                "Desconto máximo por item: limite em %. Com 10, um desconto de 20% é recusado. 100 = sem limite.",
                "Casas decimais: 3 ou 4 servem para preço por grama (ex.: R$ 0,125). Só o preço unitário usa essas casas; totais ficam sempre com 2.",
                "Juros por atraso: % ao mês cobrado nas contas atrasadas criadas depois de mudar. 0 = sem juros.",
                "Exigir vendedor: sem vendedor escolhido, a venda não conclui (como no original)."])]},
    {"id": "embalagens", "cat": "Vendas", "titulo": "Embalagens (caixa, fardo, venda por grama)",
     "chaves": "embalagem caixa fardo unidade grama kg mortadela fator estoque",
     "blocos": [
         ("p", "Um produto tem uma unidade-base, que é a do estoque (ex.: grama). Embalagens são outras formas de vender o mesmo produto: "
               "TUBO = 3000 g, CAIXA = 18000 g. Você informa quantas unidades-base cabem em cada uma (o “fator”)."),
         ("l", ["Ao vender 1 caixa, o estoque baixa 18000 g.", "Cada embalagem pode ter preço próprio; sem preço, vale preço da unidade × fator.",
                "Na compra, dá para comprar em caixa e o estoque entra em gramas."])]},
    {"id": "balanca", "cat": "Vendas", "titulo": "Código de barras e etiqueta de balança",
     "chaves": "balanca etiqueta codigo barras leitor ean peso valor 2",
     "blocos": [
         ("p", "O leitor de código de barras funciona como um teclado: ele digita o código e dá Enter. Na venda, código exato + Enter adiciona o item na hora."),
         ("p", "Etiqueta de balança é um código de 13 dígitos que começa com 2: 2 CCCCC XXXXX D. CCCCC é o código do produto e XXXXX é o peso em gramas "
               "(modo peso) ou o valor em centavos (modo valor). Ligue em Configurações > Geral > Outras opções > Etiqueta de balança. "
               "Se a sua balança usa outro formato, escreva a máscara dela no lugar (13 posições começando com 2: C = código, "
               "T = total, P = peso; ex.: 2CCCCCTTTTTTD), como no original."),
         ("dica", "O código do produto no cadastro precisa ser o número que a balança imprime (zeros à esquerda não importam).")]},
    {"id": "impressao", "cat": "Impressão", "titulo": "Papéis, margens e impressoras",
     "chaves": "impressao papel margem bobina 80 58 a4 meia folha impressora cupom termica recibo pedido",
     "blocos": [
         ("img", "impressao", 700, [(28, 98, 140, 24), (28, 239, 290, 38), (363, 239, 90, 38), (28, 406, 236, 38)],
          ["Mostra as impressoras que o computador reconhece", "Papel do pedido da venda", "Margem das folhas (só A4 e meia folha)", "Papel do recibo"]),
         ("l", ["Bobina 80 mm é o cupom mais comum em PDV (imprime em cerca de 72 mm). Bobina 58 mm imprime em cerca de 48 mm.",
                "A4 e meia folha usam a margem escolhida. Impressoras costumam cortar até 5 mm da borda; 15 mm é seguro.",
                "Em bobina o papel é contínuo: o pedido sai do tamanho do conteúdo, sem desperdício.",
                "Cada impressora instalada pode ter driver com tamanho próprio. O programa só dá um palpite pelo nome: confirme o papel nestas opções."])]},
    {"id": "etiquetas", "cat": "Impressão", "titulo": "Etiquetas em grade (várias por folha)",
     "chaves": "etiqueta grade folha colunas linhas posicao comecar margem espaco previa numero frente topo",
     "blocos": [
         ("img", "etiquetas", 1120, [(750, 72, 346, 38), (750, 140, 90, 40), (750, 278, 90, 38), (772, 515, 250, 300), (182, 52, 308, 38)],
          ["Papel: folha A4 ou etiqueta de rolo (40×25, 60×40, 100×50 mm)", "Colunas e linhas: quantas etiquetas cabem na folha",
           "Começar na etiqueta nº: para aproveitar uma folha usada pela metade", "Prévia: cada quadradinho tem um número; os verdes serão impressos",
           "Desenho da etiqueta: só texto, ou um desenho do editor (com código de barras)"]),
         ("p", "Você diz quantas colunas e linhas cabem, a margem e o espaço entre elas, e o tamanho de cada etiqueta sai da conta, sem sobrar papel."),
         ("h", "Folha comprada pronta"),
         ("p", "Botão “Medidas exatas…”: copie da embalagem a margem de cima, o espaço entre as linhas e o tamanho da etiqueta. "
               "O que ficar vazio o OpenSAC calcula. Também dá para usar uma folha de outro tamanho."),
         ("h", "Adicionar várias de uma vez"),
         ("p", "Botão “Adicionar várias”: todos os produtos (ou todas as pessoas) da lista, os produtos de uma compra (com a quantidade comprada) "
               "ou os aniversariantes de um mês. “Excluir tudo” esvazia a folha. Na lista de Compras, Relatórios ▾ > Etiquetas dos produtos faz o mesmo."),
         ("h", "Usar o modelo que já existe no Tecnobyte"),
         ("p", "Botão “Abrir do Tecnobyte…”: escolha o arquivo .lpr (fica na pasta Config do SAC). Ele vira um desenho do OpenSAC, "
               "com a folha já nas mesmas medidas. O arquivo do SAC não é alterado."),
         ("h", "Folha usada pela metade"),
         ("p", "Se já imprimiu as etiquetas 1 a 4 e quer continuar, coloque 5 em “Começar na etiqueta nº”. Os números da prévia são os mesmos que você usa aqui."),
         ("h", "Qual lado da folha?"),
         ("p", "No alto da folha impressa e da prévia há um texto pequeno e bem claro: “topo da folha · frente (lado impresso)”. "
               "Para imprimir de novo na mesma folha, o texto precisa ficar para cima e do lado que a impressora imprime."),
         ("dica", "Teste sempre em papel comum antes: coloque a folha de teste contra a luz com a folha de etiquetas e confira se alinham.")]},
    {"id": "editor", "cat": "Impressão", "titulo": "Editor de etiquetas (arrastar e soltar)",
     "chaves": "editor layout cupom bobina pedido desenho etiqueta arrastar codigo barras preco nome texto salvar carne promissoria recibo",
     "blocos": [
         ("img", "editor", 1040, [(70, 12, 328, 38), (143, 190, 370, 94), (656, 268, 340, 110), (655, 462, 240, 135)],
          ["Desenhos prontos e os seus; Salvar como… cria um novo", "Clique para escolher um item, arraste para mover e puxe o quadradinho do canto para mudar o tamanho",
           "Adicionar itens: nome, preço, código, referência, localização, data, código de barras e texto livre", "Medidas e tamanho da letra do item escolhido, em milímetros"]),
         ("l", ["Os desenhos prontos não se apagam; para mudar um, use Salvar como… com outro nome.",
                "Os desenhos ficam no servidor, então aparecem em todos os computadores.",
                "O desenho se ajusta ao tamanho da etiqueta da grade, então o mesmo desenho serve em folhas diferentes.",
                "“Gerar PDF de teste” abre uma folha de exemplo com dados de mentirinha.",
                "Cupom da bobina: escolha “Cupom bobina 80 mm” (ou 58 mm), arraste cada informação (empresa, logo, venda, vendedor, itens, total…), "
                "salve com outro nome e clique em “Usar este layout”. “Voltar ao modelo padrão” desfaz.",
                "Carnê, promissória e recibo: escolha “Carnê (modelo)”, “Promissória (modelo)” ou “Recibo (modelo)”, arraste os campos, "
                "salve com outro nome e clique em “Usar este layout”. O tamanho é o de UMA ficha: na impressão cabem quantas fichas "
                "a folha (A4, Carta ou personalizada, em Configurações locais) comportar, com linhas de corte entre elas.",
                "Nas fichas o tamanho é fixo: o texto que não couber no quadro é cortado. Aumente o quadro ou diminua a letra.",
                "Ajuste fino: clique no item e use as setas do teclado para mover meio milímetro; Shift + setas muda o tamanho. "
                "Linhas finas também se pegam com o clique (há uma folguinha em volta).",
                "“Para”: diz para que serve o desenho (etiqueta de produto, de cliente, cupom, carnê, promissória ou recibo) "
                "e muda os campos que aparecem para adicionar.",
                "No cupom a lista de itens e os textos crescem sozinhos: o que está embaixo desce junto, então o rolo sai do tamanho certo."])]},
    {"id": "backup", "cat": "Backup", "titulo": "Programa de backup (fazer, restaurar, automático, excluir a empresa)",
     "chaves": "excluir apagar empresa conta zerar recomeçar limpar dados backup restaurar cópia automatico senha criptografia fbk bkp zip hora pasta original tecnobyte unico arquivo so dois",
     "blocos": [
         ("p", "O backup tem programa próprio, separado do sistema, como no original. Abra pelo atalho OpenSAC Vault ou em Ferramentas > Backup. "
               "Ele funciona mesmo com o sistema aberto. Nos passos de e-mail e FTP, o botão Testar confere os dados na hora."),
         ("img", "backup_auto", 620, [(243, 95, 80, 36), (35, 155, 437, 36), (36, 208, 260, 22), (22, 293, 79, 40)],
          ["Hora do backup automático (HH:MM), uma vez por dia, feito pelo servidor", "Pasta: caminho completo, no computador do servidor (pode ser um pen-drive ou pasta da rede)",
           "Senha: o backup fica protegido. Sem a senha ele não abre; guarde-a em lugar seguro", "Salvar grava as opções"]),
         ("h", "Nos terminais"),
         ("p", "O programa de backup só existe no servidor, onde ficam os dados. No terminal, Ferramentas > Backup pede a cópia e o "
               "servidor faz na hora, na pasta dele. Se já houver uma da última hora, ele avisa que não precisa de outra (o administrador pode pedir sempre)."),
         ("h", "Fazer e restaurar"),
         ("l", ["Fazer cópia: escolha o banco e para onde vai (pasta, nuvem, e-mail ou FTP); sai um arquivo .zip já conferido. Pode ser com o sistema aberto.",
                "As pastas e os servidores ficam lembrados neste computador. A senha do e-mail e do FTP não: digite na hora.",
                "Restaurar: antes, feche o OpenSAC em todos os computadores e pare o servidor. Com o banco em uso a restauração não começa.",
                "A cópia é aberta e conferida à parte. Só depois ela entra no lugar do banco atual, que fica guardado ao lado. Se algo falhar, nada muda.",
                "Backup feito pelo Tecnobyte (.bkp) não se restaura por aqui: use “Importar do Tecnobyte”."]),
         ("h", "Excluir a empresa deste computador"),
         ("l", ["Serve para apagar tudo e começar outra empresa, ou para não deixar dados neste computador.",
                "Feche o OpenSAC em todos os computadores, pare o servidor, abra o programa de backup e escolha “Excluir a empresa deste computador”.",
                "Confira o nome da empresa, escolha a pasta da cópia, digite EXCLUIR e conclua. A cópia é feita e conferida antes; se ela falhar, nada é apagado.",
                "Ao ligar o servidor de novo, o OpenSAC abre vazio (usuário ADM, senha 12345). Para voltar atrás, restaure a cópia.",
                "O banco do Tecnobyte não é mexido: só a ligação com ele é desfeita."]),
         ("h", "Um arquivo só para os dois programas"),
         ("l", ["Vem desligado. Marque “Um arquivo só, que também restaura no Tecnobyte” ao fazer a cópia ou no backup automático.",
                "O arquivo termina em “(OpenSAC e Tecnobyte).bkp”. No Tecnobyte, restaure pelo Tecnobyte Backup. No OpenSAC, use Restaurar: volta tudo, igual estava.",
                "Precisa do backup do Tecnobyte que foi importado aqui (o programa guarda uma cópia ao importar; se faltar, clique em Escolher…) e do Firebird do SAC neste computador.",
                "Demora alguns minutos. No automático é feito em segundo plano, com pouca força, para não deixar os caixas lentos: escolha uma hora com a loja fechada.",
                "Se a parte do Tecnobyte falhar, sai a cópia “(so OpenSAC)” e chega um aviso no celular (se os avisos estiverem ligados).",
                "Com a opção ligada, ao pedir o backup pelo terminal ou pelo celular você escolhe: o completo (OpenSAC e Tecnobyte) ou o rápido, só do OpenSAC. O completo segue no servidor enquanto você trabalha.",
                "Usa só o OpenSAC? Deixe desligado: a cópia normal já leva tudo do OpenSAC.",
                "Com senha, só a parte do OpenSAC fica protegida: a do Tecnobyte tem de ficar aberta para ele conseguir ler."]),
         ("h", "Importar do Tecnobyte"),
         ("l", ["Escolha o backup do Tecnobyte SAC (.bkp). É criado um banco NOVO do OpenSAC com pessoas, produtos, tabelas de preço, "
                "vendas (com o mesmo número) e o crediário com as baixas. O backup original não é alterado.",
                "Cadastros “CANCELADO” do original entram inativos, com o nome usual junto (de quem era a conta)."]),
         ("h", "Exportar para o Tecnobyte (voltar para o original)"),
         ("l", ["Escolha o último backup do Tecnobyte (o que foi importado), o banco do OpenSAC e o nome do novo backup.",
                "Sai um .bkp que o Tecnobyte Backup restaura, com tudo que o original sabe guardar: vendas (com o mesmo número), "
                "parcelas e recebimentos, pessoas, produtos, tabelas e promoções, compras e contas a pagar, devoluções, perdas, ajustes, "
                "inventários, orçamentos, cheques, banco, estoque e configurações.",
                "O caixa vai para uma conta bancária à parte, “CAIXA OPENSAC”: abertura, sangria, suprimento e fechamento, com data, valor e a "
                "observação (até 50 letras). O fechamento zera a conta, e ela não entra em contas a receber. Ao importar de volta, vira caixa de novo.",
                "A devolução estornada vai como cancelada, com “ESTORNADA NO OPENSAC” na observação. Ao importar de volta, aparece como estornada.",
                "O que só existe no OpenSAC vai para lugares que o Tecnobyte mostra e que não mexem em estoque nem em contas: as listas de "
                "pedido aparecem em Orçamentos (“LISTA DE PEDIDO OPENSAC”); o histórico de quem fez o quê e as embalagens aparecem na conta "
                "“HISTORICO OPENSAC” do Movimento bancário, com valor zero. O resto (boletos, detalhes do caixa, textos compridos) vai guardado junto, sem aparecer. Senhas e chaves nunca vão. Ao importar de volta, tudo retorna para o lugar dele.",
                "O backup do Tecnobyte e o banco do OpenSAC não são alterados: pode exportar quantas vezes quiser, sempre com o MESMO backup que foi importado.",
                "Se o backup escolhido não for o que foi importado, o programa avisa e não exporta (evita misturar dados).",
                "No fim o programa confere estoque, contas em aberto, saldo do banco e total das vendas, e diz se tudo bateu.",
                "Precisa do Firebird do SAC no computador (o servidor do SAC já tem)."]),
         ("dica", "Faça a restauração com o sistema fechado em todos os computadores. Depois de voltar para o original, não use o "
                  "OpenSAC e o original ao mesmo tempo: um não vê o que o outro fez até a próxima importação/exportação.")]},
    {"id": "temas", "cat": "Aparência", "titulo": "Temas, fundo e cores",
     "chaves": "tema cor fundo aparencia roxo verde personalizado",
     "blocos": [
         ("p", "Em Configurações > Geral > Aparência você escolhe o tema (OpenSAC, Oceano, Petróleo, Grafite, Violeta e mais dez cores prontas), "
               "o fundo das janelas (verde suave, branco ou cinza) e, em “Personalizado”, a cor principal e a do cabeçalho com a roda de cores do sistema. "
               "Vale quando você abrir o programa de novo, só neste computador.")]},
    {"id": "geral", "cat": "Começando", "titulo": "Como o OpenSAC funciona (visão geral)",
     "chaves": "geral inicio comecar menu ajuda manual solucionador erro problema",
     "blocos": [
         ("p", "Na tela inicial cada ícone abre uma área: Vendas, Compras, Cadastros (clientes, fornecedores, vendedores, produtos), "
               "Contas, Estoque, Relatórios, Etiquetas, Configurações e outras. Em toda janela, o ❓ Ajuda no canto de cima abre o tópico daquela tela "
               "e F1 mostra as teclas."),
         ("l", ["Deu algum erro? Aparece a janela de erro com o código, “Abrir solucionador” (testa servidor, rede e banco) e “Pesquisar na internet”.",
                "Dúvida de como fazer algo: ❓ Ajuda em qualquer tela, ou o ícone Manual do usuário no menu."])]},
    {"id": "vendas_lote", "cat": "Vendas", "titulo": "Pedidos diversos e Romaneio de carga e entrega",
     "chaves": "pedidos diversos varios pedidos imprimir de uma vez romaneio carga entrega motorista rota",
     "blocos": [
         ("p", "Na tela de Vendas, menu Relatórios. Escolha o período e, se quiser, vendedor, grupo de clientes, localidade e UF (vazio = todos). Só entram vendas concluídas; orçamentos e estornadas ficam de fora."),
         ("l", ["Sem os valores (só o que foi levado): imprime sem preço nem total, para entregar ou conferir. Numa venda só, está em Vendas > Relatórios > Pedido sem os valores.",
                       "Produto repetido na venda pode sair numa linha só: Configurações gerais > Vendas (pedido) e Orçamentos.",
                       "Pedidos diversos…: todos os pedidos do filtro num PDF só, cada um numa folha, no papel do pedido (Configurações locais).",
                "Romaneio de carga e entrega…: uma entrega por venda, em ordem de cidade e bairro, com cliente, endereço, telefone, itens, valor e linha para quem recebe assinar; no fim, a CARGA com o total de cada produto e a linha do motorista."])]},
    {"id": "atualizar", "cat": "Configurações", "titulo": "Atualizar o OpenSAC (sem reinstalar)",
     "chaves": "atualizar atualizacao versao nova arquivo opensac-atualizacao servidor terminal voltar versao anterior github repositorio token",
     "blocos": [
         ("p", "Correções e novidades chegam num arquivo .opensac-atualizacao. Não precisa reinstalar nem recompilar."),
         ("l", ["No computador do servidor: Ferramentas > Atualizar o OpenSAC… > Aplicar arquivo de atualização… e escolha o arquivo. O servidor liga de novo sozinho na versão nova e o programa reabre.",
                "Nos outros computadores: ao entrar, o OpenSAC avisa que o servidor tem versão mais nova e atualiza sozinho (ou use “Pegar a atualização do servidor”).",
                "O arquivo é conferido pela assinatura digital: se foi alterado ou não é do OpenSAC, nada é instalado.",
                "Deu problema? “Voltar à versão anterior”. Se o programa nem abrir, abra pelo atalho com --sem-atualizacao (usa o código do instalador).",
                "Ajuda > Sobre mostra a versão em uso."]),
         ("p", "Aviso automático: com o OpenSAC aberto no computador do servidor, ele olha de 15 em 15 minutos se saiu versão nova "
               "(precisa de internet). Saiu: “Deseja atualizar agora?”. Com Sim, ele baixa, confere, instala, liga o servidor de novo e reabre o "
               "programa em cerca de um minuto; os outros computadores e os celulares entram de novo. Com Não, pergunta só no outro dia ou ao "
               "abrir o programa. No meio de uma venda ele espera. Para desligar: desmarque “Avisar quando sair versão nova”."),
         ("p", "Repositório próprio (opcional): as atualizações podem ficar num repositório privado. No computador do servidor, "
               "“Configurar GitHub” pede o repositório (dono/nome) e um token só de leitura, que fica só naquele computador "
               "(não vai no banco, no backup nem na exportação). Se ele falhar, vale a página pública. "
               "Os terminais continuam pegando do servidor."),
     ]},
    {"id": "busca_produto", "cat": "Vendas", "titulo": "Busca enquanto digita: produto, cliente e vendedor (autocompletar)",
     "chaves": "busca produto cliente vendedor pessoa nome cpf telefone autocompletar sugestoes lista suspensa digitar codigo descricao alt seta baixo procurar localizar mais vendido promocao estoque",
     "blocos": [
         ("p", "Em todo campo de produto (Vendas, PDV, Compras, Estoque, Devolução e Listas) basta digitar parte do código ou da descrição: "
               "abre uma lista com Código, Descrição, Preço e Estoque. O pedaço digitado aparece em negrito."),
         ("l", ["Só números: vem primeiro o código exato, depois o código de barras, depois os códigos que começam com o número.",
                "Letras: primeiro as descrições que começam com o texto, depois as que têm a palavra no meio. Dá para digitar pedaços de duas palavras (ex.: “re co” acha Refrigerante Cola).",
                "Empate: o produto mais vendido nos últimos 6 meses vem primeiro.",
                "Preço em laranja = produto em promoção. Linha cinza = sem estoque.",
                "Setas ↑/↓ andam na lista; passando do último, a lista rola e traz os próximos. Enter ou clique escolhe; Esc fecha.",
                "Alt+↓ abre a tela de pesquisa de produto, como no original (campo, tipo de busca e texto; Enter ou duplo clique escolhe).",
                "Ctrl+↓ mostra todos na própria lista: com o campo vazio, todos os produtos; com texto, todos os que batem. A linha “+N produtos” faz o mesmo ao clicar.",
                "Configurações locais > Produtos: procurar por código e descrição juntos, só código ou só descrição; e desligar a lista em colunas (volta à lista simples).",
                "Cliente e vendedor (Vendas e PDV): no campo do código dá para digitar também o nome, o nome usual, o CPF/CNPJ ou o telefone. Abre a lista Código | Nome | CPF/CNPJ | Telefone; cliente com conta vencida aparece em vermelho. Enter escolhe; nome digitado e não escolhido volta ao que estava. Alt+↓ ou … abre a tela Localizar, como no original; Ctrl+↓ lista todos. Desliga em Configurações locais > Pessoas."]),
     ]},
    {"id": "vendas", "cat": "Vendas", "titulo": "Tela de vendas (número, vendedor, guardar, fechar)",
     "chaves": "venda vendas pendentes f4 guardar fechar em aberto vendedor numero codigo tabela de preco estornar localizar orcamento",
     "blocos": [
         ("l", ["Nº da venda: o número já aparece ao abrir a venda. O sistema nunca repete nem reaproveita número, mesmo se uma venda for apagada.",
                "Vendedor: é obrigatório. Sem escolher o vendedor não dá para lançar produto nem concluir. Se não existir nenhum, cadastre em Vendedores.",
                "Ao clicar em Vendas, se houver vendas não concluídas aparece a lista (também com F4): escolha uma com as setas e Enter, ou “＋ Venda em branco”.",
                "Salvar (Ctrl+S): guarda a venda como não concluída, sem mexer no estoque nem criar contas. Reabra por 📋 Em aberto ou F4.",
                "Fechar com itens na tela pergunta: Deixar pendente (fica guardada, F4), Descartar ou Voltar. Vale também no PDV, ao abrir outra venda e ao sair do programa.",
                "Venda pendente reaberta: se nada mudou, fecha sem perguntar e continua pendente. Se mudou, dá para deixar pendente com as mudanças (mesmo número) ou descartar só as mudanças: a venda não se perde.",
                "Importar orçamento: avisa os produtos sem estoque e pergunta se o orçamento deve ser excluído. Sim: ele sai da lista quando a venda for concluída. Não: continua aberto para usar de novo.",
                "Preço combinado: o orçamento que vira venda mantém o preço que foi dado, mesmo se o produto mudou de preço. Para usar o de hoje: Aplicar preços atuais. Ao clonar, se algum preço mudou, o programa pergunta.",
                "Preço diferente da tabela: quem não tem a permissão “Confirmar venda com preço diferente da tabela” vê a lista ao concluir e precisa da autorização de quem tem. Para o aviso aparecer sempre: Configurações locais > Vendas.",
                "Barra de desenhos (como no original; o nome aparece ao passar o mouse): primeira, anterior, próxima, última, inserir, excluir, editar, salvar, cancelar, atualizar, localizar, filtrar, ordenar itens, concluir, estornar o fechamento, pedido na tela e imprimir. O que não serve no momento fica apagado.",
                "Tabela e Situação aparecem em caixinhas no alto. Trocar a tabela de preço: F7 ou Opções.",
                "… ao lado de Vendedor e de Cliente: abre o Localizar com filtro por nome, nome usual, CPF/CNPJ, inscrições, identidade, telefones ou e-mail, e o jeito de comparar (começa com, igual a, termina com, contém, contém as partes).",
                "Duplo clique num item abre a ficha daquele produto; em área vazia abre o cadastro de produtos.",
                "Itens pelo teclado: a última linha da lista é onde se digita o próximo produto (código, Un., Qtd, Desconto; Tab passa entre eles). "
                "↑ sobe para os itens; numa linha, → / ← abrem as caixas Código, Un., Qtd e Desconto; dentro delas Tab, → e ← passam de uma "
                "para outra, ↑ e ↓ trocam de linha, Enter confirma e Esc desiste. Enter direto na linha abre a Qtd. Vale também no PDV.",
                "Prefere o quadro separado “Adicionar produto”? Ligue em Configurações locais > Vendas.",
                "Desconto do item: como no original, é em %: digite 15 para 15%. Para dar em reais, digite R$ 2,50. Em Configurações locais > Vendas, "
                "“Desconto do item em R$” inverte: 15 vira R$ 15,00 e 15% continua sendo porcentagem.",
                "Cartões no rodapé: Subtotal (antes do desconto), Desconto, TOTAL, Recebimentos (o que o cliente entregou), Resto (o que "
                "ainda falta receber, numa venda pendente), Troco e "
                "Total devolvido (o que já voltou desta venda pela tela de Devolução).",
                "✓ Finalizar (F2): escolhe a forma de pagamento e conclui.",
                "✕ Fechar: fecha a tela. Se houver itens ainda não concluídos, pergunta se guarda, descarta ou volta.",
                "Estornar: desfaz uma venda concluída (devolve ao estoque e cancela as contas).",
                "Menu da tela (Registro, Ferramentas, Opções, Consultas, Relatórios): reúne tudo em um só lugar, com a tecla de cada ação.",
                "Leitor de código de barras: pode ler com o cursor em QUALQUER campo (cliente, vendedor, observações…). O sistema reconhece pelo ritmo da leitura, tira o código do campo e lança o produto na venda (quantidade 1, ou a do campo se o cursor estava em Produto/Quantidade). Se o código não existir, avisa. Dá para desligar em Configurações > Vendas.",
                "F6 excluir item pelo código de barras · F8 desconto no total (R$ ou %, repartido entre os itens) · Opções > Aplicar preços atuais atualiza uma venda guardada há tempo.",
                "F9 cadastro do cliente · F10 cadastro do vendedor · F11 consultar preços (escolha o critério: tudo, código, barras, referência, descrição, fabricante ou grupo; Localizar sem texto lista todos os ativos; promoção vigente aparece no lugar do preço, em outra cor) · Consultas > Contas do cliente.",
                "Relatórios: pedido em folha, meia folha, bobina 80 ou 58 mm; promissórias, duplicatas e carnê da venda aberta (precisa ter parcelas)."])]},
    {"id": "formularios", "cat": "Financeiro", "titulo": "Recibo, promissória, duplicata e carnê",
     "chaves": "recibo promissoria duplicata carne documento imprimir parcela titulo cliente pdf avulso avulsa",
     "blocos": [
         ("l", ["Ferramentas > Recibo, promissória, duplicata e carnê: escolha o cliente, marque a parcela e clique em Gerar PDF (ou Enter).",
                "Recibo: só de parcela já paga. Promissória e duplicata: da parcela marcada, ou de todas as parcelas da venda se a caixa estiver marcada.",
                "Carnê: todas as parcelas da venda, em tiras para destacar. Só existe para parcela que veio de uma venda a prazo.",
                "Dados do emitente e do cliente saem do cadastro: preencha endereço e CPF/CNPJ do cliente para o documento sair completo.",
                "Também dá para gerar pela tela de Vendas, menu Relatórios, com a venda aberta.",
                "Digitar avulso…: recibo, promissória ou duplicata sem parcela nenhuma, digitando os dados na hora (nada é gravado). Se um cliente estiver escolhido, os dados dele já vêm preenchidos.",
                "Recibo avulso: Recebimento (a empresa recebeu de alguém), Pagamento (alguém recebeu da empresa) ou Outro (escreva quem recebe)."])]},
    {"id": "cartoes", "cat": "Financeiro", "titulo": "Cartões e Pix (crédito, débito, Pix)",
     "chaves": "cartao cartoes credito debito pix maquininha conferir recebido mes semana baixa juros",
     "blocos": [
         ("p", "Venda no cartão ou Pix não vira conta a receber do cliente (ele já pagou) e não tem juros. Mesmo assim fica tudo separado e organizado aqui, para você conferir com a maquininha. O sistema não precisa estar ligado à maquininha nem à operadora: você marca na mão."),
         ("l", ["Movimentação > Cartões e Pix: lista as vendas em crédito, débito e Pix de cada mês. Troque o mês com ◀ ▶ (PgUp/PgDn) e filtre por forma (crédito, débito ou Pix) e por situação.",
                "Cada venda aparece na data em que foi feita. Se você souber quantos dias sua maquininha demora para pagar, informe em Configurações > Pagamento; senão deixe 0.",
                "Crédito parcelado em mais de uma vez gera uma linha por parcela, de 30 em 30 dias.",
                "Quando conferir no extrato/maquininha, selecione as linhas (Ctrl/Shift para vários) e clique em “Marcar selecionados”, ou use “Marcar o mês todo” / “Tudo que já venceu”. “Desfazer” volta para “falta marcar”. Pix já vem como recebido.",
                "Vermelho: passou do vencimento e ainda não foi marcado. Verde: já marcado.",
                "A aba “Mês a mês” compara os últimos 12 meses: vendido em crédito, débito e Pix, taxa da maquininha (se informada), total, quanto já foi conferido e quanto falta.",
                "Imprimir…: relatório do mês em PDF/CSV. Para listar vendas por forma de pagamento (várias de uma vez), use Relatórios > Vendas no cartão, Pix, crediário…",
                "Vendas feitas antes desta função: os últimos 90 dias aparecem sozinhos; use “Tudo que já venceu” para limpar o que já conferiu.",
                "Estornar a venda tira as linhas dela daqui."])]},
    {"id": "cartoes_sem_plano", "cat": "Financeiro", "titulo": "Cartões sem plano",
     "chaves": "cartao sem plano bandeira administradora taxa prazo maquininha resolver gerar contas",
     "blocos": [
         ("p", "Mostra as vendas no cartão, ainda a receber, em que ninguém escolheu a bandeira. Aqui você escolhe para várias de uma vez."),
         ("l", ["Movimentação > Conciliação de cartões e Pix > “Sem plano…”.",
                "Escolha os pagamentos (Ctrl ou Shift para vários): só do mesmo tipo e com o mesmo número de parcelas.",
                "Escolha a bandeira e, se quiser, a administradora. “Cadastrar plano…” abre o cadastro de bandeiras.",
                "“Gerar contas” (F2) refaz os repasses com a taxa e o prazo da bandeira. O preço da venda não muda.",
                "Com “Taxa e prazo por bandeira” ligado, o programa avisa ao abrir a tela de cartões. Desligado, vale a taxa geral."])]},
    {"id": "codigos", "cat": "Cadastros", "titulo": "Bancos, Unidades federativas e NCM",
     "chaves": "banco bancos compensacao uf unidade federativa estado sigla ibge ncm codigo fiscal",
     "blocos": [
         ("p", "Cadastros > Bancos, Unidades federativas e NCM: código e nome. Já vêm com os mais comuns (bancos, as 27 UFs com o código do IBGE e alguns NCM); inclua, altere ou exclua o que precisar."),
         ("l", ["Banco: código de compensação de 3 dígitos (ex.: 001 Banco do Brasil).",
                "UF: sigla de 2 letras, nome, código do IBGE e país.",
                "NCM: 8 dígitos e a descrição. Pode digitar com ou sem pontos. Confira o código na tabela oficial da Receita antes de usar na nota fiscal.",
                "Procurar: digite parte do código ou do nome; a lista mostra só o que bate.",
                "No cadastro de Produtos, o “…” do campo NCM (ou F4 nele) abre esta lista para escolher: duplo clique ou Enter põe o código no produto."])]},
    {"id": "consultas_produto", "cat": "Cadastros", "titulo": "Produtos: consultas e relatórios de estoque",
     "chaves": "ultimas compras movimentacao estoque alteracao manual ajuste motivo tabela de precos estoque sintetico analitico margem custo venda",
     "blocos": [
         ("p", "No cadastro de Produtos, menus Consultas e Relatórios:"),
         ("l", ["Opções > Zerar estoque: põe zero no estoque de um grupo, de um fabricante ou de todos; pede confirmação e fica registrado.",
                "Opções > Criar códigos de barras (GTIN): dá um código interno (começa com 2) a cada produto que está sem, para imprimir em etiqueta.",
                "Opções > Assistente para desativar produtos: lista os que estão sem estoque e parados há tantos dias; marque e desative.",
                "Opções > Alterar margem: refaz o preço de venda pelo custo, com margem (sobre a venda) ou markup (sobre o custo), e mostra um exemplo antes.",
                "Relatórios > Estoque médio e sugestão de compra: o que entrou e saiu no período, a média por mês e quanto comprar para o próximo.",
                "Consultas > Sugestão de compra: (o que vendeu no período ÷ dias do período) × dias que você quer suprir − estoque. Mostra só o que precisa comprar.",
                "Relatório de estoque: a coluna Comprar diz quanto falta para chegar ao estoque mínimo.",
                "Duplo clique num produto (venda, orçamento, PDV, compra, devolução, consulta de preços…) abre o cadastro nele. Nas listas em que o duplo clique já edita a linha (inventário, promoções, tabelas de preços), use o botão direito > Cadastro do produto.",
                "Ctrl+L localiza a qualquer momento, também com o produto novo em branco. Se houver algo digitado e não salvo, o programa pergunta antes de descartar.",
                "Últimas vendas (F6): data, cliente, vendedor, quantidade e preço. Duplo clique abre a venda.",
                "Últimas compras (F7): as compras concluídas do produto, com fornecedor, quantidade e custo. Mostra custo, então pede quem pode editar produtos (ou a autorização de um supervisor).",
                "Movimentação de estoque: tudo que entrou e saiu do produto — vendas, compras, devoluções, perdas/consumo/doação e alterações manuais —, com o documento de origem.",
                "Alteração manual de estoque: cada correção feita pelo F5, pela entrada de embalagens ou pelo inventário, com antes, depois, usuário e motivo. Sem produto escolhido, lista a de todos.",
                "Tabela de preços…: agrupar por grupo ou fabricante, só de um grupo/fabricante, até 5 tabelas de preço lado a lado (como no original; para mais, ligue em Configurações gerais > Relatórios) e o estoque, se quiser.",
                "Estoque…: quantidade e valor a preço de custo. Estoque sintético…: escolha custo ou venda. Estoque analítico…: custo, venda, margem e totais por produto.",
                "Os relatórios abrem na janela de Relatórios: dá para imprimir, salvar em PDF ou exportar.",
                "Opções > Alterar preços…: reajusta em % (negativo baixa) o preço de venda, o de custo ou os dois, de todos os produtos ou só de um grupo/fabricante. Pede confirmação; vendas já feitas não mudam.",
                "Opções > Alterar comissão…: põe a mesma comissão (%) nos produtos do filtro (grupo, fabricante, parte do código ou da descrição); filtro em branco = todos."])]},
    {"id": "consultas_cliente", "cat": "Cadastros", "titulo": "Clientes: consultas e relatórios",
     "chaves": "aniversariantes aniversario historico do cliente clientes com vendas sem vendas enderecos maiores clientes ranking",
     "blocos": [
         ("p", "Na tela de Pessoas (clientes), menus Consultas e Relatórios. Tudo abre na janela de Relatórios, já pronto para imprimir, salvar em PDF ou exportar:"),
         ("l", ["Aniversariantes…: escolha o mês; lista por dia, com telefone e a idade que a pessoa faz.",
                "Histórico do cliente: resumo do cliente na tela — quantas vendas, total comprado, valor médio, maior venda, primeira e última compra, contas em aberto, vencidas e recebidas (e quantas com atraso).",
                "Clientes com vendas… / Clientes sem vendas…: no período escolhido na janela de Relatórios. O “sem vendas” mostra a última compra de antes, bom para chamar o cliente de volta.",
                "Endereços…: endereço completo, bairro, cidade, UF, CEP e telefone. Maiores clientes…: ranking pelo total comprado no período, com a % de cada um.",
                "Filtros (vazio = todos os clientes ativos): grupo de clientes, localidade (cidade), UF e país.",
                "Contas a receber / pagar da pessoa abre as Contas do cliente, com o botão Receber.",
                "Relatórios > Ficha cadastral: os dados do cliente em PDF (identificação, endereço, telefones, dados do cliente, contatos, referências), com linha para assinatura.",
                "Carta de inclusão no SPC: pede o bloqueio do crédito e lista as contas vencidas em aberto. Carta de exclusão do SPC: pede o desbloqueio e lista as contas que foram pagas com atraso. Confira e assine antes de enviar."])]},
    {"id": "classificacoes", "cat": "Cadastros", "titulo": "Fabricantes e grupos de produtos",
     "chaves": "fabricante fabricantes grupo grupos produtos classificar categoria renomear juntar profissao localidade cidade pais uf unidade federativa",
     "blocos": [
         ("l", ["Cadastro > Fabricantes e Cadastro > Grupos de produtos: a lista mostra o código, cada nome e quantos produtos usam. "
                "O código é criado sozinho e não muda ao renomear.",
                "＋ Novo cria o nome antes de ter produto. Renomear (F2) troca o nome em todos os produtos de uma vez; se o novo nome já existir, os dois viram um só (bom para consertar “Coca” e “Coca-Cola”).",
                "Excluir tira o nome da lista e dos produtos que o usavam: eles continuam existindo, só ficam sem grupo/fabricante.",
                "No cadastro do produto, preencha Fabricante e Grupo com o mesmo nome da lista. Grupo e fabricante servem de filtro nas promoções e no inventário.",
                "As mesmas listas existem para as pessoas: Cadastro > Profissões, Grupos de pessoas, Localidades e Países. Renomear "
                "corrige o nome em todos os cadastros de uma vez (ex.: “Sao Paulo” → “São Paulo”).",
                "Localidades têm também UF e País: escolha a cidade e clique em UF… (F3), digite a sigla (ex.: PE); o país vem do "
                "cadastro de unidades federativas. No cadastro da pessoa, ao escolher a localidade, a UF e o país vazios se preenchem sozinhos."])]},
    {"id": "promocoes", "cat": "Cadastros", "titulo": "Promoções em lote",
     "chaves": "promocao promocoes desconto preco promocional grupo fabricante encerrar vencida produto percentual tabela periodo varias",
     "blocos": [
         ("l", ["Cadastro > Promoções: escolha um grupo e/ou um fabricante, o desconto (%) e as datas, e clique em Aplicar promoção.",
                "O mesmo produto pode ter várias promoções: uma para cada tabela de preço e para cada período (esta semana e a do mês que vem, por exemplo). "
                "Só não pode haver duas na mesma tabela com os dias se cruzando.",
                "Tabela de preço: “Preço normal” (ou PADRÃO) vale para a venda comum; escolha outra tabela para a promoção valer só nela.",
                "Promoção de um produto… (F2 cria uma nova; duplo clique na lista altera a marcada): digite o código, o desconto (%) OU o preço da promoção "
                "(um calcula o outro) e as datas inicial e final.",
                "O preço promocional vale só entre as datas; fora delas o produto volta ao preço normal sozinho. A venda já usa o preço do dia.",
                "Por segurança a promoção nunca vale para o cadastro inteiro: é preciso escolher grupo ou fabricante.",
                "A lista mostra tudo que está em promoção (vigente, futura ou vencida). Delete encerra a promoção do item marcado; “Encerrar do filtro” encerra as de um grupo/fabricante.",
                "O Solucionador avisa sobre promoções vencidas e limpa com um clique."])]},
    {"id": "inventario", "cat": "Estoque", "titulo": "Inventário de estoque (contagem)",
     "chaves": "inventario balanco contagem estoque conferir contar prateleira ajuste diferenca sobra falta",
     "blocos": [
         ("l", ["Movimentação > Inventário de estoque. ＋ Novo inventário tira uma “foto” do estoque atual: de tudo, ou só de um grupo e/ou fabricante.",
                "Conte as prateleiras: com leitor de código de barras, cada leitura soma 1; ou dê dois cliques/Enter no item e digite a quantidade.",
                "Os produtos ainda não contados ficam em branco e NÃO são alterados (a não ser que você escolha tratá-los como zero ao concluir).",
                "Concluir (F2) ajusta o estoque pela contagem. Se houve venda durante a contagem, o sistema desconta: novo estoque = contado − o que saiu depois da foto.",
                "“Só diferenças” mostra apenas o que contou diferente do sistema. Cancelar não mexe no estoque.",
                "Pode haver mais de um inventário aberto, desde que nenhum produto esteja nos dois. Escolha qual ver na lista de cima.",
                "Errou a contagem? ↶ Estornar (Shift+F2) desfaz o ajuste e reabre o inventário. As vendas feitas depois continuam valendo. "
                "Não estorna se houver outro inventário mais novo com os mesmos produtos.",
                "Se esquecer um inventário aberto, o Solucionador avisa depois de 7 dias."])]},
    {"id": "conferencia", "cat": "Estoque", "titulo": "Conferência de mercadoria",
     "chaves": "conferencia conferir mercadoria entrega recebimento leitor codigo barras bipar falta sobra",
     "blocos": [
         ("l", ["Movimentação > Conferência de mercadoria: ＋ Nova (Ctrl+Insert), escolha Compra (recebimento) ou Venda (separação/entrega) e o número.",
                "Leia o código de barras de cada produto: cada leitura conta 1. Verde = conferido, vermelho = passou do que devia, sem cor = ainda falta.",
                "Concluir (F2) guarda a conferência, mesmo com diferença. Estornar (Shift+F2) reabre. Reiniciar contagem volta tudo para zero.",
                "Muitas unidades iguais ou produto por peso? Ligue “Conferência de mercadoria: permitir digitar a quantidade” em Configurações gerais > Produtos: "
                "digite a quantidade (12 ou 0,350) antes de ler o código. Vazio conta 1, e com sinal de menos corrige.",
                "Fica tudo gravado: pode fechar no meio e continuar depois, em ◀ ▶ ou Localizar (Ctrl+L).",
                "A conferência é só uma checagem: não altera estoque nem a venda/compra. Para acertar estoque use o Inventário."])]},
    {"id": "ferramentas_lista", "cat": "Ferramentas", "titulo": "Ordenar, filtrar, contar e exportar qualquer lista",
     "chaves": "ordenar filtro personalizado filtrar mostrar todos contar registros assistente de relatorios imprimir lista exportar importar arquivo padrao campos csv excel lista tabela botao direito",
     "blocos": [
         ("p", "Em qualquer tabela do programa, clique com o botão direito (ou tecle Shift+F10) para abrir as ferramentas da lista:"),
         ("l", ["Ordenar (até 3 campos): o primeiro manda, os outros desempatam; cada um pode ser decrescente.",
                "Filtro personalizado: até 4 condições (campo, NÃO, comparação, valor), juntando com E (todas) ou OU (qualquer uma). "
                "Números, valores em R$ e datas dd/mm/aaaa são comparados como número e data.",
                "Mostrar todos: tira o filtro. O filtro continua valendo se a tela recarregar.",
                "Contar registros e Exportar para arquivo texto (CSV, abre no Excel): marque os campos que quer; exporta só o que está aparecendo.",
                "Assistente de relatórios: marque os campos e ele imprime (PDF) a lista como está na tela, com o filtro e a "
                "ordem atuais. É uma listagem simples, sem agrupamentos. Nos cadastros fica em Ferramentas (Ctrl+P)."]),
         ("p", "Nas telas em lista (Contas, Compras, Classificações, Códigos e Usuários), o mesmo menu traz o Registro: "
               "Primeiro, Anterior, Próximo e Último (Ctrl+Home, Ctrl+PgUp, Ctrl+PgDn, Ctrl+End, sobre as linhas que estão "
               "aparecendo), Novo, Alterar, Excluir e Atualizar."),
         ("p", "Nos cadastros (Pessoas e Produtos), Ferramentas > Exportar dados oferece também o arquivo padrão, para levar os "
               "cadastros a outro computador. Lá, Ferramentas > Importar dados (arquivo padrão) cria só o que ainda não existe "
               "(mesmo código, CPF/CNPJ ou nome = já existe) e não altera os cadastros que já estão lá."),
         ("p", "Ferramentas > Importar de arquivo texto (planilha): traz produtos ou pessoas de um arquivo .txt ou .csv. No Excel, use "
               "Salvar como > CSV ou Texto separado por tabulações. Dá para usar as colunas na ordem do programa original ou pôr os nomes "
               "na primeira linha, em qualquer ordem. Antes de gravar, a tela mostra o que é novo e o que já existe; os que já existem só "
               "mudam se você marcar “Atualizar os que já existem”, e coluna vazia não apaga nada. O estoque não vem por aqui."),
         ("p", "Maiúsculas: como no original, o que se digita nos cadastros e nas observações é gravado em MAIÚSCULAS. E-mail e aviso ficam "
               "como você digitou. Para desligar: Configurações gerais > Geral > Textos."),
         ("p", "Nos cadastros, a barra tem também Localizar (lupa), Filtro personalizado (funil) e Ordenar (setas): o filtro e a "
               "ordem valem para a navegação (primeiro, anterior, próximo, último) e para Exportar. A linha de baixo avisa quando "
               "há filtro; Ferramentas > Mostrar todos tira."),
         ("p", "Filtro SQL (só o administrador, em Ferramentas): escreva a condição em SQL, por exemplo estoque < estoque_minimo. "
               "Ele só lê o banco — nada pode ser alterado por ali — e cada uso fica registrado na auditoria."),
         ("dica", "Nos itens da venda, da compra e do estoque só aparecem Contar e Exportar: lá a ordem das linhas é a ordem dos itens.")]},
    {"id": "email", "cat": "Ferramentas", "titulo": "Enviar e-mail",
     "chaves": "email e-mail smtp gmail outlook senha de app anexo pedido enviar mensagem clientes",
     "blocos": [
         ("h", "Configurar (uma vez em cada computador)"),
         ("l", ["Ferramentas > Configurações locais > Conexão > E-mail.",
                "Servidor: Gmail = smtp.gmail.com, Outlook/Hotmail = smtp-mail.outlook.com; segurança STARTTLS (587).",
                "Conta: o seu e-mail. Senha: no Gmail e no Outlook crie uma “senha de app” na sua conta (a senha normal é recusada).",
                "“Testar a conta” confere servidor e senha; “Enviar e-mail de teste” manda uma mensagem de verdade.",
                "A senha fica protegida neste computador (no Windows, só o mesmo usuário consegue ler).",
                "“Cópia oculta para”: esses endereços recebem uma cópia de cada mensagem enviada, sem o cliente ver. Vem vazio."]),
         ("h", "Enviar"),
         ("l", ["Ferramentas > Enviar e-mail: adicione, altere ou remova destinatários; ☑/☐ (espaço ou duplo clique) marca quem recebe; Todos / Nenhum.",
                "Cada pessoa recebe a sua mensagem: ninguém vê o e-mail dos outros.",
                "📎 Anexar junta arquivos (até 20 MB). Ctrl+Enter envia; ■ Parar interrompe depois da mensagem atual.",
                "Pessoas > Opções > “Enviar e-mail para as pessoas da lista” já traz os filtrados na tela.",
                "Vendas > 🖨 > “Enviar pedido por e-mail” anexa o pedido em PDF para o cliente da venda."]),
         ("dica", "Se nada estiver configurado, Pessoas > Ferramentas > Enviar e-mail abre o programa de e-mail do computador.")]},
    {"id": "lista_telefonica", "cat": "Cadastros", "titulo": "Lista telefônica",
     "chaves": "telefone celular contato lista telefonica ligar cliente fornecedor vendedor avulso agenda",
     "blocos": [
         ("l", ["Cadastro > Lista telefônica: todos os telefones de clientes, fornecedores, vendedores, transportadores e os avulsos.",
                "Digite parte do nome ou do número e tecle Enter ou clique em Pesquisar (a lista também filtra enquanto digita; ignora acentos).",
                "Coluna Tipo: o papel da pessoa; “Avulso” é um contato que não é cliente, fornecedor, vendedor nem transportador.",
                "Botão Cadastro… (F2): abre Pessoas para incluir, alterar ou excluir telefones avulsos — cadastre a pessoa sem marcar nenhum papel.",
                "Duplo clique numa linha abre a ficha daquela pessoa. Ao fechar o cadastro a lista se atualiza."])]},
    {"id": "devolucao", "cat": "Vendas", "titulo": "Devolução de produto",
     "chaves": "devolucao devolver troca defeito cliente venda",
     "blocos": [("p", "Passo 1: procure o produto que voltou. Passo 2: escolha a venda onde ele foi vendido (aparecem as vendas recentes com a data, o cliente e a quantidade que ainda pode voltar). "
                      "Passo 3: informe a quantidade e o motivo e confirme. O estoque e as contas da venda são ajustados."),
                ("p", "A data vem com o dia de hoje. Para lançar com outra data é preciso a permissão “Alterar a data da devolução” (em Usuários); ela não pode ser antes da venda."),
                ("l", ["O valor é abatido das parcelas em aberto da venda; o que sobrar é devolvido ao cliente e sai do caixa aberto deste computador, como sangria “Devolução da venda N” (Configurações locais > Caixa desliga).",
                       "Ao abrir a venda (Ctrl + L em Vendas), o item devolvido continua na lista, em vermelho, com “(devolvido N)”.",
                       "O cartão Total devolvido fica vermelho: clique nele (ou Consultas > Devoluções desta venda) para ver data, itens, valor, quanto foi abatido, quanto saiu em dinheiro, de qual caixa, quem fez e o motivo.",
                       "Errou? Nessa mesma janela, ↶ Estornar devolução (Shift+F2) desfaz: o produto sai do estoque de novo, as parcelas voltam e o dinheiro entra no caixa aberto.",
                       "Quer só cancelar? ⊘ Cancelar faz o mesmo, mas a devolução fica guardada como cancelada; ↷ Desfazer cancelamento faz ela valer de novo.",
                       "Guardar: deixa a devolução em aberto, sem mexer em estoque, contas nem caixa. Cada venda tem uma só em aberto e dá para juntar vários itens nela.",
                       "Devoluções abertas (F4): F2 conclui e Delete exclui. Enquanto houver devolução em aberto, a venda não pode ser estornada.",
                       "Devoluções feitas (F3): a lista com filtro por data, cliente, vendedor, produto e nº da venda; duplo clique abre a venda. Ali também saem o extrato da devolução e o relatório de produtos devolvidos.",
                       "Venda com devolução só pode ser estornada depois de estornar a devolução, como no original (Configurações gerais > Vendas libera).",
                       "Para ver como no original (sem cor), desmarque “item devolvido em vermelho” em Configurações locais > Original × OpenSAC."])]},
    {"id": "contas", "cat": "Financeiro", "titulo": "Contas a receber, a pagar e atrasos",
     "chaves": "cancelar contas receber pagar atraso recibo carne promissoria duplicata parcela vencimento crediario baixa estorno estornar "
               "parcelamento juro itens da venda contas do cliente relatorios",
     "blocos": [
         ("p", "A lista mostra as contas com o nome e o nome usual do cliente (ou fornecedor), o juro do dia e os dias de atraso. "
               "Atrasadas ficam em vermelho, já recebidas em cinza. Filtre por situação (em aberto, recebidas, todas), cliente "
               "(digite o código ou use o …), vencimento e documento."),
         ("l", ["⊘ Cancelar conta: tira a conta das abertas sem receber nem pagar nada (perdoada, lançada errada). Ela fica nas recebidas como “cancelada”, com valor zero, e o Estornar traz de volta.",
                "＋ Nova (Insert): conta lançada à mão. ✎ Alterar (Enter): conta já recebida só muda observação e juro. 🗑 Excluir (Delete): não exclui conta recebida nem com cheque.",
                "✔ Receber / Pagar (F2): mostra o valor sem juro, o juro até a data escolhida e o total. Valor menor que o total gera "
                "uma conta nova com o restante, como no original (para dar desconto, use o campo Desconto). Em Configurações locais > Contas a receber dá "
                "para ligar a pergunta “conta ou desconto?” e a do recibo. Em dinheiro aparece a janela do troco. Valor maior: a diferença entra como juro.",
                "A data do recebimento não pode ser antes da emissão. Conta com boleto em aberto: cancele o boleto ou receba pela tela Boletos.",
                "Conta que veio de venda ou compra não se exclui aqui: estorne a venda (ou a compra).",
                "Marque várias com Ctrl + clique para receber todas de uma vez (inteiras, com o juro de hoje).",
                "↶ Estornar: desfaz o recebimento. Se ele gerou conta de restante ainda em aberto, ela é apagada.",
                "☰ Itens da venda (F7) ou duplo clique: mostra os produtos da venda (ou compra) que gerou a conta, com vendedor e observações.",
                "F9 abre o cadastro do cliente (ou fornecedor) da conta marcada; Shift+F2 estorna.",
                "👤 Contas do cliente (F5): abre só as contas daquele cliente. Já dentro delas, o mesmo botão (ou F5) procura outro cliente e mostra as contas dele. Também abre pelo cadastro de Pessoas, pela venda e pelo menu Movimentação.",
                "➗ Parcelamento: divide um valor em parcelas; dê duplo clique numa parcela para mudar vencimento ou valor (a diferença precisa zerar).",
                "% Alterar juro: troca o juro mensal das contas em aberto de um cliente ou de um período.",
                "📊 Relatórios: emitidas, emissão × recebimento, prazos, em aberto por cliente / bairro / vencimento, totais por cliente e recebidas. Com um cliente no filtro, saem só dele.",
                "Configurações locais > Contas a receber: mostrar as observações da venda e o bairro na lista, e perguntar pelo recibo depois de receber."]),
         ("l", ["Registrar pagamento: dá baixa (total ou parcial) no título escolhido.",
                "🧾 Recibo: PDF do que foi pago. 📑 Carnê: todas as parcelas da venda em tiras para destacar.",
                "✍ Promissória e 📄 Duplicata: formulários com o valor e vencimento; podem ser de uma parcela ou de todas da venda.",
                "As impressões em folha A4 têm linhas tracejadas de corte de ponta a ponta, para cortar de uma vez com estilete.",
                "Não é boleto bancário: boleto exige convênio com o banco."])]},
    {"id": "caixa", "cat": "Financeiro", "titulo": "Caixa: abertura, sangria, suprimento e fechamento",
     "chaves": "caixa abrir abertura fechar fechamento sangria suprimento troco gaveta conferencia diferenca turno",
     "blocos": [
         ("p", "Movimentação > Caixa. Cada computador que vende tem um número de caixa (Configurações locais > Caixa). "
               "Abra o caixa (F2) com o troco que está na gaveta. Vendas e recebimentos de contas feitos com o caixa "
               "aberto ficam ligados a ele."),
         ("l", ["＋ Suprimento (F3): pôs dinheiro na gaveta (mais troco). － Sangria (F4): tirou dinheiro (depósito, pagamento); "
                "não deixa tirar mais do que há.",
                "Em sangria e suprimento, escreva a observação (de quê, para onde): até 50 letras, como no original. Para não ter limite, desmarque "
                "“Limitar textos ao tamanho do original” em Configurações gerais > Geral.",
                "A tabela mostra, por forma, o que foi vendido, recebido de contas e pago, e o esperado no caixa. "
                "Crediário e cheque pré-datado aparecem só para informação: não entram na gaveta.",
                "🔒 Fechar (F9): conte a gaveta e os comprovantes de cada forma; a diferença (falta ou sobra) aparece na hora "
                "e fica guardada. O resumo pode ser impresso (Configurações locais > Caixa).",
                "🗂 Caixas anteriores: os últimos fechamentos com a diferença; duplo clique imprime o resumo.",
                "Configurações gerais > “Só vender com o caixa aberto”: com ela ligada, Vendas e PDV pedem para abrir o caixa antes de concluir.",
                "Configurações gerais > Vendas > “Troco que já vem ao abrir o caixa”: o valor que aparece pronto na abertura.",
                "No receber de contas, escolha a forma (dinheiro, Pix…): ela entra no caixa certo."])]},
    {"id": "pdv", "cat": "Vendas", "titulo": "PDV (frente de caixa)",
     "chaves": "pdv frente caixa cupom leitor codigo barras rapido abrir vendas nfce frete seguro despesas",
     "blocos": [
         ("p", "Movimentação > PDV. Tela rápida para o balcão, toda no teclado. A venda é a mesma da janela de Vendas: "
               "aparece na lista de vendas, nos relatórios, no caixa e nas contas."),
         ("l", ["Digite o código, passe o leitor ou digite parte do nome e Enter. 3*código lança 3 unidades.",
                "Ctrl + E (ou Mais opções > Frete, seguro e despesas): valores que somam ao total da venda; aparecem no cupom e na venda e vão para o original na exportação.",
                "F2 conclui: escolha a forma (pode dividir em várias, como em Vendas). F3 cliente e F4 vendedor: digite o código e Enter (Alt+↓ procura pelo nome), "
                "F5 lista de produtos, F6 exclui o item marcado (ou o último), F7 muda a quantidade, F8 desconto no total, "
                "F9 cancela a venda, F10 abre o caixa.",
                "🧾 Abrir vendas (F11): fecha o PDV e abre a janela de Vendas com os mesmos itens, cliente e vendedor. "
                "Em Vendas, o botão 🛒 Abrir PDV faz o caminho de volta.",
                "O caixa deste computador aparece no topo; com o caixa fechado o PDV pergunta se abre antes de concluir.",
                "Nota fiscal (NFC-e) ainda não é emitida: o PDV já tem o lugar para ligá-la quando houver."])]},
    {"id": "usuarios", "cat": "Sistema", "titulo": "Usuários e permissões",
     "chaves": "copiar usuario usuarios senha login permissao permissoes administrador gerente vendedor financeiro leitura limite desconto desativar acesso",
     "blocos": [
         ("p", "Só o administrador abre esta tela (menu Ferramentas > Usuários e permissões). Cada pessoa entra com o próprio login e senha, e o sistema guarda quem fez cada coisa."),
         ("l", ["⧉ Copiar permissões…: deixa o usuário aberto com as mesmas permissões de outro; confira e clique em Salvar.",
                "Papel: Administrador (faz tudo), Gerente, Vendedor, Financeiro ou Somente consulta. O papel já marca o que é normal para aquele cargo.",
                "Depois do papel dá para marcar ou desmarcar cada função à parte (vender, estornar, ver custo, dar baixa, excluir, configurações…).",
                "É este vendedor: escolha a pessoa vendedora que usa esse login; ela já vem escolhida em Vendas, no PDV e no app. Sem a permissão “Escolher outro vendedor na venda e no orçamento”, ela não pode ser trocada.",
                "Desconto máximo (%): limite desse usuário nas vendas. Nunca passa do limite geral das Configurações. Vazio = só vale o limite geral.",
                "Ativo: desmarque para impedir a entrada sem apagar o usuário. 🔑 Nova senha troca a senha (mínimo 10 caracteres) e derruba as sessões abertas.",
                "As mudanças valem no próximo login da pessoa. Você não pode desativar nem excluir o próprio usuário, e sempre sobra um administrador ativo.",
                "Autorização requerida: quando alguém tenta algo que não tem permissão, aparece a janelinha pedindo login e senha de quem tem. Essa pessoa libera só aquela operação, e fica registrado quem autorizou."])]},
    {"id": "portatil", "cat": "OpenSAC Portátil", "titulo": "Como usar: passo a passo",
     "chaves": "portatil vendedor externo notebook como usar comecar passo receber dados pedido enviar manual osv osp",
     "blocos": [
         ("p", "O OpenSAC Portátil é para vender fora da loja, no notebook, sem internet e sem o servidor ligado."),
         ("img", "portatil", 1200, [(12, 12, 153, 35), (169, 12, 137, 35), (310, 12, 195, 35), (509, 12, 98, 35), (611, 12, 151, 35), (766, 12, 148, 35), (918, 12, 126, 35), (1061, 12, 127, 35)],
          ["Receber dados: carrega o arquivo que a loja mandou.", "Novo pedido: cliente, produtos e condições.",
           "Alterar ou excluir o pedido escolhido (só os que ainda não foram enviados).", "＋ Cliente: cliente novo, vai junto e é cadastrado na loja.",
           "Enviar pedidos: gera o arquivo para mandar para a loja.", "Limpar enviados: tira da lista o que a loja já recebeu.",
           "Facilidades: liga a pesquisa ao digitar e o Enter que avança (opcional).",
           "Como usar: este manual (ou a tecla F1)."]),
         ("h", "O caminho completo"),
         ("l", ["Para instalar no notebook, baixe só o OpenSAC-Portatil-Setup.exe (é pequeno e não pede administrador).",
                "Na loja: Ferramentas > OpenSAC Portátil (exportar / importar), escolha o vendedor e clique em Exportar. Sai um arquivo .osv; mande para o notebook (WhatsApp, e-mail, pen-drive ou rede).",
                "No notebook: abra o OpenSAC Portátil, clique em Receber dados e escolha esse arquivo.",
                "Faça os pedidos em Novo pedido. Pode fechar e desligar: tudo fica guardado no notebook.",
                "No fim do dia, clique em Enviar pedidos. Sai um arquivo .osp; mande para a loja.",
                "Na loja: Ferramentas > OpenSAC Portátil > Importar arquivo de pedidos. Os pedidos entram como vendas não concluídas, prontas para conferir e concluir."]),
         ("dica", "O notebook não conversa com o servidor ao vivo: preço, estoque e clientes são os do dia em que o arquivo foi gerado. Receba dados novos sempre que puder.")]},
    {"id": "portatil_pedidos", "cat": "OpenSAC Portátil", "titulo": "Fazer, alterar e excluir pedidos",
     "chaves": "portatil novo pedido item produto quantidade preco desconto tabela alterar excluir condicoes observacoes data",
     "blocos": [
         ("l", ["Cliente e Produto: digite parte do nome (ou o código) e escolha na lista. Cliente em branco = consumidor.",
                "Preencha quantidade, preço (se a loja liberou) e desconto, e aperte Enter ou Adicionar. Repita para cada produto.",
                "Embaixo do produto aparecem o estoque do dia do arquivo e, se a loja liberou, o preço de custo.",
                "Tabela de preço aparece só se a loja mandou as tabelas. Trocar a tabela muda os itens que estão no preço de lista.",
                "Condições de pagamento e observações vão escritas na venda da loja. O pagamento de verdade é feito lá, ao concluir.",
                "OK (ou F2) grava. Para mudar um pedido, dois cliques nele. Para tirar, Excluir (ou Delete).",
                "Pedido já enviado não muda mais por aqui: avise a loja, que pode alterar a venda antes de concluir."]),
         ("dica", "Desconto máximo, preço para menor ou para maior, data e custo são escolhas da loja na hora de exportar.")]},
    {"id": "portatil_clientes", "cat": "OpenSAC Portátil", "titulo": "Cliente novo",
     "chaves": "portatil cliente novo cadastrar cadastro cpf cnpj",
     "blocos": [
         ("l", ["Use ＋ Cliente na tela principal ou ＋ Cliente novo dentro do pedido. Só aparece liberado se a loja permitiu.",
                "Ele vai junto com os pedidos e é cadastrado na loja quando o arquivo é importado.",
                "Se a loja já tem um cliente com o mesmo CPF/CNPJ, o pedido entra no cadastro que já existe.",
                "O Portátil nunca altera cliente que veio da loja. Telefone ou endereço mudou? Avise a loja."])]},
    {"id": "portatil_facilidades", "cat": "OpenSAC Portátil", "titulo": "Facilidades (opcional)",
     "chaves": "portatil facilidades opcoes pesquisar pesquisa busca lista digitar enter avanca teclado melhorias configurar",
     "blocos": [
         ("p", "Botão Facilidades, na tela principal. Vem tudo desligado; marque só o que quiser."),
         ("l", ["Produto: ao digitar parte do nome ou o código, abre uma lista com preço e estoque. Setas escolhem, Enter confirma.",
                "Cliente: a mesma lista ao digitar o nome, o código, o CPF/CNPJ ou o telefone.",
                "Teclado: Enter passa para o próximo campo. No pedido, o Enter no campo Desconto adiciona o item."]),
         ("dica", "É só o jeito de pesquisar e digitar neste notebook. Não muda nada nos dados, nos pedidos nem no arquivo enviado.")]},
    {"id": "portatil_numeros", "cat": "OpenSAC Portátil", "titulo": "Número do pedido e número da venda",
     "chaves": "portatil numero codigo venda pedido separado banco repetido duplicado importar importadas",
     "blocos": [
         ("p", "São dois números diferentes, e isso é normal (no Tecnobyte também é assim)."),
         ("l", ["O número do pedido (1, 2, 3…) é só do notebook.",
                "Quando a loja importa, cada pedido vira uma venda separada, com o próximo número livre da loja. Por isso nunca bate de frente com uma venda feita no balcão.",
                "Esse número não muda mais: é o mesmo da venda não concluída e da venda concluída.",
                "Para saber de onde veio: na loja, Ferramentas > OpenSAC Portátil mostra o nº da venda e o nº do pedido lado a lado; a observação da venda também começa com “Pedido N”.",
                "Cada pedido leva uma identidade única escondida. Importar o mesmo arquivo de novo não repete nada, e dois notebooks com “pedido 1” não se confundem."])]},
    {"id": "portatil_dados", "cat": "OpenSAC Portátil", "titulo": "Onde ficam os dados, validade e senha",
     "chaves": "portatil dados pasta validade vencido vence senha trocar notebook formatar copia backup",
     "blocos": [
         ("l", ["Tudo fica no notebook, na pasta OpenSAC Portátil do usuário do Windows. Copiar essa pasta é a cópia de segurança.",
                "Validade: a loja escolhe por quantos dias os dados valem. Vencidos, não dá para fazer pedido novo até receber outro arquivo; os pedidos já feitos podem ser enviados.",
                "Receber dados novos não apaga os pedidos.",
                "Senha: se a loja colocou uma, ela é pedida ao abrir. Esqueceu? A loja gera outro arquivo com senha nova.",
                "Cada arquivo é de um vendedor só. Para outra pessoa usar o mesmo notebook, envie antes os pedidos pendentes.",
                "Vai formatar ou trocar de notebook? Envie os pedidos antes."])]},
    {"id": "portatil_problemas", "cat": "OpenSAC Portátil", "titulo": "Avisos e o que fazer",
     "chaves": "portatil erro aviso problema arquivo alterado corrompido vencido outro vendedor parcialmente recusado",
     "blocos": [
         ("l", ["“Arquivo alterado ou corrompido”: o arquivo se estragou no caminho. Peça para a loja mandar de novo.",
                "“Escolha o arquivo .osv”: você escolheu o arquivo de pedidos (.osp), que é o que vai para a loja.",
                "“Este arquivo é de outro vendedor, e há pedidos não enviados”: clique em Enviar pedidos e depois receba o arquivo.",
                "“Os dados venceram”: peça um arquivo novo.",
                "“Desconto máximo” ou “não liberou alterar preços”: é a regra que a loja escolheu para você.",
                "Perdeu o arquivo de pedidos? Clique em Enviar pedidos de novo: vão todos que estão na lista, e a loja não repete os que já recebeu.",
                "Limpar enviados só tira da lista. Use depois que a loja confirmar que recebeu."])]},
    {"id": "vendedor_externo", "cat": "OpenSAC Portátil", "titulo": "Na loja: exportar e importar",
     "chaves": "vendedor externo portatil notebook pedido pedidos exportar importar arquivo representante vendas importadas osv osp vendor validade",
     "blocos": [
         ("p", "Ferramentas > OpenSAC Portátil (exportar / importar). Serve para o vendedor que trabalha fora com o programa OpenSAC Portátil."),
         ("h", "Exportar"),
         ("l", ["Escolha o vendedor. As opções do último arquivo dele voltam para a tela.",
                "Exportar clientes e produtos: todos, só os vinculados a ele, ou todos menos os que são de outros vendedores. Vem em “Todos”: ninguém fica preso a nada.",
                "Estoque de produtos: todos, só com estoque, ou só com estoque disponível (tira o que já está nas vendas em aberto).",
                "Validade: por quantos dias os dados valem no notebook (30, como no original; 0 = não vence).",
                "Permitir ao vendedor: cadastrar clientes, preço para menor, preço para maior, mudar a data, ver o custo e usar todas as tabelas de preços. Com “preço para menor” o desconto máximo deixa de valer, como no original.",
                "Senha: opcional; pedida quando ele abre o programa.",
                "Um arquivo para cada vendedor: o de um não serve para outro."]),
         ("h", "Importar"),
         ("l", ["Escolha o arquivo .osp. Cada pedido vira uma venda NÃO CONCLUÍDA separada, com o próximo número da loja, e as condições de pagamento nas observações.",
                "Para concluir: Vendas > Consultas > Vendas importadas, escolha e conclua normalmente. O número continua o mesmo.",
                "Clientes novos são cadastrados; cliente que já existe (mesmo CPF/CNPJ) nunca é alterado por aqui.",
                "Se um pedido tiver problema (produto excluído, por exemplo), os outros entram e a tela mostra qual ficou e por quê. Resolva e importe o mesmo arquivo de novo: só entra o que faltou.",
                "Importar duas vezes não duplica nada. Arquivo de outro vendedor, ou alterado no caminho, é recusado."])]},
    {"id": "consulta_sql", "cat": "Sistema", "titulo": "Consulta SQL e Ajustar geradores de códigos",
     "chaves": "sql consulta select parametro parametros pesquisa tabela geradores codigos numeracao contagem ajustar",
     "blocos": [
         ("p", "Ferramentas > Consulta SQL (só administrador): para buscas que não existem nos menus. Escreva um SELECT e clique em Executar (F5)."),
         ("l", ["Parâmetros: escreva :nome no SQL (ex.: WHERE estoque > :minimo) e um campo aparece ao lado para digitar o valor, sem mexer no script.",
                "Só lê: nada é alterado por aqui. Usuários, auditoria, configurações e senhas ficam de fora. Toda consulta fica no histórico de ações.",
                "Mostra 1000 linhas por vez; se houver mais, clique em Mais linhas. Uma consulta que passe de 60 segundos é interrompida para não travar o servidor.",
                "Ferramentas > Ajustar geradores de códigos: só é preciso se der problema na numeração automática. Confirme e a contagem de cada área volta a seguir o último código cadastrado (nunca volta para trás, para não repetir número de venda ou conta)."])]},
    {"id": "pessoas", "cat": "Cadastros", "titulo": "Pessoas (clientes, fornecedores, vendedores e transportadores)",
     "chaves": "unificar duplicado vincular vendedor produtos vinculados pessoas pessoa cliente fornecedor vendedor transportador cpf cnpj endereco cep telefone internet email contatos referencias aviso observacoes inscricao estadual suframa sexo estado civil residencia",
     "blocos": [
         ("p", "Uma pessoa só pode ser vários papéis ao mesmo tempo: marque Sim em Cliente, Fornecedor, Vendedor e/ou Transportador. "
               "Os dados da ficha seguem sozinhos para o cadastro de cada papel, e é esse cadastro que vendas, compras e contas usam."),
         ("l", ["Vendedor que atende (aba Dados do cliente): ao escolher esse cliente em Vendas ou no PDV, o vendedor já vem preenchido. Ferramentas > Vincular clientes ao vendedor liga vários de uma vez.",
                "Produtos vinculados ao vendedor (Ferramentas, aqui e em Produtos): escolha o vendedor e use Adicionar para ligar produtos a ele (um, vários ou todos do filtro). Um produto pode ter mais de um vendedor. Só faz diferença para quem você limitar: em Usuários, ligue o usuário ao vendedor e tire a permissão “Ver também os produtos não vinculados ao vendedor dele”; daí ele só acha e só vende os produtos dele. Produto novo não aparece para ele até ser vinculado, como no original; com o desbloqueio de Configurações gerais > Produtos, produto sem nenhum vendedor aparece para todos.",
                "Limitar o vendedor aos clientes dele: em Usuários, ligue o usuário ao vendedor e desmarque o que ele não deve ver: clientes, vendas, orçamentos ou devoluções dos outros vendedores. “Vender para cliente de outro vendedor” desmarcada impede a venda para cliente que é de outro. De fábrica todos veem tudo.",
                "Ferramentas > Unificar cadastro duplicado: a mesma pessoa cadastrada duas vezes vira uma só; vendas, compras, contas e cheques passam para a que fica. Nunca acontece sozinho, e não unifica cadastros com nome, nome usual, endereço ou CPF/CNPJ diferentes. Não tem volta: faça backup antes.",
                "Ferramentas > Cadastrar ou atualizar pelo CNPJ: digite o CNPJ e o nome, endereço e telefone da empresa vêm preenchidos (precisa de internet; só o CNPJ sai do computador). Se ela já está cadastrada, pergunta se quer atualizar a ficha. Confira e clique em Salvar.",
                "Configurações gerais > Geral > Exigir CPF/CNPJ: ligado, ninguém é cadastrado sem documento (vem desligado).",
                "No alto: código, os quatro papéis, tipo (Física, Jurídica ou Estrangeira), CPF/CNPJ, inscrição estadual e municipal, Suframa, nome, nome usual, grupo e datas.",
                "Abas: Endereço (o botão … busca o endereço pelo CEP; só o CEP sai do computador), Telefones, Internet (e-mail e sites; botões ✉ e 🌐 abrem o programa de e-mail e o navegador), Contatos, Referências, Aviso (aparece ao vender) e Observações.",
                "Residência, sexo e estado civil (aba Dados do cliente) trazem as opções do original na setinha (Própria/Alugada; Masculino/Feminino; Solteiro, Casado, Desquitado, Divorciado, Viúvo, Outro), e aceitam digitar outra.",
                "Nas listas use ＋ Adicionar, ✎ Editar e － Remover. Só dá para mexer depois de clicar em Novo ou Alterar.",
                "Desmarcar um papel não apaga nada: o cadastro daquele papel fica inativo. Para excluir a pessoa ela não pode ter vendas, compras ou contas.",
                "Opções > Mostrar: filtra por cliente, fornecedor, vendedor, transportador ou inativas (aparece no título). Localizar (lupa, Ferramentas > Localizar ou Ctrl+L) abre a janela de busca por nome, nome usual, código, CPF/CNPJ ou telefone; Abrir leva à ficha escolhida."])]},
    {"id": "cadastros", "cat": "Cadastros", "titulo": "Cadastros e suas abas (clientes, fornecedores, vendedores, produtos)",
     "chaves": "cadastro cliente fornecedor vendedor produto aba principal endereco outros dados contatos referencias precos estoque promocao fiscal observacoes",
     "blocos": [
         ("l", ["Clientes: Principal, Endereço, Outros dados (renda, filiação, profissão), Observações, Contatos e referências.",
                "Fornecedores e Vendedores: Principal, Endereço, Observações, Contatos e referências.",
                "Produtos: no alto ficam código, tipo, código de barras, referência, localização, descrição, unidade, complemento, custo, markup, preço de venda e ativo. Abas: Principal (fabricante, grupo, estoque, peso, comissão, última compra), Tabelas de preços, Classificação tributária (NCM, CEST, origem, grupos de CFOP/IPI/PIS/COFINS/ICMS/IBS-CBS), Outros dados tributários, Aviso, Promoção e Embalagens. Digitando o markup o preço de venda é calculado (e o contrário).",
                "Custo e markup: o custo aceita 4 casas (Configurações gerais > Produtos). O markup vem como multiplicador (custo 10 × 1,40 = 14,00), igual ao original; lá dá para trocar por percentagem (40%). Ao mudar o custo, o programa pergunta “Atualizar o preço de venda?”; nas Configurações dá para deixar sempre atualizando o preço ou só o markup.",
                "Use as setas/botões para navegar, Novo, Alterar, Excluir e Salvar; Localizar (lupa, Ferramentas > Localizar ou Ctrl+L) abre a janela de busca: escolha o campo, o jeito de comparar e o texto; Abrir leva ao registro escolhido.",
                "O código do produto e o do cliente nunca se repetem: o sistema recusa duplicados.",
                "Unidade do produto: escolha na lista (UN, CX, FD, KG…). Precisa de outra? Escolha “Outra…” e digite a sigla (até 6 letras/números, começando com letra); ela entra na lista. Para digitar livre como no original: Configurações gerais > Produtos.",
                "Estoque: digita-se só ao cadastrar. Depois ele muda sozinho com vendas e compras; para corrigir use “Corrigir (F5)” ou “Entrada…”.",
                "Para mudar um produto salvo: ✎ Alterar (Ctrl+Enter), mude e Salvar (Ctrl+S). Produtos abre já num produto novo em branco (Configurações locais > Produtos volta ao jeito do original).",
                "Botão “…” ao lado do campo (ou F4 / Alt+↓): Fabricante e Grupo abrem o cadastro para escolher (dá para criar um novo lá), NCM abre a lista de NCM, ST mostra as situações tributárias e o do preço de venda calcula pela margem. Nas pessoas, o “…” de Localidade, País, Profissão e Grupo faz o mesmo.",
                "Valores se completam ao sair do campo: 0,7 vira 0,70 no preço e 0,700 no peso."])]},
    {"id": "pagamento_original", "cat": "Vendas", "titulo": "Meio de pagamento (como no original)",
     "chaves": "pagamento meio dinheiro cheque crediario cartao deposito transferencia pix parcelamento parcelas vencimento dia fixo intervalo",
     "blocos": [("l", ["Ao concluir a venda abre “Meio de pagamento”: 1 Dinheiro, 2 Cheque, 3 Crediário, 4 Cartão, 5 Depósito, 6 Transferência, 7 Pix. Tecle o número (ou ↑ ↓) e Enter.",
                       "Abre a janela daquela forma com o valor que falta já selecionado: Enter aceita, ou digite outro valor.",
                       "Cartão vai em passos, como no original: administradora, bandeira, crédito ou débito e os dados (parcelas, valor total, data emissão, nº comprovante e nº autorização). Só o valor é obrigatório: escolha “(não informar)” ou deixe em branco. “Voltar” volta um passo.",
                       "As administradoras (Cielo, Stone…) ficam em Cadastro > Cartões e bandeiras > Administradoras…; sem nenhuma cadastrada, o passo não aparece. Os números aparecem depois em Cartões e Pix e em Vendas > Consultas > Formas de pagamento.",
                       "Crediário abre o “Parcelamento de contas a receber”: cliente, total, juro de mora, Dia fixo ou Intervalo, parcelas, prazo inicial e intervalo. A grade mostra as parcelas; duplo clique acerta data e valor; a Diferença precisa ficar zero.",
                       "Valor menor que o total: pergunta se informa outro meio (Sim volta à lista; Não deixa a venda pendente com o resto).",
                       "Prefere a janela única do OpenSAC? Configurações locais > Vendas: desmarque “Pagamento como no original”. Ela também tem administradora, bandeira, parcelas, data, comprovante e autorização do cartão."])]},
    {"id": "venda_nao_perde", "cat": "Vendas", "titulo": "A venda não se perde se o programa fechar",
     "chaves": "venda perdida fechou programa caiu energia rascunho continuar venda nao terminada servidor",
     "blocos": [("p", "A cada item, a venda em andamento (Vendas e PDV) é guardada no servidor. Se o programa fechar sem querer "
                      "(queda de energia, travou, fechou errado), ao abrir Vendas ou PDV de novo aparece “Há uma venda que não foi terminada”: "
                      "Sim continua de onde parou; Não descarta. Ela não mexe em estoque nem no caixa até ser concluída. "
                      "Fechando pelo X, o programa pergunta se guarda (Em aberto) ou descarta, como no original.")]},
    {"id": "relatorios", "cat": "Financeiro", "titulo": "Relatórios",
     "chaves": "relatorio relatorios comissao resumo movimento total de vendas por produto fabricante grupo vendedor cliente localidade uf pais filtros csv pdf periodo total cartao credito debito pix recebimentos forma pagamento semana mes dia crediario dinheiro imprimir varios",
     "blocos": [("p", "Escolha o relatório e o período (dd/mm/aaaa), clique em Gerar. Dá para imprimir em PDF (Ctrl + P) ou salvar em CSV para abrir na planilha. "
                      "Os totais aparecem embaixo. O “Atalho de período” preenche as datas (hoje, esta semana, este mês, mês passado…) e já gera."),
                     ("l", ["Recebimentos por forma de pagamento: uma coluna para cada forma (dinheiro, PIX, débito, crédito, cheque, crediário) e uma linha por mês, semana ou dia (caixa “Agrupar”). "
                            "Serve para conferir se o caixa bate. Os valores são o total das vendas já com a taxa de cartão/Pix somada; o rodapé mostra quanto foi de taxa.",
                            "Total de vendas por…: escolha em “Agrupar por” (data, mês, produto, fabricante, grupo, vendedor, grupo de clientes, cliente, localidade, UF ou país) "
                            "e, se quiser, filtre nas páginas Principal (vendedor), Clientes (cliente, grupo, localidade, UF, país) e Produtos (código, fabricante, grupo). "
                            "Agrupando ou filtrando por produto, o valor é o dos itens (sem o desconto dado no total da venda).",
                            "Listagem de vendas: uma linha por venda (número, data, cliente, vendedor, pagamento, desconto, taxa, total), com os mesmos filtros. "
                            "Filtrando por produto, fabricante ou grupo, aparecem as vendas que têm algum item desses. Traz todas as vendas do período, como no original. Em computador fraco dá para limitar às N mais recentes em Configurações > Relatórios; os totais continuam sendo do período todo.",
                            "Produtos vendidos: quanto saiu de cada produto no período (vendas, quantidade, preço médio e total), com os mesmos filtros.",
                            "Comissão do vendedor: por vendedor, por produto ou por venda, usando o % de comissão do cadastro de cada produto.",
                            "Lucro bruto e comissão desta venda: na tela de vendas, abra a venda (ou o orçamento) e use Relatórios > Lucro bruto e comissão desta venda. "
                            "Mostra item por item a venda, o custo, o lucro, a margem e a comissão; o desconto dado no total da venda sai do lucro.",
                            "Resumo do movimento: o período inteiro numa folha — vendas, descontos, cancelamentos, orçamentos, formas de pagamento, contas recebidas e pagas, compras e lucro bruto estimado.",
                            "Vendas por forma de pagamento: marque as formas que quer (por exemplo só crédito e débito, ou só crediário e PIX) e imprima de uma vez: as vendas saem agrupadas por forma, com subtotal de cada uma e total geral.",
                            "Orçamentos e vendas estornadas nunca entram. Crediário e cheque pré-datado aparecem pelo valor da venda (o dinheiro ainda vai entrar nas Contas a receber).",
                            "No fechamento da venda, a janela de pagamento mostra o total já com a taxa do cartão/Pix, o valor de cada parcela e o troco."])]},
    {"id": "importar_compra", "cat": "Estoque", "titulo": "Importar nota ou lista do fornecedor",
     "chaves": "importar nota xml nfe planilha lista fornecedor mercadoria chegou foto margem preço conferir produto parecido",
     "blocos": [("p", "Chegou mercadoria? Em Compras realizadas clique em 📂 Importar nota/lista. Abra o arquivo que o fornecedor mandou: "
                      "o XML da nota fiscal, uma planilha (.xlsx) ou uma lista (.csv/.txt). Ou cole o texto da lista (📋), por exemplo copiado do WhatsApp. "
                      "No celular dá para tirar a foto da lista de papel: o app lê o texto sozinho."),
                ("l", ["O programa procura cada produto no estoque: pelo código de barras, pelo código do fornecedor já usado antes ou pelo nome parecido "
                       "(entende abreviações como “BISC RECH CHOC”).",
                       "Quando não tem certeza, o item fica em laranja com ⚠: selecione e tecle Enter. Ele mostra os mais parecidos — escolha o certo, busque pelo nome "
                       "ou marque “É produto novo” para cadastrar. Da próxima vez que esse fornecedor mandar o mesmo código, ele já sabe qual é.",
                       "Caixa ou fardo: em “Cada FD da nota tem quantas unidades” ponha quantas vêm dentro (ex.: 12). O estoque entra em unidades e o custo é dividido.",
                       "Margem %: ponha, por exemplo, 40 e clique em “Pôr em todos”: o preço de venda vira custo + 40%. Vazio = não muda o preço. "
                       "Se o preço novo ficar mais barato que o de hoje, aparece em vermelho e o programa pergunta antes.",
                       "Clonar (Shift+Ctrl+Insert), em Compras realizadas: abre uma compra nova com o fornecedor, os itens e os custos da selecionada. O nº da nota vem em branco e a data é a de hoje.",
                       "✓ Dar entrada no estoque (F2): cria a compra concluída, aumenta o estoque e, a prazo, as contas a pagar. Em dinheiro, sai do caixa aberto deste computador.",
                       "A mesma nota XML importada duas vezes não dá entrada duas vezes.",
                       "Planilha do Excel antiga (.xls) não abre: salve como .xlsx ou .csv. Foto de lista escrita à mão é lida mal; prefira a lista impressa."])]},
    {"id": "compras", "cat": "Estoque", "titulo": "Compras de fornecedor",
     "chaves": "compra compras fornecedor custo entrada estoque contas pagar frete transporte transportadora cif fob",
     "blocos": [("p", "Lance os produtos com a quantidade e o preço, escolha o fornecedor, o número da nota, as datas de emissão e de entrada e as parcelas. Ao concluir o estoque aumenta e as contas a pagar são criadas. "
                      "Conversão: quantas unidades do produto vêm em cada uma comprada (caixa com 12 = 12; com embalagem cadastrada ela já vem preenchida). "
                      "O custo do produto vira a média entre o que havia e o que entrou (custo médio, como no original); ligando o desbloqueio em Configurações > Produtos, passa a ser o custo da última compra: (preço × quantidade − desconto) ÷ quantidade convertida. Lá também dá para o preço de venda acompanhar o custo, com a mesma margem. Frete, outros valores e IPI somam no total da compra e nas contas a pagar, "
                      "mas não mexem no custo (como no original: informe o preço já considerando esses valores, se quiser). "
                      "Preço zerado (brinde, doação) só com “Permitir compra com preço zerado” ligado em Configurações > Produtos. "
                      "Estornar a compra desfaz isso, também no custo; se a mercadoria já foi vendida (estoque menor que o comprado), o estorno é recusado."),
                ("l", ["Concluir (F2): escolha as formas de pagamento, como na venda. Em dinheiro, o programa pergunta se o dinheiro saiu do caixa aberto deste computador "
                       "(Sim: sai do caixa sozinho, como uma sangria) ou de onde veio (você digita: cofre, conta do banco…). A prazo e cheque pré-datado viram contas a pagar.",
                       "Concluída, a compra continua na tela só para ver, como no original. Feche e abra Compras para lançar outra.",
                       "Faltou pagar uma parte? Responda Não em “informar outra forma” e a compra fica não concluída com o que já foi pago: o estoque só entra quando terminar de pagar.",
                       "Guardar (Ctrl+S): guarda a compra sem concluir (não mexe no estoque nem nas contas). Na lista, selecione a compra não concluída e use ✓ Concluir (F2) para terminar. "
                       "Ao abrir a lista, o programa avisa se há compras não concluídas (dá para desligar em Configurações locais > Compras).",
                       "Estornar: tira do estoque, apaga as contas a pagar e devolve o dinheiro que saiu do caixa: ao mesmo caixa se ainda aberto; se já fechou, ao caixa aberto deste computador; se nenhum estiver aberto, estorna e avisa."]),
                ("l", ["Transporte (F7 na compra, ou botão na lista): escolha a modalidade do frete. No CIF (por conta do remetente) o frete fica dentro do total da compra. "
                       "No FOB (por conta do destinatário), por conta de terceiros ou próprio do destinatário, o frete e os outros valores saem do total e são pagos à parte.",
                       "Frete à parte: escolha a transportadora e clique em Pagar e concluir (F2). A prazo, vira uma conta a pagar em nome da transportadora, separada da do fornecedor. "
                       "A compra só pode ser concluída depois do transporte.",
                       "Configurações gerais > Produtos > “Frete à parte: concluir junto com a compra” (vem desligado): ao concluir a compra, o frete vira sozinho uma conta a pagar da transportadora, com o mesmo prazo das outras contas a prazo.",
                       "Para mudar o frete depois de pago, estorne o transporte antes. Ao estornar a compra, o programa pergunta se estorna o transporte junto."]),
                ("l", ["Relatórios ▾ (na lista de compras): Esta compra (os itens da compra selecionada), Listagem de compras, Produtos comprados "
                       "(quantidade na unidade do produto e custo médio) e Total de compra por data de entrada, por mês de entrada e por fornecedor. "
                       "Compras estornadas não entram."])]},
    {"id": "estoque", "cat": "Estoque", "titulo": "Baixa de estoque (perda, consumo, doação)",
     "chaves": "estoque baixa perda consumo doacao quebra vencido furtado donatario guia extrato relatorio",
     "blocos": [("p", "Tira produtos do estoque sem fazer venda. F2 conclui. A lista de baixas mostra o histórico."),
                ("l", ["Data: já vem a de hoje; pode trocar (dd/mm/aaaa).",
                       "Perda: escolha o motivo (DANIFICADO, VENCIDO, FURTADO, PERDA DE PESO, OUTRO).",
                       "Doação: diga o donatário (quem recebe). Consumo interno: produtos usados pela própria loja.",
                       "Cada item mostra unidade, preço de custo e de venda e os totais; embaixo, Itens, Total custo e Total venda.",
                       "Sem estoque suficiente o registro é recusado, como na venda. Para deixar o estoque ficar negativo: "
                       "Configurações > Vendas > Permitir venda sem estoque disponível.",
                       "Estornar: os produtos voltam ao estoque.",
                       "Relatórios ▾: Guia de doação (da doação escolhida), Perdas (Extrato, Total por motivo, Total por produto), "
                       "Consumo interno e Doações (Extrato, Total por produto). Estornados não entram."])]},
    {"id": "cheques", "cat": "Financeiro", "titulo": "Cheques",
     "chaves": "cheque cheques compensar baixar estornar baixa devolvido banco pendentes consulta cpf cnpj relatorio",
     "blocos": [("p", "Cadastre o cheque (emitente, CPF/CNPJ, banco, agência, conta, número, valor, emissão, bom para e, se quiser, "
                      "a venda e a conta a receber ligada). A lista mostra a situação, a data da baixa e a venda de cada um."),
                ("l", ["Depositar: marca como depositado. ✓ Baixar: compensa na data escolhida (vem a de hoje) e baixa a conta ligada.",
                       "↶ Estornar baixa: o cheque volta para a carteira e a conta ligada volta a ficar em aberto.",
                       "Devolvido: cheque que voltou do banco. Excluir: apaga o cheque (se ele tinha baixado uma conta, a baixa é estornada).",
                       "Consultas ▾: Cheques pendentes, Cheques pendentes até uma data, Consulta personalizada "
                       "(texto, período do bom para, valor e situação) e Mostrar todos.",
                       "Relatório: quantidade e total de cheques recebidos, baixados e a receber no período."])]},
    {"id": "listas", "cat": "Vendas", "titulo": "Listas de pedido",
     "chaves": "lista pedido whatsapp enviar compra fornecedor repor reposicao estoque minimo zerado enviada data hora",
     "blocos": [("p", "Monte uma lista de produtos com quantidades para pedir ao fornecedor ou separar uma encomenda. Dá para copiar o texto ou mandar pelo WhatsApp."),
                ("l", ["Fornecedor e Contato: escolha para quem é a lista e quem atende por lá. Os contatos vêm da ficha do fornecedor (Pessoas) e das listas anteriores; dá para escrever outro.",
                       "Cabeçalho: “Lista para nome do fornecedor”, o contato e o nome da sua loja entram sozinhos. Pode escrever o que quiser no lugar; ↺ Automático volta ao de antes.",
                       "Unidade de cada item: UN, caixa, fardo… Para mudar um item que já está na lista, dê dois cliques nele."]),
                ("p", "Lista automática de reposição:"),
                ("l", ["No cadastro do produto (aba Principal), escolha o Fornecedor e marque “Avisar para repor” = Sim.",
                       "Ao concluir uma venda (Vendas, PDV ou celular) em que o produto zerou ou chegou no estoque mínimo, "
                       "aparece a pergunta “Pôr na lista de pedido do fornecedor?”.",
                       "Cada fornecedor tem uma lista aberta (“Pedido - nome do fornecedor”) que vai juntando os itens de "
                       "várias vendas. Produto sem fornecedor vai para “Pedido (produtos sem fornecedor)”.",
                       "A quantidade sugerida repõe até o dobro do estoque mínimo (pelo menos 1); dá para mudar na lista.",
                       "Cada lista mostra se já foi enviada e as datas com hora (criada, alterada, enviada). Ao mandar "
                       "pelo WhatsApp, o programa pergunta se marca como enviada; depois disso, os próximos itens daquele "
                       "fornecedor vão para uma lista nova. O botão “Marcar como enviada / não enviada” muda à mão."])]},
    {"id": "tabelas", "cat": "Vendas", "titulo": "Tabelas de preço",
     "chaves": "tabela preco atacado varejo desconto acrescimo percentual padrao f7 todas as tabelas permissao",
     "blocos": [("p", "Crie tabelas (ex.: atacado) com um percentual sobre o preço normal ou preços por produto. Na venda, troque a tabela com F7."),
                ("l", ["Procurar produto: digite parte do código ou do nome. A lista mostra até 300 por vez.",
                "O percentual é um só: negativo é desconto, positivo é acréscimo (a tabela nunca tem os dois).",
                       "A tabela Padrão é o preço normal do produto (“— preço normal —” na venda); é a que toda venda nova usa.",
                       "Preço em todas as tabelas: na lista de sugestões do produto (venda/orçamento) marque o produto e tecle F7; "
                       "em Consultar preços, marque o produto e tecle F5 (F6 mostra as últimas vendas e F7 as últimas compras).",
                       "Quem pode ver e quem pode alterar as tabelas se escolhe no Gerenciador de usuários (permissões “Ver/Alterar tabelas de preço”)."])]},
    {"id": "config", "cat": "Configurações", "titulo": "Configurações gerais",
     "chaves": "configuracao configuracoes geral empresa logo pix crediario aparencia vendas impressao backup textos limite letras observacao 40 80 data preco zerado cheque titulo rodape orcamento",
     "blocos": [("p", "Só o administrador abre. Vale para todos os computadores. À esquerda as páginas, à direita as opções; Salvar grava."),
                ("l", ["Geral: nome, CPF/CNPJ, inscrição estadual, endereço e telefone da empresa (saem no pedido, se marcado nas locais).",
                       "Produtos: unidades, promoções vencidas, balança e moeda por extenso.",
                       "Vendas: como no original, depois de concluir a tela fica na venda concluída e nada imprime sozinho (o ícone de imprimir "
                       "imprime). São opções nossas, desligadas: imprimir ao concluir e já abrir uma nova venda com o mesmo vendedor. "
                       "O PDV tem a opção dele de imprimir, que vem ligada. Também aqui: vendedor obrigatório, leitor, estoque negativo, desconto máximo, casas do preço, juros. "
                       "Como no original (desligadas): mudar a data da venda; atualizar a data ao concluir a venda não concluída ou a devolução guardada; "
                       "mudar o preço (só quem tem a permissão “Alterar o preço na venda”, e aí sem desconto máximo; na lista de itens, "
                       "Enter e setas até a coluna Preço); preço zerado (cortesia); pedir os dados do cheque (grava em Cheques recebidos, "
                       "um por parcela no pré-datado). Título e rodapés do pedido (folha e bobina). "
                       "Hora da venda: o OpenSAC guarda a hora (o original só guarda a data). Ao exportar para o original ela vai no começo "
                       "da observação (“Hora 14:32:05 | …”) e, ao importar de volta, volta para o lugar dela.",
                       "Aviso do cadastro do cliente: pode aparecer também ao concluir a venda e ao imprimir a venda ou o orçamento (vem desligado).",
                       "Orçamentos: preço zerado, título e rodapés do orçamento.",
                       "Comissão e ST/ICMS do item (opções em Vendas + permissões): na venda, marque o item e tecle Ctrl+I. "
                       "A comissão mudada vale nos relatórios de comissão e vai para o Tecnobyte ao exportar.",
                       "Geral > Números e códigos: casas do desconto em %; autocodificação de clientes (faixa de códigos mínimo e máximo).",
                       "Crediário > Bloqueios e avisos: bloquear por limite insuficiente (ligado) e por atraso maior que N dias "
                       "(0 = desligado); quem tem a permissão de liberar crédito passa por cima. Alterar a data do recebimento. "
                       "Verificar a situação do cliente ao imprimir orçamento/pedido (avisa contas vencidas e limite estourado).",
                       "Crediário: parcelas, prazos e limite do cliente.",
                       "Pagamento e Pix: taxas, chave Pix e prazos da maquininha.",
                       "Impressão: impressoras, papel e margem do pedido e do recibo.",
                       "Backup e Relatórios (logo da empresa)."]),
                ("p", "Geral > Textos > “Limitar textos ao tamanho do original” (vem ligada): observação da venda, compra, devolução e pré-venda "
                      "até 80 letras; das contas, baixas e cheques até 40; histórico do banco até 50. Desligue para escrever à vontade. "
                      "Ao exportar de volta para o Tecnobyte, cada texto é cortado no tamanho do campo de lá (o resto fica só no OpenSAC)."),
                ("p", "O que é só deste computador fica em Configurações locais.")]},
    {"id": "config_local", "cat": "Configurações", "titulo": "Configurações locais (só este computador)",
     "chaves": "configuracao local computador tema cor fundo hora relogio ajustar servidor dica ponto virgula servidor conexao teste lembretes proxy cep colunas "
                "duplicata promissoria pedido impresso estoque minimo ordenar carne recibo papel carta personalizado pre-impresso "
                "zebrada acentos comandos ascii vias etiqueta titulo assinatura",
     "blocos": [("p", "Ferramentas > Configurações locais. Qualquer usuário abre. À esquerda as páginas (dá para pesquisar), à direita as opções; OK grava."),
                ("p", "Página “Original × OpenSAC”: o botão Tudo do OpenSAC liga de uma vez o que ele trouxe de novo "
               "(vem tudo desligado: cartões de totais, etiqueta de situação, barra de status, observações em duas linhas, lista em colunas ao "
               "digitar produto, lista ao digitar cliente/vendedor e Enter passando de campo). Tudo como o original desliga de novo. Ou marque só o que quiser manter."),
                ("p", "Na primeira vez que alguém entra neste computador, o OpenSAC pergunta isso numa caixinha. Respondida, ela não volta: "
               "depois só muda aqui. É só aparência e teclado, não mexe nos dados."),
         ("l", ["Geral: ponto vira vírgula, ordenar ao clicar no título da coluna, aviso de backup, endereço pelo CEP, dica ao entrar.",
                       "Hora: “Ajustar a data/hora com a do servidor ao entrar” acerta o relógio deste computador (o Windows precisa deixar; se não deixar, vale a outra opção: bloquear a entrada quando a hora difere mais de 30 min).",
                       "Aparência: tema, fundo das janelas, cores e imagem do menu inicial.",
                       "Produtos: o que aparece na lista de sugestões ao procurar produto (barras, referência, estoque…).",
                       "Pessoas: colunas do Localizar (…) e o tipo (física/jurídica) que já vem no cadastro novo.",
                       "Conexão: endereço do servidor. Internet: proxy (se a loja usa; com usuário e senha, se o proxy pedir). Teste de conexão: confere servidor e internet.",
                       "Lembretes: o que a janela Lembretes avisa ao entrar.",
                       "Orçamentos e Vendas: colunas extras dos itens (barras, NCM, custo, comissão, markup…), só produtos com "
                       "estoque, aviso de estoque mínimo, vendas não concluídas ao abrir e o painel “Adicionar produto” (opcional).",
                       "Relatórios da venda/orçamento: código impresso (código, barras ou referência), ordem dos itens e os dados "
                       "do cabeçalho do pedido.",
                       "Relatórios da venda/orçamento também: local de assinatura, reduzir o espaçamento e o que sai no "
                       "pedido em bobina (endereço, e-mail e telefone da empresa, data e hora, dados do cliente, assinatura).",
                       "Opções do original, desligadas: localidade do cliente na lista de vendas abertas, coluna Unit. com desc. (preço já com o desconto) e orçamento sem a descrição dos itens (pergunta ao imprimir).",
                       "Devoluções: colunas extras. Duplicata: condições impressas (texto livre e juro de mora/mora diária).",
                       "Promissória: modelo (comum ou pré-impresso), numeração (código da parcela ou nº do documento), "
                       "praça de pagamento e papel. Carnê: modelo (desenhado, simples ou pré-impresso) e papel.",
                       "Pré-impresso: sai só os dados; se ficar torto no formulário, ajuste os mm para a direita/para baixo.",
                       "Papel: A4, Carta ou Personalizado (largura × altura em mm). Recibo: papel (ou o das Configurações gerais).",
                       "Relatórios: zebrado na tela e imprimir sem acentos. Bobina: vias e comandos da impressora em números "
                       "ASCII separados por vírgula (ex.: 27,109 = corte).",
                       "Produtos: título que sai em cima de cada etiqueta de produto."])]},
    {"id": "bandeiras", "cat": "Cadastros", "titulo": "Cartões e bandeiras (taxa e prazo da maquininha)",
     "chaves": "cartao cartoes bandeira visa master elo taxa prazo maquininha operadora debito credito",
     "blocos": [("p", "Cadastro > Cartões e bandeiras. Cada bandeira tem a taxa que a operadora desconta e os dias até o dinheiro cair, "
                      "no débito e no crédito. Não muda o preço cobrado do cliente."),
                ("l", ["Para usar: Configurações gerais > Pagamento e Pix > marque “Taxa e prazo por bandeira”.",
                       "Na venda em cartão (F2) o caixa escolhe a bandeira, se quiser. Ligado: os Cartões e Pix usam a taxa e o prazo dela.",
                       "Administradoras…: quem opera a maquininha (Cielo, Stone…). É a primeira pergunta do pagamento via cartão.",
                       "Desligado: vale a taxa e o prazo gerais da página Pagamento e Pix, como antes.",
                       "Bandeira com vendas não pode ser excluída: desmarque “Ativa” para ela sumir da venda."])]},
    {"id": "maquininha", "cat": "Cadastros", "titulo": "Maquininha pela internet (TEF)",
     "chaves": "maquininha tef pos smarttef tefpos cartao pix integrada cobrar aguardando pagamento estorno terminal",
     "blocos": [("p", "Vem desligada. Serve só para quem contratou o SmartTEF ou o TEFPos, serviços pagos à parte: a venda manda o valor e a "
                      "maquininha já abre para o cliente passar o cartão. Maquininha comum não muda nada: passe o cartão nela e registre a venda, como sempre."),
                ("l", ["Ligar: Cadastro > Maquininhas pela internet > escolha o serviço, cole as chaves que ele passou e Salvar. Depois use "
                       "Buscar no serviço (F5) ou Nova para cadastrar cada maquininha pelo número de série.",
                       "Na venda (F2) em cartão: aparece “Aguardando pagamento…”. Aprovado, a venda segue com o comprovante e a autorização preenchidos. "
                       "Negado ou cancelado, volta para você escolher outra forma. No Pix, pergunta se é para cobrar na maquininha.",
                       "O valor mínimo é R$ 1,00. No crédito parcelado, escolha se o juro é da loja ou do cliente.",
                       "Movimentação > Pagamentos na maquininha: tudo que foi mandado para ela. Em vermelho, o que foi aprovado e não ficou em nenhuma venda. "
                       "Se você cobrar de novo o mesmo valor em até uma hora, o programa oferece usar esse pagamento, para o cliente não pagar duas vezes.",
                       "“Conferir na maquininha” quer dizer que a internet caiu no meio: olhe nela se o cartão passou antes de cobrar de novo.",
                       "Estornar a venda pergunta se é para devolver o dinheiro ao cartão. O pagamento de uma venda só pode ser estornado depois dela.",
                       "As chaves ficam só no computador do servidor: não vão no backup. Ao trocar de servidor, digite de novo."])]},
    {"id": "ramo", "cat": "Configurações", "titulo": "Ramo da loja (mercado, roupa, oficina, salão…)",
     "chaves": "ramo comercio tipo de loja campos extras placa tamanho cor mesa validade servico oficina roupa salao restaurante farmacia pedir falta",
     "blocos": [("p", "O OpenSAC com os campos do seu comércio: tamanho e cor na loja de roupa, placa na oficina, mesa no restaurante. "
                      "Sem ramo escolhido, as telas ficam como sempre."),
                ("l", ["Ferramentas > Ramo da loja: escolha o ramo, clique em “Usar este ramo” e desmarque o que não usa.",
                       "Em Vendas e no PDV aparece um botão com os campos (por exemplo “Placa, Veículo…”). Em Produtos e em Pessoas, o botão "
                       "“Dados do ramo”. Se o cadastro estiver aberto para alterar, ele é salvo antes.",
                       "Faltou algum campo? Novo campo (Ctrl+Insert): dê o nome e diga onde ele aparece e o que se escreve nele. Dá para criar "
                       "grupos e unidades na mesma tela.",
                       "O que não der para adicionar, use “Pedir o que falta”. “Copiar os pedidos” junta tudo para mandar pelo WhatsApp.",
                       "O que for marcado para sair impresso vai no pedido. Em Localizar venda, a busca acha pela placa e pelos outros campos.",
                       "Serviço (mão de obra, corte): marque em “Dados do ramo” do produto. Ele vende sem ter estoque. "
                       "Na volta para o Tecnobyte ele vai no grupo SERVIÇOS, com 999 de estoque, para lá não ficar negativo.",
                       "Trocar de ramo não apaga nada: o que já foi preenchido fica guardado."])]},
    {"id": "tecnobyte", "cat": "Configurações", "titulo": "Tecnobyte ao vivo (app e caixa juntos com o original)",
     "chaves": "tecnobyte sac ao vivo ponte integracao firebird dados.fdb celular app consultar original copia espelho caixa somar",
     "blocos": [("p", "Para quem continua vendendo no Tecnobyte: o app do celular mostra os dados dele, e o caixa do OpenSAC soma as vendas feitas "
                      "nos dois programas. Vem desligado."),
                ("l", ["Ligar: Ferramentas > Tecnobyte ao vivo. Informe o banco (o arquivo dados.fdb, no computador do Tecnobyte), use "
                       "Testar ligação, marque Ligar e Salvar.",
                       "Sem a mão dupla, o OpenSAC só lê o Tecnobyte: o próprio banco recusa qualquer gravação nossa.",
                       "A primeira cópia lê tudo e pode demorar. Depois vem só o que mudou.",
                       "“Trazer na hora”: a cada 5 segundos o OpenSAC pergunta ao banco se alguém mexeu em algo. Se não, não lê nada (não pesa "
                       "no computador). Se sim, traz só aquilo: venda, estorno, promoção, preço, estoque, compra, orçamento, pessoa, usuário, "
                       "conta feita ou recebida. O app atualiza a lista sozinho.",
                       "Computador lento: a leitura usa só o que sobra do processador e descansa mais quando demora. Se ainda pesar, desmarque "
                       "“Trazer na hora”: aí lê só na conferência, a cada tantos minutos.",
                       "Usuário criado no Tecnobyte aparece em Usuários como “sem acesso”: escolha uma senha para ele entrar aqui.",
                       "No app, sem a mão dupla: vendas, produtos, clientes, contas e relatórios são os do Tecnobyte, só para consultar. "
                       "Para vender ou alterar, use o Tecnobyte.",
                       "Caixa: abra, faça sangria e suprimento e feche no OpenSAC. As vendas, recebimentos e pagamentos feitos no Tecnobyte "
                       "entram no caixa que foi aberto primeiro, na hora, contados da abertura ao fechamento.",
                       "Aviso no celular: no app, Notificações > Venda grande. Coloque 0 no valor para avisar toda venda feita no Tecnobyte. "
                       "Venda estornada e estoque baixo de lá também avisam.",
                       "Computador do Tecnobyte desligado: o app mostra a última leitura e o caixa avisa que não conseguiu somar as mais novas.",
                       "Sem a mão dupla, os programas dos computadores continuam usando o banco do OpenSAC: nada muda neles.",
                       "Pode fechar a tela do OpenSAC: quem lê o Tecnobyte é o servidor, que liga com o Windows e não tem janela.",
                       "“Mostrar o ícone do servidor perto do relógio”: um ícone na área de notificação (às vezes atrás da setinha ^). Pare o "
                       "mouse em cima para ver a última leitura; dois cliques abrem o OpenSAC; o botão direito lê agora ou desliga o servidor."]),
                ("p", "Mão dupla (vem desligada): os dois programas trabalham juntos. O que for feito no OpenSAC, no PC ou no celular, é gravado no "
                      "Tecnobyte, e o que for feito nele aparece aqui."),
                ("l", ["Ligar: a mesma tela, marque Mão dupla e Salvar. Antes de gravar qualquer coisa, é feito um backup do Tecnobyte (na pasta do "
                       "banco dele) e outro do OpenSAC. O OpenSAC passa a usar os dados do Tecnobyte.",
                       "A numeração é uma só: se um fez a venda 100, a próxima é a 101, em qualquer um dos dois.",
                       "Para ver no Tecnobyte o que foi feito aqui, feche a tela dele (Vendas, Produtos...) e abra de novo.",
                       "Computador do Tecnobyte desligado: dá para vender. A venda fica com número provisório e recebe o definitivo sozinha quando ele "
                       "voltar. Alterar cadastros, contas e estoque só com ele ligado.",
                       "Vendas esperando: mostra as que ainda não entraram. Se o Tecnobyte recusar uma, aparece o motivo; corrija e clique em Mandar de novo, ou Descartar.",
                       "Desligar: o OpenSAC fica com os dados de agora e cada programa segue sozinho."])]},
    {"id": "copia", "cat": "Configurações", "titulo": "Trabalhar com o servidor desligado (última cópia do banco)",
     "chaves": "servidor desligado offline sem servidor copia banco terminal sincronizar outro computador casa escritorio ultima copia conferir",
     "blocos": [("p", "Para quem usa dois computadores: o servidor fica onde se vende, e o terminal, em outro computador, continua abrindo a loja com o "
                      "servidor desligado. Vem desligado."),
                ("l", ["Ligar: no terminal, entre com o administrador, abra Ferramentas > Trabalhar com o servidor desligado, marque Ligar e Salvar.",
                       "A primeira cópia traz o banco inteiro. Depois vem só o que mudou, a cada tantos minutos e ao fechar o programa. A cópia só "
                       "atualiza com o OpenSAC aberto neste terminal e o servidor ligado.",
                       "Servidor desligado: na tela de entrada aparece “Usar a última cópia”, com o dia e a hora dela. O usuário e a senha são os mesmos.",
                       "Na cópia dá para consultar, vender, cadastrar, receber contas e mudar configurações. Usuários, senhas, backup, maquininha, impressão pelo celular e "
                       "Tecnobyte ao vivo só com o servidor ligado.",
                       "As vendas feitas na cópia têm número provisório. Quando entram no servidor recebem o número definitivo, na sequência dele (e do "
                       "Tecnobyte, se a mão dupla estiver ligada).",
                       "Quando o servidor volta, o programa pergunta se quer voltar para ele, e o que foi feito entra lá. Se o programa estava fechado, "
                       "entra assim que você abrir.",
                       "O estoque soma os dois lados: se cada um vendeu 1, saem 2.",
                       "Conferir: se o servidor e a cópia mudaram a mesma coisa (o preço de um produto, por exemplo), nada é gravado por cima. Fica na lista "
                       "desta tela, e você escolhe Mandar assim mesmo (vale o daqui) ou Descartar (vale o do servidor).",
                       "Segurança: a cópia tem todos os dados da loja. Em Computadores com cópia o administrador vê quem tem e tira a autorização.",
                       "Desligar apaga a cópia deste computador."])]},
    {"id": "boleto", "cat": "Financeiro", "titulo": "Boleto bancário (cobranças, emitir, receber e consultar)",
     "chaves": "boleto bancario cobranca convenio carteira nosso numero linha digitavel codigo de barras receber extrato febraban",
     "blocos": [("p", "O boleto só é pago pelo banco se a loja tiver convênio de cobrança (contrato) com ele. "
                      "Bancos aceitos: Banco do Brasil, Santander, Caixa, Bradesco, Itaú e Sicoob."),
                ("l", ["Cadastro > Cobranças bancárias: os dados do contrato (agência, conta, carteira, código do beneficiário "
                       "ou convênio) e a conta bancária onde o dinheiro cai. O próximo número nunca volta para trás. "
                       "Espécie e aceite podem ser próprios da cobrança (vazio = os das Configurações). Numeração automática: "
                       "o nº do boleto é o código da conta a receber. Manual: quando o banco dá uma faixa (ex.: Sicoob), "
                       "ponha o mínimo, o máximo e o próximo; ao acabar a faixa, o programa avisa.",
                       "Configurações gerais > Boleto bancário: modelo (folha completa ou papel do banco), local de pagamento, "
                       "espécie, aceite, moeda, instruções 1 a 3, instrução de juros e se a observação da venda sai no "
                       "boleto (sempre, perguntar ou não).",
                       "Emitir: Contas a receber (ou Contas do cliente) > marque as contas > botão 🏦 Boleto. "
                       "Com mais de uma cobrança ativa, o programa pergunta qual. Sai o PDF com a ficha de compensação "
                       "e o código de barras, pronto para imprimir. Na venda a prazo: Relatórios > Boletos (um para "
                       "cada parcela em aberto).",
                       "Imprimir de novo a mesma conta não gasta número novo: sai o mesmo boleto. Se o valor ou o vencimento "
                       "mudou, o antigo é cancelado e sai outro.",
                       "Movimentação > Receber boleto: escolha a cobrança, digite o número do boleto (do extrato de cobrança "
                       "do banco) e a data. O resto vem sozinho, com o juro até a data. A conta é baixada e a entrada "
                       "vai para a conta bancária da cobrança.",
                       "Movimentação > Boletos bancários: consulta por situação, cobrança, vencimento, emissão, recebimento e "
                       "faixa de números. Dali dá para imprimir (Ctrl+P), receber (F2) e cancelar.",
                       "Registro pela internet (vem desligado; precisa de contrato de cobrança por API com o banco): Cadastro > Cobranças bancárias > "
                       "marque a cobrança > Registro pela internet. Bancos: Banco do Brasil, Sicoob, Inter e Asaas. Cole as chaves do banco e, no Sicoob e no "
                       "Inter, escolha os arquivos do certificado. As chaves ficam só no computador do servidor e não vão no backup.",
                       "Com o registro ligado, gerar o boleto já manda para o banco. Se ele recusar, o motivo aparece em Boletos bancários: corrija e use Registrar. "
                       "Conciliar pergunta ao banco quais foram pagos e dá baixa sozinho. Mudar vencimento muda no banco, no boleto e na conta (no Inter, não dá). "
                       "Cancelar aqui cancela no banco também.",
                       "Cancelar um boleto não apaga a conta a receber: ela continua em aberto. Boleto já recebido não se "
                       "cancela: estorne o recebimento na conta antes."])]},
    {"id": "bancario", "cat": "Financeiro", "titulo": "Movimento bancário e contas (caixa e bancos)",
     "chaves": "ofx importar extrato banco bancario conta caixa extrato saldo deposito transferencia entrada saida credito debito compensar compensacao pendencias",
     "blocos": [("p", "Cadastro > Bancário: cadastre cada lugar onde fica dinheiro (Caixa da loja, Banco do Brasil…) com o "
                      "saldo inicial. Movimentação > Movimento bancário: escolha a conta e o período e veja o extrato."),
                ("l", ["＋ Entrada (Ctrl+Insert): dinheiro que entrou. － Saída: dinheiro que saiu (contas pagas, sangria…).",
                       "⇄ Transferência: tira de uma conta e põe na outra de uma vez (ex.: depósito do caixa no banco).",
                       "Excluir (Delete) apaga o lançamento; numa transferência saem as duas pontas.",
                       "Alterar (Ctrl+Enter ou duplo clique): pendente muda tudo; compensado, só o histórico. O que veio de venda, conta ou compra não muda valor nem conta.",
                       "Opções ▾ > Cancelar lançamento: sai do extrato e do saldo, mas fica guardado. Desfazer cancelamento traz de volta como pendente.",
                       "Consultas ▾ > Consultar origem: abre a venda ou a compra que criou o lançamento.",
                       "⤓ Importar extrato (OFX): baixe o extrato no banco em OFX e selecione o arquivo. O que já foi importado aparece em cinza e não entra de novo.",
                       "Embaixo: saldo anterior ao período, entradas, saídas e saldo final. Saldo negativo fica em vermelho.",
                       "Conta com lançamentos não se exclui: em Alterar, marque Ativa = Não (o histórico fica guardado).",
                       "Cada lançamento tem emissão, vencimento, número do documento, histórico e data de compensação "
                       "(quando apareceu no extrato do banco). Sem data de compensação ele fica pendente (em laranja).",
                       "✓ Compensar: grava a data da compensação. ↶ Estornar compensação: volta a ficar pendente. "
                       "Transferências já entram compensadas.",
                       "Consultas ▾: Pendências, Pendências até (vencimento até a data) e Consulta personalizada "
                       "(conta, histórico/documento, emissão, vencimento, compensação, valor, situação).",
                       "Relatórios ▾: Saldos (todas as contas: compensado, pendente e saldo) e o extrato desta conta para imprimir."])]},
    {"id": "janelas", "cat": "Começando", "titulo": "Janelas: abrir, fechar, salvar alterações e colunas",
     "chaves": "janela tela abrir fechar salvar alteracoes duas vezes frente menu coluna largura ordem tamanho restaurar espaco marcar observacao alterado outro computador perdeu compra",
     "blocos": [("l", ["Cada tela abre uma vez só: clicar de novo no menu traz a que já está aberta. Quer várias? Configurações locais > Geral.",
                       "Fechou com algo digitado: “Deseja salvar as alterações?”. Sim grava, Não descarta, Cancelar volta para a tela. Sair do programa também pergunta.",
                       "Venda, compra, perda, consumo e doação não se perdem se faltar energia: ao abrir a tela de novo, o programa pergunta se continua.",
                       "O tamanho da janela, a largura das colunas e a ordem da lista ficam guardados. Para voltar ao de fábrica: botão direito na lista > Restaurar colunas.",
                       "Nas listas em que dá para marcar várias linhas, Espaço marca e desmarca, e as setas andam sem perder o que está marcado.",
                       "Se outro computador mudar o mesmo cadastro enquanto você altera, o programa não grava por cima: cancele, clique em Atualizar e altere de novo.",
                       "A observação de venda, compra, saída e devolução pode ser corrigida mesmo depois de concluir (botão Obs. ou Observações)."])]},
    {"id": "localizar", "cat": "Começando", "titulo": "Localizar (cliente, vendedor e cadastros)",
     "chaves": "localizar pesquisar filtro comeca igual termina contem partes cliente vendedor cpf telefone email",
     "blocos": [("p", "Escolha o campo, o jeito de comparar e digite. A lista filtra enquanto você digita; Enter ou duplo clique escolhe."),
                ("l", ["Começa com: o texto do campo começa com o que você digitou.", "Igual a: exatamente igual.",
                       "Termina com: o final do texto.", "Contém: em qualquer parte.",
                       "Contém as partes: todas as palavras digitadas, em qualquer ordem (ex.: “silva maria” acha Maria da Silva)."])]},
    {"id": "lembretes", "cat": "Financeiro", "titulo": "Lembretes (contas vencendo e aniversariantes)",
     "chaves": "lembrete lembretes vencimento atraso aniversario aniversariante receber pagar juros",
     "blocos": [("p", "Abre sozinha ao entrar quando há contas vencidas ou vencendo hoje, ou aniversariantes do dia. Também em Ferramentas > Lembretes."),
                ("l", ["Azul: vence hoje. Vermelho: em atraso. Atraso em dias, valor sem e com juros e os totais embaixo.",
                       "Atualizar (F5) busca de novo. Detalhes (Enter ou duplo clique) abre a ficha da conta marcada, com o botão Receber (F2).",
                       "Configurar abre Configurações locais > Lembretes para escolher o que lembrar.",
                       "Mostra no máximo 500 contas, as mais recentes primeiro."])]},
    {"id": "solucionador", "cat": "Começando", "titulo": "Solucionador de problemas e janela de erro",
     "chaves": "solucionador erro problema conexao rede banco internet pesquisar",
     "blocos": [("p", "O solucionador testa o servidor, a rede, a senha e o banco e diz em português o que fazer. "
                      "Na janela de erro, copie ou salve o relatório, abra o solucionador ou use “Pesquisar na internet” (a busca leva só o tipo e a mensagem do erro).")]},
    {"id": "suporte", "cat": "Começando", "titulo": "Suporte técnico (ferramentas, informações, rede)",
     "chaves": "suporte tecnico ferramentas informacoes rede ping porta ip firewall impressora painel de controle windows manutencao",
     "blocos": [
         ("p", "Reúne o que um técnico usa para resolver problemas, na mesma ideia do suporte remoto do fornecedor anterior. "
               "Fica em Ferramentas > Suporte técnico, em Ajuda e no botão 🛠 do Solucionador."),
         ("l", ["Ferramentas: atalhos do Windows (Bloco de notas, Prompt, Painel de controle, Serviços, Firewall, Impressoras, Gerenciador de dispositivos…).",
                "Informações: sistema, processador, IP, nome do computador, resolução e memória (total, em uso e livre). Útil para saber se o computador aguenta.",
                "Rede: Ping e Ping na porta. O endereço do servidor já vem preenchido; se a porta 8080 não responde, o firewall ou o endereço estão errados.",
                "Para um diagnóstico completo do OpenSAC (banco, servidor, senha) use o Solucionador."])]},
    {"id": "atalhos", "cat": "Começando", "titulo": "Atalhos de teclado",
     "chaves": "atalho tecla f1 f2 f3 f12 enter tab calculadora ctrl l localizar",
     "blocos": [
         ("l", ["F1: mostra as teclas da tela em que você está", "F2: forma de pagamento e concluir a venda", "F3: cadastra cliente novo sem sair da venda",
                "F12 (ou Ctrl+Alt+C): calculadora em qualquer tela",
                "Ctrl+Alt+J: lista das janelas abertas; Enter traz a escolhida para a frente",
                "Ctrl + L: localizar, em qualquer janela — em Vendas localiza venda, em Produtos produto, em Pessoas pessoa, em Contas o cliente/fornecedor, no PDV as vendas, em Compras as compras; nas demais vai para o campo de busca",
                "Enter ou Tab no campo do produto: adiciona o item", "Ctrl + Delete: remove o item selecionado",
                "Ctrl + G: guarda a venda para terminar depois", "F4: vendas pendentes (guardadas com Ctrl + G)", "F7: troca a tabela de preço da venda",
                "Enter numa caixa de texto: passa para a próxima. Onde o Enter já faz algo (pesquisar, OK, "
                "adicionar item), ele continua fazendo isso.",
                "Tab e Shift + Tab: campo seguinte / anterior, na ordem do original. Os campos só de leitura são pulados.",
                "Clicar num campo seleciona tudo o que está nele: é só digitar por cima. Clique de novo para pôr o cursor num ponto do texto.",
                "↑ / ↓ numa caixa de uma linha: campo anterior / seguinte. Numa lista: a primeira seta marca a primeira linha."])]},
]


def _norma(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", texto.lower()) if not unicodedata.combining(c))


def _texto_do_topico(t: dict) -> str:
    partes = [t["titulo"], t["cat"], t["chaves"]]
    for b in t["blocos"]:
        if b[0] in ("p", "h", "dica", "link"):
            partes.append(b[1])
        elif b[0] == "l":
            partes.extend(b[1])
        elif b[0] == "img":
            partes.extend(b[4])
    return _norma(" ".join(partes))


def buscar(consulta: str, topicos=None) -> list[dict]:
    """Todas as palavras da busca precisam aparecer no tópico (sem acento, sem maiúsculas)."""
    palavras = _norma(consulta).split()
    return [t for t in (TOPICOS if topicos is None else topicos) if all(p in _texto_do_topico(t) for p in palavras)]


