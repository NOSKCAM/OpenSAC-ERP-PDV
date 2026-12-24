# Componentes de terceiros

Estes componentes não são do OpenSAC. Cada um continua com a licença do seu autor.

## Dentro deste repositório

| Componente | Para que serve | Licença | Onde está |
|---|---|---|---|
| firebirdsql | Ler bancos Firebird | BSD 2-Clause | `opensac_vault/_vendor/firebirdsql` |
| segno | Gerar QR Code | BSD 3-Clause | `opensac_terminal/_vendor/segno` |
| barcode-detector e zxing-wasm | Ler código de barras pela câmera | MIT | `opensac_server/web/leitor` |
| tesseract.js, tesseract.js-core e dados do português | Ler texto de fotos | Apache 2.0 (pacote dos dados: MIT) | `opensac_server/web/ocr` |

O texto de cada licença está na mesma pasta do componente.

## Baixados na hora de montar o programa

Não estão neste repositório: Python, Pyodide (MPL 2.0), PyInstaller, firebird-driver, cryptography e Pillow.

## Programas separados, opcionais no instalador

O OpenSAC só chama estes programas; eles não fazem parte do código dele.

| Programa | Para que serve | Licença | Texto |
|---|---|---|---|
| SumatraPDF | Impressão silenciosa | GPL 3 | `instalador/impressao` |
| RustDesk | Acesso remoto | AGPL 3 | `instalador/acesso_remoto` |

Tecnobyte, SAC e Firebird são nomes dos seus donos. O OpenSAC é um projeto independente, sem ligação com eles.
