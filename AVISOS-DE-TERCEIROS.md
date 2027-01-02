# Componentes de terceiros

Estes componentes não são do OpenSAC. Cada um continua com a licença do seu autor.

O texto das licenças está em [LICENCAS-DE-TERCEIROS.txt](LICENCAS-DE-TERCEIROS.txt).

## Dentro do programa

| Componente | Para que serve | Licença |
|---|---|---|
| firebirdsql | Ler bancos Firebird | BSD 2-Clause |
| segno | Gerar QR Code | BSD 3-Clause |
| barcode-detector e zxing-wasm | Ler código de barras pela câmera | MIT |
| tesseract.js, tesseract.js-core e dados do português | Ler texto de fotos | Apache 2.0 (pacote dos dados: MIT) |

O programa usa também Python, Pyodide (MPL 2.0), PyInstaller, firebird-driver, cryptography e Pillow.

## Programas separados, opcionais no instalador

O OpenSAC só chama estes programas; eles não fazem parte do código dele.

| Programa | Para que serve | Licença |
|---|---|---|
| Open Print, feito com o [SumatraPDF 3.6.1](https://github.com/sumatrapdfreader/sumatrapdf/tree/3.6.1rel) | Impressão silenciosa | GPL 3 |
| Open Remote, feito com o [RustDesk 1.5.5](https://github.com/rustdesk/rustdesk/tree/1.5.5) | Acesso remoto | AGPL 3 |
| Open Link VPN, feito com o [NetBird 0.86.0](https://github.com/netbirdio/netbird/tree/v0.86.0) | Ligar aparelhos fora da loja | BSD 3-Clause |

São versões modificadas em 27 e 28/12/2026: mudam o nome, o ícone, o visual e a identificação no Windows. As mudanças do Open Print e do Open Remote,
com a receita de montagem, estão em [instalador/marcas](https://github.com/NOSKCAM/OpenSAC-ERP-PDV/tree/main/instalador/marcas). Aplicadas sobre o código original dos links acima, dão os programas publicados.
Os dois, com essas mudanças, seguem a GPL 3 e a AGPL 3 dos originais: a licença do OpenSAC não limita o uso deles. O Open Link VPN segue a BSD do NetBird, que
pede só o crédito.
Não são dos autores do SumatraPDF, do RustDesk nem do NetBird, e não têm o apoio deles. A `wintun.dll` é da WireGuard LLC, sem alteração.

Tecnobyte, SAC e Firebird são nomes dos seus donos. O OpenSAC é um projeto independente, sem ligação com eles.
