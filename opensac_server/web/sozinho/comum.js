/* O que as duas tarefas do modo sozinho usam: motor.js (a loja) e volta.js (o backup para o Tecnobyte). */
import { loadPyodide } from "./pyodide/pyodide.mjs";

// Liga um arquivo do Python ao arquivo do navegador: ler, gravar e "gravar mesmo" (fsync) vão direto para o disco
export function ligarDireto(FS, caminho, alca) {
  FS.writeFile(caminho, new Uint8Array(0));
  const no = FS.lookupPath(caminho).node, nos = no.node_ops, fluxo = no.stream_ops;
  no.node_ops = { ...nos, getattr: (n) => { const a = nos.getattr(n); a.size = alca().getSize(); a.blocks = Math.ceil(a.size / a.blksize); return a; },
    setattr: (n, attr) => { const { size, ...resto } = attr; if (size !== undefined && size !== null) alca().truncate(size); nos.setattr(n, resto); } };
  no.stream_ops = { ...fluxo, read: (_s, b, em, tam, pos) => (tam ? alca().read(b.subarray(em, em + tam), { at: pos }) : 0),
    write: (_s, b, em, tam, pos) => { const n = alca().write(b.subarray(em, em + tam), { at: pos }); if (n !== tam) throw new FS.ErrnoError(51); return n; },  // 51 = sem espaço
    llseek: (s, d, de) => { const p = d + (de === 1 ? s.position : de === 2 ? alca().getSize() : 0); if (p < 0) throw new FS.ErrnoError(28); return p; },
    mmap: () => { throw new FS.ErrnoError(43); }, fsync: () => { alca().flush(); return 0; } };
}
export async function abrirPython() {
  const [py, zip] = await Promise.all([loadPyodide({ indexURL: new URL("./pyodide/", self.location.href).href }),
    fetch("programa.zip").then((r) => { if (!r.ok) throw new Error("Não consegui baixar o programa. Confira a internet."); return r.arrayBuffer(); })]);
  py.FS.mkdirTree("/programa");
  py.unpackArchive(new Uint8Array(zip), "zip", { extractDir: "/programa" });
  py.runPython("import sys; sys.path.insert(0, '/programa')\nfrom opensac_server import sozinho; sozinho.preparar_navegador()");
  return py;
}
