/* Ajuda do app: o botão "?" do topo abre a ajuda da tela em que a pessoa está, em passos curtos.
   Texto simples, para quem nunca usou. Cada tela: [título, frase do que é, [passos], [dicas]]. */
"use strict";

const AJUDA_APP = {
  inicio: ["Início", "O resumo do dia da loja.", [
    "Veja quanto vendeu hoje, o que tem para receber e pagar e o que está atrasado.",
    "Toque num quadro para abrir a tela daquele assunto.",
    "O botão ⟳ lá em cima busca os números de novo."], [
    "Loja nova: na primeira entrada o app pergunta os dados da loja, o ramo, como você quer trabalhar e uma senha nova. Dá para pular qualquer parte; o que ficar para depois está em Configurações.",
    "“Conectar ao servidor” usa os dados do computador da loja. “Usar só neste aparelho” é o programa inteiro sem computador: os dados ficam aqui e funciona sem internet depois da primeira vez.",
    "Para trocar entre os dois, toque no bonequinho lá em cima e em “Mudar a forma de entrar”. Os dados de cada lado continuam onde estão.",
    "Usando só neste aparelho, dá para trazer tudo de um backup do Tecnobyte ou do OpenSAC: bonequinho, “Trazer dados de um backup”."]],
  ferramentas: ["Ferramentas", "O que se usa de vez em quando: mudanças em vários produtos, planilha, documentos, extrato e ligação com o Tecnobyte.", [
    "Toque na ferramenta que precisa. As que mudam muita coisa de uma vez pedem confirmação antes.",
    "Alterar vários produtos: escolha o grupo ou o fabricante e veja quantos entram antes de alterar.",
    "Importar de planilha: salve no Excel como CSV, escolha o arquivo e confira a prévia. Só grava quando tocar em Importar.",
    "Importar extrato: baixe o arquivo OFX no site do banco e marque o que quer trazer.",
    "Trabalhar junto com o Tecnobyte, Mão dupla: o que você faz no app é gravado no Tecnobyte, com a mesma sequência de números. Com o computador dele desligado, a venda espera e entra sozinha depois."],
    ["Faça um backup antes de zerar estoque ou mudar muitos preços.", "Só aparece o que o seu usuário pode usar."]],
  vender: ["Vender", "Fazer uma venda pelo celular, como no caixa.", [
    "Escolha o vendedor.",
    "Busque o produto pelo nome ou toque na câmera e aponte para o código de barras.",
    "Para mudar quantidade, preço ou desconto, toque no item.",
    "Toque em Pagar, escolha a forma (dinheiro, PIX, cartão, crediário) e confirme."],
    ["Ainda não vai receber? Toque em Deixar pendente. Em Pendentes você abre de novo, muda o que quiser e conclui: o número da venda é o mesmo. As pendentes do computador (F4) aparecem aqui, e as daqui aparecem lá.",
     "Dá para pagar em várias formas: lance uma parte e depois a outra.", "No PIX, marque “mostrar QR” para o cliente pagar pela tela."]],
  vendas: ["Vendas", "As vendas feitas na loja.", [
    "Toque numa venda para ver os itens e o pagamento.",
    "De lá dá para imprimir ou mandar o comprovante."]],
  produtos: ["Produtos", "Consultar e cadastrar produtos.", [
    "Busque pelo nome, código ou leia o código de barras com a câmera.",
    "Toque no produto para ver preço e estoque, alterar ou dar entrada.",
    "O + cadastra um produto novo."]],
  clientes: ["Clientes", "O cadastro dos clientes e o crediário de cada um.", [
    "Busque pelo nome, apelido, CPF ou telefone.",
    "☎ liga e WA abre o WhatsApp do cliente.",
    "Toque no cliente para ver quanto ele deve e receber uma parcela.",
    "“Aviso” no cadastro: o texto aparece quando alguém escolhe este cliente numa venda.",
    "“Ficha e cartas do SPC” faz os papéis em PDF para imprimir ou mandar."]],
  contas: ["Contas", "O que a loja tem a receber dos clientes e a pagar aos fornecedores.", [
    "Escolha Receber ou Pagar em cima.",
    "Toque numa conta para dar baixa (receber ou pagar). Os juros de atraso já vêm calculados."]],
  caixa: ["Caixa", "Abrir e fechar o caixa e tirar ou pôr dinheiro.", [
    "Abrir: diga quanto de troco tem na gaveta.",
    "Sangria: dinheiro que sai da gaveta. Suprimento: dinheiro que entra.",
    "O valor grande é tudo o que foi vendido, em todas as formas. “Dinheiro na gaveta” mostra a conta: troco inicial, vendas em dinheiro, suprimentos e sangrias.",
    "Fechar: conte o dinheiro e informe. O app mostra se sobrou ou faltou.",
    "Com o Tecnobyte ao vivo ligado, as vendas feitas lá entram na soma deste caixa."]],
  relatorios: ["Relatórios", "Relatórios em PDF.", [
    "Escolha o relatório e o período.",
    "Ele abre para ver, imprimir ou mandar pelo WhatsApp."]],
  listas: ["Listas de pedido", "O que pedir a cada fornecedor.", [
    "Os produtos marcados “avisar para repor” entram sozinhos na lista do fornecedor quando acabam.",
    "Toque numa lista para mudar as quantidades, trocar a unidade (UN, caixa, fardo…) ou pôr outros itens.",
    "Escolha o fornecedor e o contato (quem atende por lá). O cabeçalho “Lista para…” se faz sozinho, com o nome da sua loja, e você pode escrever outro.",
    "“Mandar pelo WhatsApp” envia a lista ao fornecedor. Depois marque como enviada."]],
  compras: ["Compras", "Dar entrada na mercadoria que chegou (a nota do fornecedor).", [
    "Toque no + .",
    "Escolha o fornecedor e digite o número da nota.",
    "Leia o código de cada produto com a câmera (ou busque pelo nome). Cada leitura soma 1.",
    "Confira a quantidade e o custo de cada item.",
    "Escolha como foi pago: a prazo vira contas a pagar; dinheiro sai do caixa.",
    "Toque em Salvar entrada: o estoque aumenta na hora."],
    ["Chegou a lista de papel? Toque em “Foto da lista” e tire a foto reta, de perto e com luz. O app lê o nome, a quantidade e o valor; confira o texto e toque em Continuar.",
     "O fornecedor mandou a nota (arquivo XML) ou uma planilha? Toque em “Arquivo”: o app lê tudo e acha os produtos.",
     "Quando o app não tem certeza do produto, ele pergunta “Esse produto é qual?” e mostra os parecidos. Toque no certo, busque outro ou marque que é novo.",
     "Caixa ou fardo? Em “Cada FD tem” ponha quantas unidades vêm dentro: o estoque entra em unidades.",
     "A margem % calcula o preço de venda novo em cima do custo. Vazio = o preço não muda. Se o preço novo ficar mais barato, aparece em vermelho.",
     "Produto que não existe na loja é cadastrado. Na próxima nota do mesmo fornecedor, ele já vem ligado.",
     "A foto é lida no próprio celular (não vai para a internet). Na 1ª vez ele baixa o leitor (uns 10 MB). Lista escrita à mão é lida mal.",
     "Errou? Abra a compra e toque em Estornar: o estoque volta e as contas a pagar somem."]],
  inventario: ["Inventário", "Contar o estoque da loja e corrigir o sistema.", [
    "Toque no + e dê um nome (ex.: Contagem de dezembro).",
    "Leia o código de cada produto com a câmera. Cada leitura soma a quantidade escolhida (normalmente 1).",
    "Se tem 12 iguais numa caixa, ponha 12 em “quantidade a somar” e leia uma vez.",
    "“Ver diferenças” mostra o que o sistema tem e o que você contou.",
    "Terminou? Toque em Concluir: o estoque fica igual ao que você contou."],
    ["Pode parar e continuar depois: o inventário fica aberto.", "Marque “zerar os não contados” só se contou a loja inteira."]],
  fornecedores: ["Fornecedores", "O cadastro de quem vende para a loja.", [
    "Busque pelo nome, CNPJ ou telefone.",
    "☎ liga e WA abre o WhatsApp do fornecedor.",
    "Toque no fornecedor para alterar ou ver as compras feitas com ele. O + cadastra um novo."]],
  devolucao: ["Devolução / troca", "Quando o cliente devolve um produto.", [
    "Digite o número da venda, ou leia o código do produto que o cliente trouxe.",
    "Escolha a venda certa na lista.",
    "Diga quantos de cada item estão voltando e o motivo.",
    "Toque em Devolver: o produto volta ao estoque."],
    ["Se a venda foi no crediário, o valor abate as parcelas em aberto.",
     "Se o caixa estiver aberto, o dinheiro devolvido sai dele. O app mostra quanto entregar ao cliente.",
     "Guardar para concluir depois não mexe em nada. A devolução aparece embaixo, em Guardadas para concluir."]],
  etiquetas: ["Etiquetas de preço", "Imprimir etiquetas com nome e preço.", [
    "Busque ou leia o código dos produtos. Cada leitura põe mais uma etiqueta.",
    "Ajuste quantas etiquetas de cada.",
    "Escolha o modelo e quantas colunas e linhas tem a folha.",
    "Toque em Imprimir e escolha a impressora da loja, ou em PDF para salvar e mandar."],
    ["Folha já usada pela metade? Em “Começar na”, ponha a posição da primeira etiqueta livre."]],
  boletos: ["Boletos", "Boleto bancário das vendas a prazo.", [
    "Para gerar: toque no +, escolha o cliente, marque as parcelas e o banco.",
    "Depois toque em “Mandar os boletos” e escolha o WhatsApp do cliente.",
    "Toque num boleto para copiar a linha digitável, mandar de novo, imprimir ou dar baixa quando ele pagar."],
    ["O banco (cobrança) é cadastrado no computador, uma vez só."]],
  promocoes: ["Promoções", "Preço mais barato por alguns dias.", [
    "Busque ou leia o código do produto.",
    "Digite o preço da promoção, ou a porcentagem de desconto.",
    "Escolha quando começa e quando termina e toque em Salvar.",
    "Para acabar antes, toque na promoção e em Encerrar."],
    ["No dia que termina, o preço volta sozinho ao normal.", "O mesmo produto pode ter várias promoções: uma por período e por tabela de preço."]],
  conferencia: ["Conferência de mercadoria", "Ver se o que chegou ou vai sair está certo.", [
    "Toque em Nova conferência, escolha Compra ou Venda e digite o número.",
    "Leia os produtos com a câmera. Cada leitura conta 1.",
    "A lista mostra o que falta e o que sobra.",
    "Toque em Concluir."],
    ["Para digitar a quantidade de uma vez, ligue “Conferência de mercadoria: permitir digitar a quantidade” em Configurações.", "A conferência não muda o estoque."]],
  saidas: ["Perdas, consumo e doações", "Tirar produto do estoque sem ser venda.", [
    "Escolha Perda, Consumo interno ou Doação e toque em Registrar.",
    "Busque ou leia os produtos e ajuste a quantidade.",
    "Na perda, escolha o motivo. Na doação, diga quem recebe.",
    "Toque em Tirar do estoque."], ["Errou? Toque no registro e em Estornar: o estoque volta."]],
  banco: ["Banco", "O dinheiro que está nas contas do banco.", [
    "Toque na conta para ver o extrato. Em Lançar, anote o que entrou ou saiu.",
    "Transferir passa dinheiro de uma conta para outra.",
    "“O que falta compensar” mostra o que ainda não caiu no banco. Toque e ponha a data em que caiu."]],
  tabelas: ["Tabelas de preço", "Outro preço para o mesmo produto.", [
    "Crie a tabela com um desconto (−10) ou acréscimo (10) em %.",
    "Toque na tabela para ver o preço de cada produto.",
    "Toque num produto para dar um preço próprio. Vazio = segue o ajuste em %."], ["Para usar na venda, escolha a tabela na tela Vender."]],
  auditoria: ["Quem fez o quê", "As últimas ações no sistema.", ["Cada linha mostra o que foi feito, quem fez e quando.", "Busque pelo nome do usuário ou pela ação."]],
  diagnostico: ["Solucionador de problemas", "Confere este aparelho e os dados da loja e diz o que fazer em cada caso.", [
    "“Este aparelho”: conexão, velocidade, espaço, câmera e avisos. No modo sozinho, também o backup.",
    "“Dados da loja”: estoque negativo, vendas e contas que não batem, cadastros repetidos.",
    "Os pontos para olhar vêm primeiro, com o que fazer escrito embaixo.",
    "“Corrigir” resolve o que é seguro e guarda uma cópia antes."], [
    "Não consegue entrar? Na tela de entrar, toque em “Problemas para entrar?”."]],
  lembretes: ["Lembretes", "O que não pode esquecer hoje.", [
    "Mostra as contas vencidas ou que vencem hoje e os aniversariantes do dia.",
    "Toque em “Abrir contas” para receber ou pagar."]],
  telefones: ["Lista telefônica", "Os telefones de clientes, fornecedores e vendedores.", [
    "Busque pelo nome ou por parte do número.",
    "☎ liga e WA abre o WhatsApp."]],
  cheques: ["Cheques", "Os cheques recebidos.", [
    "Toque no + para guardar um cheque (valor, número, “bom para”).",
    "Toque no cheque para dizer o que aconteceu: depositado, compensado ou devolvido.",
    "O selo verde avisa que a data do cheque já chegou e ele pode ser depositado."],
    ["Compensado baixa a conta do cliente ligada ao cheque."]],
  cartoes: ["Cartões a receber", "O dinheiro das vendas no cartão que a operadora vai depositar.", [
    "Use ‹ e › para trocar de mês.",
    "Cada linha mostra quando o dinheiro cai e quanto, já sem a taxa.",
    "Quando cair na conta, toque em Caiu. Errou? Toque em Desfazer."]],
  usuarios: ["Usuários e horários", "Em que horário cada pessoa pode usar o app.", [
    "Toque no usuário, marque os dias e horários e salve.",
    "Fora do horário, dá para liberar por alguns minutos."]],
  copias: ["Cópias de segurança", "Só no modo “Usar só neste aparelho”: guarda os dados para o caso de um problema.", [
    "O app faz as cópias sozinho enquanto está aberto. Em “Fazer sozinho a cada” você escolhe de quantas em quantas horas.",
    "No computador (Chrome ou Edge), toque em “Escolher a pasta” uma vez: cada cópia vai para lá também.",
    "No celular, toque numa cópia e em “Guardar fora do app” para mandar para o Google Drive, o e-mail ou o WhatsApp.",
    "Para voltar atrás, toque numa cópia e em “Voltar a loja para esta cópia”.",
    "Para apagar tudo deste aparelho, use “Excluir a empresa deste aparelho”, no fim da tela: guarde a cópia, digite EXCLUIR e confirme. Se a loja fica no computador, a exclusão é lá, no programa de Backup."], [
    "Os dados ficam só neste aparelho. Se ele quebrar, sumir ou se você limpar os dados do navegador, só a cópia guardada fora salva a loja.",
    "A cópia abre no OpenSAC do computador: no programa de Backup, em Restaurar. E a de lá abre aqui, em “Trazer dados de um backup”.",
    "“Fazer o backup para o Tecnobyte” cria um arquivo que abre no Tecnobyte e também no OpenSAC do computador. Dá para continuar vendendo enquanto ele é feito."]],
  ramo: ["Ramo da loja", "O OpenSAC com os campos do seu comércio: tamanho e cor na loja de roupa, placa na oficina, mesa no restaurante.", [
    "Toque em “Escolher o ramo”, desmarque o que não usa e confirme. Os campos aparecem no produto, no cliente e na venda.",
    "Faltou algum? “Adicionar um campo”: dê o nome e diga onde ele aparece e o que se escreve nele. Dá para criar grupos e unidades também.",
    "O que não der para adicionar, escreva em “Pedir o que falta” e use “Mandar os pedidos”.",
    "O que for marcado para sair impresso vai no pedido. Em Vendas, a busca acha pela placa, pelo aparelho e pelos outros campos."], [
    "Trocar de ramo não apaga nada: o que já foi preenchido fica guardado e volta se você ligar o campo de novo.",
    "Nos ramos com serviço, marque “É um serviço” no produto: ele vende sem ter estoque. No Tecnobyte ele vai no grupo SERVIÇOS, com 999 de estoque, para não ficar negativo.",
    "Sem ramo escolhido, nada muda nas telas."]],
  aparelhos: ["Outros aparelhos", "Só no modo “Usar só neste aparelho”: vários celulares e computadores na mesma loja.", [
    "Toque em “Deixar outros aparelhos usarem esta loja”. Aparece um QR Code.",
    "No outro aparelho, aponte a câmera para o código e entre com usuário e senha.",
    "Pronto: o que um vende, o outro vê."], [
    "Os dados ficam só no aparelho principal. Ele precisa ficar com o OpenSAC aberto e a tela ligada; os outros param se ele fechar.",
    "Precisa de internet no começo, para um aparelho achar o outro. É melhor os dois no mesmo Wi-Fi.",
    "Quem tem o código ainda precisa de usuário e senha. Se ele caiu na mão errada, toque em “Trocar o código”."]],
  remoto: ["Acesso remoto", "Ver e mexer num computador da loja de longe (OpenSAC Assist).", [
    "Instale o app RustDesk no seu celular (é grátis).",
    "Aqui, toque no computador que precisa de ajuda.",
    "Quando o computador responder, o RustDesk abre sozinho, já com o ID e a senha.",
    "Não abriu? Toque em “Conectar” ou copie o ID e a senha e digite no RustDesk."],
    ["A senha vale 2 horas. Só o administrador vê esta tela."]],
  config: ["Configurações", "Como a loja funciona: empresa, vendas, caixa, crediário, backup.", [
    "Mude o que precisar e toque em Salvar. Vale para todos os computadores e celulares."]],
  aparencia: ["Aparência", "Cores e tamanho do texto do app.", ["Escolha tema claro ou escuro, a cor e o tamanho da letra.",
    "No computador, “Tela do computador” escolhe entre o jeito do programa (menu, tabelas e teclas de atalho) e o do celular."]],
  notificacoes: ["Notificações", "Avisos no celular, mesmo com o app fechado.", [
    "Ligue as notificações e escolha o que quer receber (vendas, caixa, contas, estoque).",
    "Para saber de toda venda, ligue “Venda grande” e coloque 0 no valor. Com o Tecnobyte ao vivo ligado, as vendas feitas no Tecnobyte também avisam.",
    "No iPhone, primeiro ponha o app na tela de início (Compartilhar > Adicionar à Tela de Início)."]],
  mais: ["Mais", "Todas as outras funções do app.", ["Toque numa opção para abrir. Só aparecem as que você tem permissão para usar."]],
};

function ajudaHtml(k) {
  const [titulo, oque, passos, dicas] = AJUDA_APP[k];
  return `<p style="font-size:1.05em;margin-top:0"><b>${esc(oque)}</b></p>
    <ol style="padding-left:1.3em;line-height:1.5">${passos.map((p) => `<li style="margin-bottom:6px">${esc(p)}</li>`).join("")}</ol>
    ${dicas && dicas.length ? `<div class="destaque" style="padding:12px 16px;margin-top:8px"><div class="rotulo">Dica</div>
      ${dicas.map((d) => `<div style="margin-top:4px">${esc(d)}</div>`).join("")}</div>` : ""}`;
}
function abrirAjuda(k) {
  const tela = AJUDA_APP[k] ? k : "mais";
  abrirFolha("Ajuda: " + AJUDA_APP[tela][0], `${ajudaHtml(tela)}
    <button class="botao sec" id="ajTodas" style="margin-top:14px">Ajuda de outras telas</button>
    <button class="botao sec" id="ajManual" style="margin-top:8px">Manual completo do OpenSAC</button>`, (f) => {
    f.querySelector("#ajTodas").onclick = listaAjudas;
    f.querySelector("#ajManual").onclick = () => { fecharFolha(); abrirManual(); };
  });
}
function listaAjudas() {
  const telas = Object.keys(AJUDA_APP).filter((k) => k !== "mais");
  abrirFolha("Ajuda", `<div class="busca">${ICONE_BUSCA}<input id="ajBusca" type="search" placeholder="O que você quer fazer?"></div>
    <div class="lista" id="ajLista" style="margin-top:10px"></div>`, (f) => {
    const desenhar = () => {
      const t = semAcento(f.querySelector("#ajBusca").value.trim());
      const achadas = telas.filter((k) => !t || semAcento(AJUDA_APP[k].flat(2).join(" ")).includes(t));
      f.querySelector("#ajLista").innerHTML = achadas.map((k) => `<button class="item" data-aj="${k}"><div class="meio">
        <div class="titulo">${esc(AJUDA_APP[k][0])}</div><div class="sub">${esc(AJUDA_APP[k][1])}</div></div><span aria-hidden="true">›</span></button>`).join("")
        || '<p class="vazio">Nada encontrado. Tente outra palavra.</p>';
      f.querySelectorAll("[data-aj]").forEach((b) => b.onclick = () => abrirAjuda(b.dataset.aj));
    };
    f.querySelector("#ajBusca").oninput = desenhar;
    desenhar();
  });
}
(() => {  // botão "?" no topo, ao lado do Atualizar
  const atualizar = document.getElementById("btnAtualizar");
  if (!atualizar) return;
  const b = document.createElement("button");
  b.className = "icone-btn"; b.id = "btnAjuda"; b.setAttribute("aria-label", "Ajuda desta tela");
  b.innerHTML = '<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="9"/><path d="M9.5 9.5a2.5 2.5 0 1 1 3.5 2.3c-.6.3-1 .8-1 1.5v.7M12 17h.01"/></svg>';
  b.onclick = () => abrirAjuda(abaAtual);
  atualizar.before(b);
})();
