/* Gera o backup que abre no Tecnobyte e no OpenSAC do computador. Trabalha numa cópia de segurança, em arquivos à parte e fora do motor:
   demora alguns minutos numa loja grande, e enquanto isso a loja continua vendendo. */
import { abrirPython, ligarDireto } from "./comum.js";

const PASTA = "/volta", TRABALHO = ["loja.db", "modelo.db", "base.db", "saida.bkp"], MODELO = "modelo_tecnobyte.bkp";
onmessage = async ({ data: { copia, modelo } }) => {
  const alcas = {};
  let certo = false, dir;
  try {
    const pasta = await (await navigator.storage.getDirectory()).getDirectoryHandle("opensac", { create: true });
    const guardado = modelo || await pasta.getFileHandle(MODELO).then((h) => h.getFile()).catch(() => null);
    if (!guardado) { postMessage({ falta: true }); return; }
    const zip = await (await (await pasta.getDirectoryHandle("copias")).getFileHandle(copia)).getFile();
    dir = await pasta.getDirectoryHandle("volta", { create: true });
    for (const n of TRABALHO) { alcas[n] = await (await dir.getFileHandle(n, { create: true })).createSyncAccessHandle(); alcas[n].truncate(0); }
    postMessage({ etapa: "Carregando o programa…" });
    const py = await abrirPython(), FS = py.FS;
    for (const [onde, f] of [["/copia", new File([zip], "copia.zip")], ["/modelo", new File([guardado], "modelo.bkp")]]) { FS.mkdirTree(onde); FS.mount(FS.filesystems.WORKERFS, { files: [f] }, onde); }
    FS.mkdirTree(PASTA);
    for (const n of TRABALHO) ligarDireto(FS, `${PASTA}/${n}`, () => alcas[n]);
    const r = JSON.parse(py.pyimport("opensac_server.sozinho").voltar("/copia/copia.zip", "/modelo/modelo.bkp", PASTA, (t) => postMessage({ etapa: t })));
    alcas["saida.bkp"].flush();
    if (modelo) {  // deu certo com o arquivo que a pessoa escolheu: da próxima vez não pergunta
      const h = await (await pasta.getFileHandle(MODELO, { create: true })).createSyncAccessHandle();
      try { h.truncate(0); for (let p = 0; p < modelo.size; p += 1 << 22) h.write(new Uint8Array(await modelo.slice(p, p + (1 << 22)).arrayBuffer()), { at: p }); h.flush(); } finally { h.close(); }
    }
    certo = true;
    for (const n of TRABALHO) alcas[n].close();
    postMessage({ r: { ...r, arquivo: await (await dir.getFileHandle("saida.bkp")).getFile() } });
  } catch (e) {
    console.error(e);
    postMessage({ erro: e.name === "QuotaExceededError" ? "Sem espaço neste aparelho para fazer o backup." : e.name === "NoModificationAllowedError" ? "Já estou fazendo este backup em outra janela." : String(e.message || e).trim().split("\n").pop().replace(/^[\w.]*(ErroNegocio|ErroFirebird|Error): /, "") });
  } finally {
    if (!certo) for (const n in alcas) alcas[n].close();
    if (dir) for (const n of TRABALHO) if (!certo || n !== "saida.bkp") await dir.removeEntry(n).catch(() => {});
  }
};
