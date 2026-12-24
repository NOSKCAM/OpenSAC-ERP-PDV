/* Primeiros passos: as perguntas de uma vez só da loja nova. As perguntas e as regras vêm do servidor (opensac_core/primeiros_passos.py), as mesmas do PC.
   Fechar no ✕ não perde nada: na próxima entrada volta com o que já foi respondido. */
"use strict";
async function primeirosPassos() {
  const d = await api("/api/primeiros-passos"), etapas = [passoEmpresa, passoRamo, passoUso, ...(d.senha_de_fabrica ? [passoSenha] : []), passoFim];
  const TECLADO = { empresa_documento: 'inputmode="numeric"', empresa_telefone: 'type="tel"', empresa_email: 'type="email" autocapitalize="none"' };
  const abrir = (n) => etapas[n](n);
  const conta = (n) => `<p class="sub">Passo ${n + 1} de ${etapas.length - 1}</p>`;
  const gravar = (dados, fim) => post("/api/primeiros-passos", { dados, fim: !!fim });
  const etapa = (n, titulo, html, pular, salvar) => abrirFolha(titulo, `${conta(n)}${html}<div class="erro" id="ppErro" role="alert"></div>
    <button class="botao" id="ppSalvar">Continuar</button><button class="botao sec" id="ppPular" style="margin-top:8px">${pular}</button>`, (f) => {
    const erro = f.querySelector("#ppErro");
    f.querySelector("#ppSalvar").onclick = tentar(erro, async () => { await salvar(f); abrir(n + 1); });
    f.querySelector("#ppPular").onclick = () => abrir(n + 1);
    f.onkeydown = (e) => { if (e.key === "Enter" && e.target.matches("input:not([type=checkbox])")) { e.preventDefault(); f.querySelector("#ppSalvar").click(); } };
  });

  function passoEmpresa(n) {
    etapa(n, "Vamos arrumar a sua loja", `<p class="sub">Estes dados saem no pedido e no cupom. Preencha o que quiser: nada é obrigatório e dá para mudar depois em Configurações.</p>
      ${d.empresa.map(([k, r, t]) => `<label class="campo" for="pp_${k}">${esc(r)}</label><input class="campo-ent" id="pp_${k}" data-pp="${k}" maxlength="${t}" autocomplete="off" ${TECLADO[k] || ""} value="${esc(d.valores[k] || "")}">`).join("")}`,
    "Pular esta parte", async (f) => {
      const dados = Object.fromEntries([...f.querySelectorAll("[data-pp]")].map((c) => [c.dataset.pp, c.value.trim()]));
      d.valores = (await gravar(dados)).valores;
    });
  }
  async function passoRamo(n) {
    if (RAMO.ramo) return abrir(n + 1);
    try { await escolherRamo(null, () => abrir(n + 1), () => abrir(n + 1)); } catch (e) { return abrir(n + 1); }
    const aviso = document.querySelector("#camadaFolha .corpo"); if (aviso) aviso.insertAdjacentHTML("afterbegin", conta(n));
  }
  function passoUso(n) {
    const uso = d.uso.filter(([k]) => !(semServidor() && k === "backup_automatico"));  // sem servidor, as cópias automáticas são outras e já vêm ligadas
    etapa(n, "Como você quer trabalhar?", `<p class="sub">Já vem marcado do jeito mais usado. Na dúvida, deixe como está.</p>${uso.map(([k, r, op]) => (op
      ? `<label class="campo" for="pp_${k}">${esc(r)}</label><select class="campo-ent" id="pp_${k}" data-pp="${k}">${op.map(([v, t]) => `<option value="${v}" ${v === d.valores[k] ? "selected" : ""}>${esc(t)}</option>`).join("")}</select>`
      : `<label class="marca-check" style="justify-content:space-between;color:var(--tinta);margin:12px 0"><span>${esc(r)}</span><input type="checkbox" data-pp="${k}" ${d.valores[k] === "1" ? "checked" : ""}></label>`)).join("")}`,
    "Deixar como está", async (f) => {
      d.valores = (await gravar(Object.fromEntries([...f.querySelectorAll("[data-pp]")].map((c) => [c.dataset.pp, c.type === "checkbox" ? (c.checked ? "1" : "0") : c.value])))).valores;
    });
  }
  function passoSenha(n) {
    etapa(n, "Crie a sua senha", `<p class="sub">Hoje a senha é a de fábrica (12345), que todo mundo conhece. Anote a nova: o usuário continua sendo ${esc(eu.login)}.</p>
      <label class="campo" for="ppNova">Senha nova (10 letras ou mais)</label><input class="campo-ent" id="ppNova" type="password" autocomplete="new-password">
      <label class="campo" for="ppRepete">Repita a senha</label><input class="campo-ent" id="ppRepete" type="password" autocomplete="new-password">`,
    "Deixar para depois", async (f) => {
      const nova = f.querySelector("#ppNova").value;
      if (nova !== f.querySelector("#ppRepete").value) throw new Error("As duas senhas estão diferentes.");
      await post("/api/trocar-senha", { atual: "12345", nova });
      token = null;  // trocar a senha encerra as entradas abertas: entra de novo sozinho
      const r = await post("/api/login", { login: eu.login, senha: nova });
      token = r.token; guarda().setItem("token", token);
    });
  }
  async function passoFim() {
    try { await gravar({}, true); } catch (e) { avisar(e.message); }
    delete cache.preferencias; await carregarEu();
    if (d.valores.empresa_nome) $("nomeLoja").textContent = d.valores.empresa_nome;
    irPara("inicio");
    abrirFolha("Tudo pronto", `<p class="sub">A loja está configurada. Para mudar qualquer resposta: Configurações e Ramo da loja.</p>
      <button class="botao" id="ppUsar">Começar a usar</button>${pode("produtos:editar") ? '<button class="botao sec" id="ppProduto" style="margin-top:8px">Cadastrar o primeiro produto</button>' : ""}`, (f) => {
      f.querySelector("#ppUsar").onclick = fecharFolha;
      if (f.querySelector("#ppProduto")) f.querySelector("#ppProduto").onclick = () => { fecharFolha(); irPara("produtos"); };
    });
  }
  abrir(0);
}
