/* Monta os arquivos do modo sozinho em opensac_server/web/sozinho: o Pyodide (Python para navegador, licença MPL-2.0) e o programa já compilado.
   Uso: npm install --no-save pyodide@VERSAO && node instalador/modo_sozinho.mjs [pasta do pyodide]. Roda na publicação do app; nada disso vai para o repositório. */
import { cpSync, existsSync, mkdirSync, readFileSync, readdirSync, statSync, writeFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const raiz = resolve(dirname(fileURLToPath(import.meta.url)), ".."), fonte = resolve(process.argv[2] || join(raiz, "node_modules/pyodide")), saida = join(raiz, "opensac_server/web/sozinho");
const PACOTES = ["opensac_core", "opensac_server", "opensac_vault"], FORA = /(^|\/)(__pycache__|web|_vendor)(\/|$)/;
mkdirSync(join(saida, "pyodide"), { recursive: true });
for (const a of ["pyodide.mjs", "pyodide.asm.mjs", "pyodide.asm.wasm", "python_stdlib.zip", "pyodide-lock.json"]) cpSync(join(fonte, a), join(saida, "pyodide", a));

const { loadPyodide } = await import(pathToFileURL(join(fonte, "pyodide.mjs")).href);
const py = await loadPyodide();
const levar = (rel, tudo) => { for (const n of readdirSync(join(raiz, rel))) { const r = `${rel}/${n}`; if (!tudo && FORA.test(r)) continue;
  if (statSync(join(raiz, r)).isDirectory()) { if (n !== "__pycache__") levar(r, tudo); } else if (n.endsWith(".py")) { py.FS.mkdirTree("/f/" + rel); py.FS.writeFile("/f/" + r, readFileSync(join(raiz, r))); } } };
PACOTES.forEach(levar);
// só o que o servidor usa do programa do computador: o manual e o QR Code do Pix
for (const r of ["__init__.py", "ajuda.py", "manual.py"].map((n) => "opensac_terminal/" + n)) if (existsSync(join(raiz, r))) { py.FS.mkdirTree("/f/opensac_terminal"); py.FS.writeFile("/f/" + r, readFileSync(join(raiz, r))); }
levar("opensac_terminal/_vendor/segno", true);
// compilado pelo mesmo Python que vai abrir: carrega mais rápido e não leva o código escrito
py.runPython(`
import os, py_compile, zipfile
with zipfile.ZipFile("/programa.zip", "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
    for pasta, _, nomes in sorted(os.walk("/f")):
        for n in sorted(nomes):
            c = os.path.join(pasta, n)
            py_compile.compile(c, c + "c", dfile=c[3:], doraise=True, invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH)
            z.write(c + "c", c[3:] + "c")
`);
writeFileSync(join(saida, "programa.zip"), py.FS.readFile("/programa.zip"));
console.log("modo sozinho pronto:", readdirSync(saida, { recursive: true }).filter((n) => statSync(join(saida, n)).isFile()).map((n) => `${n} ${(statSync(join(saida, n)).size / 1e6).toFixed(1)} MB`).join(", "));
