# Extrator de questões CESPE/CEBRASPE (Qconcursos → JSONL)

Pipeline determinístico que converte PDFs de questões do Qconcursos em um dataset JSONL.
**2.383 questões** extraídas de **120 PDFs** (84 de 2025, 36 de 2026), sem nenhum arquivo com falha.

## Resultado

| | |
|---|---|
| Questões | 2.383 (1.678 de 2025, 705 de 2026) |
| Ids duplicados | 0 |
| Gabaritos | 1.197 C / 1.186 E → 50,2 % C |
| Assets (imagens) | 98, em 79 questões |
| Órgãos / disciplinas / assuntos | 31 / 10 / 281 |

## Módulos

| arquivo | papel |
|---|---|
| `extrator.py` | parsing por blocos, pareamento geométrico, montagem do JSONL |
| `ligaduras.py` | identificação das ligaduras corrompidas pelo contorno do glifo |
| `gabarito.py` | extração dos gabaritos (único ponto de OCR do projeto) |
| `validar.py` | checagens de integridade sobre o JSONL |
| `relatorio.py` | agregados por ano, órgão, disciplina e assunto |

Nenhum LLM participa da extração. O OCR fica confinado a `gabarito.py`, sobre um alfabeto de
dois símbolos (`C`/`E`).

## Uso

```bash
pip install pymupdf pytesseract pillow      # + binário do Tesseract
python extrator.py --todos                  # gera dataset/questoes.jsonl
python validar.py dataset/questoes.jsonl
python relatorio.py dataset/questoes.jsonl
```

O OCR dos gabaritos é cacheado em `dataset/gabaritos.json`; com o cache o reprocessamento
completo leva ~2 min, contra ~35 min do run frio (`--sem-cache`).

## Schema

```json
{
  "id": "Q3684225",
  "ano": 2025,
  "banca": "CESPE / CEBRASPE",
  "orgao": "TCE-RS",
  "prova": "CESPE / CEBRASPE - 2025 - TCE-RS - Auditor de Controle Externo (ACE) - Especialidade: Tecnologia da Informação",
  "cargo": "Auditor de Controle Externo (ACE)",
  "especialidade": "Tecnologia da Informação",
  "disciplina": "Engenharia de Software",
  "assuntos": ["Engenharia de Requisitos"],
  "comando": "Em relação a BPMN 2.0, engenharia de requisitos e engenharia de usabilidade, julgue o próximo item.",
  "item": "Em sistemas complexos, a especificação de requisitos demanda documentos formais...",
  "tipo": "CE",
  "gabarito": "C",
  "assets": [],
  "conteudo_incompleto": false,
  "origem": {"arquivo": "2025/1.pdf", "pagina": 1, "indice_no_arquivo": 1}
}
```

## Como o PDF foi lido

Os PDFs vêm de impressão via Firefox/cairo, o que cria quatro problemas não óbvios.

**1. Ordem de leitura embaralhada.** O texto sai com todos os blocos de metadata jogados
para o fim da página. O pareamento é geométrico: a linha 1 do nome da prova tem exatamente
o mesmo `y0` do cabeçalho da questão correspondente. Os dois fluxos são separados pela
primeira queda de `y0` na sequência de blocos, com checagem de conteúdo para abortar o
arquivo caso o corte saia errado.

**2. Ligaduras sem ToUnicode.** As ligaduras `fi`/`fl`/`ff`/`ffi` chegam como códigos de
controle `0x01`–`0x04`. O mapa **não** é global nem por documento: o cairo emite vários
subsets da mesma fonte no mesmo PDF (`f-0-0`, `f-1-0`, `f-2-1`, …), cada um com ordenação
de glifos própria — no mesmo arquivo, `0x01` pode ser `fi` num subset e `fl` noutro.

A identidade correta do glifo é o **hash SHA-1 do seu contorno** na tabela `glyf` do subset
embutido: o mesmo contorno tem o mesmo hash em qualquer subset e em qualquer arquivo, então
basta ancorar cada hash uma vez, globalmente. As fontes são renomeadas em memória para
`F<xref>` para que os spans identifiquem o subset exato. No corpus, os **24 glifos** de
ligadura foram 100 % resolvidos por votação sobre um léxico, sem nenhum conflito
(10 `fi`, 8 `fl`, 3 `ff`, 3 `ffi`) — ver `dataset/ligaduras.json`. Um voto conflitante
aborta o arquivo em vez de adivinhar.

**3. Gabaritos vetorizados.** As letras `C`/`E` do rodapé viraram curvas; só os números
(`1:`, `2:`) continuam como texto. `gabarito.py` ancora na bbox de cada número, recorta
11 pt à direita a 600 dpi e classifica o glifo isolado com Tesseract restrito ao alfabeto
`CE`. Seis dos 120 arquivos escapam do caso feliz (bloco de gabarito partido em duas
páginas, poucos marcadores, glifo não classificado); `extrator.py` cobre esses casos
reaproveitando as primitivas do próprio módulo, sem escrever OCR novo.

**4. Código e tabelas como imagem raster.** Questões de Java, SQL e JavaScript dizem "o
código a seguir" e o código não existe na camada de texto. Essas imagens são extraídas para
`dataset/assets/` e a questão é marcada com `conteudo_incompleto: true`.

## Validação

`validar.py` falha ruidosamente em: total, ids duplicados, campos obrigatórios, resíduos de
codificação (`\x01`–`\x04`, `�`, `\xa0`) e distribuição de gabaritos fora de 40–60 % C.
Esse último é o check mais importante: pareamento deslocado é um erro silencioso que
contaminaria o dataset inteiro sem gerar exceção.

Três checagens são apenas informativas e foram inspecionadas:

- **1 item fora da faixa de tamanho** — `Q3257318`, item legítimo de 37 caracteres.
- **10 arquivos com ids não crescentes** — todos mudam de órgão no meio do arquivo; dentro
  de cada bloco de órgão os ids seguem crescentes em 100 % dos casos.
- **19 remissões a "código a seguir" sem asset** — o código está na própria camada de texto.
