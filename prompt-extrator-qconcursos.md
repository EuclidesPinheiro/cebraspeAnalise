# Prompt — Extrator de questões Qconcursos (PDF → JSONL)

> **Gabaritos:** já resolvidos. As letras C/E do rodapé são paths vetoriais (não texto,
> não imagem raster). O módulo `gabarito.py` que acompanha este prompt extrai e valida
> — testado em 80 questões com 100% de acerto. **Não** reimplemente; use-o.

---

## PROMPT

Você vai construir um extrator em Python que converte PDFs de questões do Qconcursos em um
dataset JSONL. Esta tarefa é **exclusivamente** de engenharia de extração de dados — não analise
conteúdo de questões, não estude os temas, não comente sobre concursos.

### Contexto operacional

- Os PDFs estão em `./2025/` e `./2026/`, nomeados numericamente (`1.pdf`, `2.pdf`, ...).
- Cada PDF contém exatamente **20 questões**.
- Origem: impressão do navegador (Firefox → cairo). Layout de duas colunas lógicas.
- Volume total: ~1.600 questões.

### Restrição de contexto (importante)

Você **NÃO** deve ler os PDFs para dentro do seu contexto além das amostras indicadas abaixo.
Todo o processamento dos ~80 arquivos é feito **pelo script**, não por você. Seu contexto é usado
apenas para: inspecionar amostras, escrever código, e ler relatórios de validação agregados
(números, não texto de questões).

### Amostras a inspecionar

Inspecione apenas estes arquivos, e apenas via dump programático:

- `2025/1.pdf` — caso base
- `2025/4.pdf` — contém questões com imagem e mudança de órgão no meio do arquivo
- um arquivo de `2026/` à sua escolha — validar que o layout não mudou
- um arquivo do fim da numeração de `2025/` — validar consistência

Use `pymupdf` e inspecione a estrutura por blocos com coordenadas:

```python
import pymupdf
doc = pymupdf.open("2025/1.pdf")
for b in doc[0].get_text("blocks"):
    x0, y0, x1, y1, txt, no, typ = b
    print(f"{no} typ={typ} y0={y0:.0f} x0={x0:.0f} | {txt[:100]!r}")
```

**Não use `pdftotext`.** Ele converte as ligaduras quebradas em `\ufffd` e destrói a distinção
entre `fi` e `fl` (ver abaixo).

### Fatos já verificados sobre a estrutura — trate como dados de entrada

1. **Pareamento por coordenada Y.** O texto em ordem de leitura joga todos os blocos de metadata
   para o fim da página. O pareamento correto é geométrico: o bloco de metadata
   (`Q\d{6,8}\n>\n<disciplina>\n<assunto>`) fica a aproximadamente **16pt acima** (`y0` menor)
   do cabeçalho da questão correspondente (`^\d{4}\nCESPE / CEBRASPE\n<órgão>`).
   Pareie por proximidade em Y, com tolerância. **Não pareie pelo i-ésimo elemento de cada lista** —
   funciona por acaso e quebra silenciosamente.

2. **Ligaduras corrompidas** (regra determinística, 100% dos casos na amostra):
   - `\x01` → `fi`
   - `\x02` → `fi`
   - `\x03` → `fl`

   Também normalize `\xa0` (nbsp) → espaço comum.

3. **Blocos de metadata** têm o `>` como linha isolada. Parseie por linha:
   ```
   Q3684225
   >
   Engenharia de Software
   Engenharia de Requisitos
   ```
   O assunto pode conter múltiplos temas separados por vírgula
   (ex.: `Algoritmos , Algoritmos de Ordenação`).

4. **Comando vs. item.** O bloco imediatamente após o cabeçalho é o *comando*, geralmente
   compartilhado entre várias questões consecutivas ("Julgue o item a seguir, no que se refere a
   redes de computadores"). O bloco seguinte é o *item* (a assertiva julgada). Guarde em campos
   separados.

5. **Gabaritos são paths vetoriais no rodapé.** As letras C/E foram convertidas em curvas
   pelo cairo; só os números (`1:`, `2:`) continuam como texto. Use `gabarito.py`
   (fornecido, testado): ele ancora na bbox de cada número, recorta 11pt à direita a 600dpi
   e classifica o glifo isolado com tesseract restrito ao alfabeto `CE`.
   Falhas conhecidas a evitar: OCR da linha inteira emenda `6` + `15` em `615`, e o bloco
   de gabarito **nem sempre está na última página** — localize pela página que concentra
   mais marcadores `N:`.

6. **Pareamento questão ↔ gabarito.** Os números do rodapé são a posição **global** no
   caderno (arquivo 1 → 1-20, arquivo 2 → 21-40, ...). Dentro de um arquivo, a i-ésima
   questão em ordem de leitura corresponde ao i-ésimo número em ordem crescente.
   Invariante obrigatório: `len(questoes) == len(gabaritos)` por arquivo — se não bater,
   **aborte esse arquivo**, não tente adivinhar o alinhamento.

7. **Código-fonte e tabelas são imagens raster**, não texto. Questões de Java, SQL e JavaScript
   dizem "o código a seguir" e o código **não existe na camada de texto**. Extraia essas imagens
   com `page.get_images()` / `pymupdf.Pixmap`, salve em `./assets/<questao_id>_<n>.png`,
   referencie no JSON e marque a questão com `conteudo_incompleto: true`.

8. **Fim de questão** é delimitado pelos blocos `Certo` e `Errado`.

### Arquitetura exigida

Duas camadas separadas, ambas determinísticas — **sem LLM no pipeline de extração**:

- `gabarito.py` — **já pronto e testado, use como está**
- `extrator.py` — parsing por blocos + pareamento geométrico + normalização
- `validar.py` — checagens de integridade sobre o JSONL gerado

O OCR fica confinado a `gabarito.py`, operando sobre um alfabeto de 2 símbolos.
Nenhuma outra parte do pipeline usa OCR ou LLM.

### Schema (JSONL, um objeto por linha)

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

Saída: `dataset/questoes.jsonl` (arquivo único, todos os anos). Assets em `dataset/assets/`.

### Validação — o script deve falhar ruidosamente se qualquer item abaixo quebrar

```
[ ] total de questões == 20 × número de PDFs processados
[ ] nenhum id duplicado
[ ] 100% dos campos obrigatórios preenchidos (id, ano, orgao, disciplina, item, gabarito)
[ ] nenhum caractere \x01, \x02, \x03, \ufffd ou \xa0 remanescente em campos de texto
[ ] len(item) entre 40 e 3000 caracteres  → fora disso, listar para revisão manual
[ ] ids em ordem crescente dentro de cada arquivo (detecta pareamento deslocado)
[ ] distribuição de gabaritos entre 40% e 60% para C  → fora disso, o pareamento
    questão↔gabarito provavelmente está desalinhado; PARE e reporte
[ ] toda questão cujo item mencione "a seguir" seguido de código/tabela tem assets != []
    ou conteudo_incompleto == true
```

O check de distribuição de gabaritos é o mais importante: pareamento deslocado é um erro
silencioso que contamina o dataset inteiro sem gerar exceção.

### Ordem de execução

1. Inspecione as 4 amostras e me mostre o dump de blocos de **uma** página.
2. Apresente sua estratégia de parsing e os pontos onde você acha que ela pode falhar.
   **Aguarde minha confirmação antes de escrever código.**
3. Escreva `extrator.py` e rode **apenas nas 4 amostras**. Mostre o JSONL resultante (80 linhas).
4. Rode `validar.py` nessas 80. Corrija até passar 100%.
5. Só então processe os dois diretórios completos.
6. Entregue o relatório final: total extraído, falhas por arquivo, questões marcadas para
   revisão manual, e a distribuição de questões por disciplina e por assunto.

Não pule a etapa 2. Não processe o corpus completo antes da etapa 4 passar.
