# Dataset e análise de questões CESPE/CEBRASPE de TI

Pipeline determinístico que converte questões de concurso em um dataset JSONL, mais as
análises estatísticas feitas sobre ele.

**4.545 questões** de TI aplicadas pelo CESPE/CEBRASPE entre 2024 e 2026, de 54 órgãos,
com gabarito. Validação sem falhas.

| | |
|---|---|
| Questões | 4.545 (2024: 2.162 · 2025: 1.678 · 2026: 705) |
| Ids duplicados | 0 |
| Gabaritos | 2.309 C / 2.236 E → 50,8 % C |
| Órgãos / disciplinas / assuntos | 54 / 10 / 317 |

## Três caminhos de ingestão

O dataset foi montado por três rotas, porque a fonte mudou ao longo do projeto.

**1. PDF do Qconcursos** (`extrator.py`) — 2.383 questões de 2025-26. A rota difícil: os
PDFs vêm de impressão via Firefox/cairo, que embaralha a ordem de leitura, vetoriza os
glifos do gabarito e quebra as ligaduras. Exige `ligaduras.py` (identidade de glifo por
hash do contorno) e `gabarito.py` (OCR sobre alfabeto de dois símbolos).

**2. HTML do Qconcursos** (`converter_html.py`) — 2.097 questões de 2024. A rota fácil,
descoberta depois: o botão "Imprimir" aponta para a mesma URL com `&print=true`, que
devolve HTML comum com os dados já estruturados e o gabarito no rodapé. **Nenhum dos
problemas acima existe nessa rota.** Ver a skill `qconcursos-extracao`.

**3. OCR de prova original** (`converter_bacen.py`) — 65 questões do BACEN 2024. A prova
saiu do ar no Qconcursos; o PDF da Cebraspe tem camada de texto inútil (fontes
Type0/Identity-H sem ToUnicode, glifos anônimos na Área de Uso Privado). Transcrito por
OCR e revisado, com os 5 itens anulados removidos.

## Módulos

| arquivo | papel |
|---|---|
| `extrator.py` | rota PDF: parsing por blocos, pareamento geométrico |
| `ligaduras.py` | resolve ligaduras corrompidas pelo hash do contorno do glifo |
| `gabarito.py` | OCR dos gabaritos vetorizados (único OCR da rota PDF) |
| `converter_html.py` | rota HTML → schema |
| `converter_bacen.py` | prova do BACEN (OCR) → schema, com remoção de anuladas |
| `mesclar.py` | mescla lotes no dataset canônico, com backup e checagem de id |
| `validar.py` | checagens de integridade |
| `relatorio.py` | agregados por ano, órgão, disciplina e assunto |

## Análises

| arquivo | pergunta que responde |
|---|---|
| `analise.py` | cobertura do edital, questões recicladas, deriva temporal |
| `analise_gabarito.py` | o gabarito é previsível pelo texto? |
| `analise_sequencia.py` | há estrutura escondida na sequência de gabaritos? |
| `analise_combinada.py` | os sinais somam? |
| `analise_estrutural.py` | comprimento e pontuação influenciam? |
| `analise_pares.py` | pares C/E quase idênticos — o que a banca troca? |

Todas usam **split temporal** (treina em 2024-25, testa em 2026), não aleatório: questões
recicladas cairiam dos dois lados de um split aleatório e inflariam o resultado.

### Principais achados

**O CESPE equilibra C e E dentro de cada bloco de comando.** Em 175 blocos de 4 itens,
nenhum teve os quatro ERRADO (o acaso previa 10) e 61 % saíram exatamente 2-2 (esperado
37 %). Sabendo n−1 itens de um bloco, o último se acerta em 72,7 %. É o sinal mais forte
do projeto — e independe de entender a questão.

**Marcadores linguísticos existem, mas são fracos.** `não pode / impossível` → 79 % ERRADO;
`apenas / somente` → 65 % ERRADO; `pode / geralmente` → 66 % CERTO. Já
`sempre / nunca / todo` **não sobrevive** ao teste (+2,1 p.p., p = 0,37) — é folclore.
Modelo só com texto: 53,8 % fora da amostra, fraco demais isolado.

**Item curto é suspeito.** Até ~18 palavras, 60 % ERRADO. Dentro do mesmo bloco — mesmo
assunto, mesma prova — o item mais longo é o CERTO em 56 % das vezes.

**A banca não falsifica trocando uma palavra.** Zero pares quase idênticos com gabarito
oposto e diff pequeno. Quando produz variantes, **recombina taxonomias**: troca um membro
da lista ou muda a extensão dela.

## Uso

```bash
pip install pymupdf pytesseract pillow numpy      # + binário do Tesseract
python extrator.py --todos                        # rota PDF
python converter_html.py bruto.json               # rota HTML
python converter_bacen.py                         # prova do BACEN
python mesclar.py --add dataset/questoes-2024.jsonl dataset/questoes-bacen-2024.jsonl
python validar.py dataset/questoes.jsonl
python analise.py
```

## Schema

```json
{
  "id": "Q3684225", "ano": 2025, "banca": "CESPE / CEBRASPE", "orgao": "TCE-RS",
  "prova": "CESPE / CEBRASPE - 2025 - TCE-RS - ... - Especialidade: Tecnologia da Informação",
  "cargo": "Auditor de Controle Externo (ACE)", "especialidade": "Tecnologia da Informação",
  "disciplina": "Engenharia de Software", "assuntos": ["Engenharia de Requisitos"],
  "comando": "Em relação a BPMN 2.0 ... julgue o próximo item.",
  "item": "Em sistemas complexos, a especificação de requisitos demanda ...",
  "tipo": "CE", "gabarito": "C", "assets": [], "conteudo_incompleto": false,
  "origem": {"arquivo": "2025/1.pdf", "pagina": 1, "indice_no_arquivo": 1}
}
```

## Validação

`validar.py` **falha** em: ids duplicados, campos obrigatórios vazios, resíduo de
codificação (`\x01`–`\x04`, `�`, `\xa0`) e distribuição de C fora de 40–60 %.

Esse último é o que importa: pareamento deslocado é o único erro que corromperia tudo em
silêncio, sem gerar exceção.

Uma lição do projeto: **a validação de schema não pega erro de conteúdo.** Uma conversão
passou com 0 falhas tendo 40 % dos registros corrompidos — comando e item fundidos por um
`<br>` não convertido. O que denunciou foi comparar a taxa de "sem comando" com um lote
já conhecido (48 % contra 7 %). Compare sempre lotes novos contra a baseline.
