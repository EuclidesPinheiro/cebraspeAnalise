# CLAUDE.md

Dataset e análise de questões CESPE/CEBRASPE de TI. O objetivo do usuário é o concurso do
**Banco Central, previsto para 2027**; o edital de referência é o de 2023/24 (`topicos/`).

O `README.md` documenta o projeto para humanos. Este arquivo é o que **você** precisa saber
para não repetir erros já cometidos aqui.

## Regras que economizam horas

**Para extrair questões novas do Qconcursos, use a skill `qconcursos-extracao`.**
Não reimplemente. Não use a rota PDF.

**A rota PDF (`extrator.py`, `ligaduras.py`, `gabarito.py`) é legado.** Ela existe porque os
PDFs originais vinham de impressão Firefox/cairo — ordem de leitura embaralhada, gabarito
vetorizado, ligaduras quebradas. A rota HTML (`&print=true`) não tem nenhum desses
problemas. Mantenha o código, mas só rode se precisar reprocessar os PDFs de `2025/` e
`2026/`.

**`validar.py` passar NÃO significa que a conversão está certa.** Ele checa schema, não
conteúdo. Uma conversão já passou com 0 falhas tendo 40% dos registros corrompidos. Depois
de qualquer lote novo, compare contra a baseline conhecida:

```
sem comando ≈ 6–8%     (48% = comando e item fundidos)
distribuição de C ≈ 50% (fora de 40–60% = pareamento deslocado)
```

**Nunca mescle direto no `dataset/questoes.jsonl`.** Use `mesclar.py`, que faz backup
carimbado e aborta em id duplicado. Escreva lotes novos em arquivo próprio primeiro.

**Registros sem gabarito ou sem órgão vão para arquivo de quarentena**, não para o dataset
canônico — senão o arquivo inteiro reprova na validação. Ver
`questoes-2024-sem-metadados.jsonl`.

## Análises: convenções obrigatórias

**Split temporal, nunca aleatório.** Treina em 2024-25, testa em 2026. Split aleatório
infla o resultado porque questões recicladas caem dos dois lados — e o uso real é prever
um ano futuro.

**Corrija para comparações múltiplas.** Bonferroni sobre o nº de hipóteses testadas. Uma
alegação já morreu assim: "sempre/nunca = errado" parecia forte (z=+3,68) e não sobreviveu
(+2,1 p.p., p=0,37) quando testada direito.

**Ambiente: numpy e pandas sim; sklearn e scipy NÃO.** Não tente instalar. Regressão
logística, AUC, TF-IDF e similaridade de cosseno estão implementados à mão nos scripts —
reuse de lá.

## O que já foi respondido (não refaça)

| pergunta | resposta |
|---|---|
| Gabarito é previsível pelo texto? | **Na média não** (AUC 0,578), **na cauda sim** — ver hedge/causal abaixo |
| Marcadores absolutos (sempre/nunca)? | **Não funciona.** Folclore |
| Marcadores restritivos (apenas/somente/vedado…)? | Só `exclusivamente` presta (81%). `somente` e `não pode` são nulos |
| Filtrar itens curtos (≤18 palavras) ajuda? | **Não.** Comprimento é ruído; corta 75% dos casos sem ganho |
| Combinar sinal linguístico + bloco? | **Piorou** (−1,8 p.p.) — mas isso foi com o sinal fraco antigo. Refazer com hedge/causal |
| A banca falsifica trocando palavras? | **Não.** Zero pares quase idênticos com diff pequeno |
| Pontuação, siglas, números? | Nulo, todos testados |
| Negação, condicional (se/caso), "deve"? | Nulo em 2026, apesar de significativos no treino |
| Dificuldade da questão? | Impossível — não há taxa de acerto no dataset |

**Achado 1 — balanceamento por bloco.** O CESPE equilibra C e E dentro de cada bloco de
comando. Em 175 blocos de 4 itens, nenhum teve os quatro ERRADO (esperado 10). Sabendo n−1
do bloco, acerta-se o último em 72,7%.

**Achado 2 — hedge e justificativa causal** (`analise_mineracao.py`). Dois marcadores
estruturais, ambos passando Bonferroni **no held-out de 2026**, não só no treino:

| marcador | treino 2024-25 | 2026 (cego) |
|---|---|---|
| *pode, podem, geralmente, normalmente, tipicamente* | 68,0% CERTO (n=431) | 73,3% CERTO (n=75) |
| *pois, porque, já que, uma vez que, visto que, dado que* | 70,6% ERRADO (n=153) | 80,0% ERRADO (n=55) |
| os dois no mesmo item | 53,7% | 37,5% (anula) |
| nenhum dos dois | 50,1% | 50,6% (moeda) |

Regra combinada em 2026: **76,2% de acerto (99/130), cobrindo 19,2% da prova**, IC95
[68,1%; 82,7%]. Descartei comprimento (vale em toda faixa, e mais forte nas longas),
disciplina (vale nas 8 maiores) e prova única (vale nos 9 órgãos de 2026 isoladamente).
Estável no tempo: 68,0% → 69,4% → 76,2%.

Mecanismo, que é por que isso é mais crível que o `exclusivamente`: item com hedge é quase
infalsificável; item com justificativa causal entrega duas proposições e basta uma ser
falsa.

**Ressalvas do Achado 2.** (a) As 7 hipóteses estruturais foram escolhidas *depois* de ver
"pode" no topo da mineração de n-gramas — a evidência limpa são os números de 2026, não os
do treino. (b) Não contradiz o AUC 0,578: 79% dos itens não têm nenhum dos dois marcadores
e ali o modelo é moeda; o AUC integra sobre tudo e dilui a cauda confiante.

**Próximos passos naturais:** trigramas e padrões posicionais (a mineração parou em
bigramas); refazer a interação com bloco; e testar o hedge nas 50 questões fora de TI — se
é tell de redação da banca e não de conteúdo, deve valer em Português e Economia também.

**Limitação conhecida desse achado:** os blocos vêm **fragmentados** da exportação do
Qconcursos — um "bloco de 2" costuma ser pedaço de um de 4. Mais dados não consertam isso;
só provas originais consertariam.

## Duas fontes, não uma

`dataset/questoes.jsonl` é o que a banca **perguntou**. `topicos/editais_passados_cebraspe.txt`
é o que ela **anunciou** — compilado de editais de TI recentes da CEBRASPE (2026: VALEC,
TCE-RN, FUNPRESP-JUD, Telebras, TCU e outros), mantido e alimentado pelo usuário ao longo
do tempo.

Cruzar as duas é o que transforma "ponto cego" de palpite em medida: **tópico que aparece
em vários editais e tem zero questão no dataset é candidato forte a cair.** O arquivo cresce
— releia antes de usar, não confie na lista de órgãos acima.

## Ponto cego atual

O dataset cobre **70 das 120 questões** da prova. Os `discipline_ids` da URL filtram só TI.
Ficaram de fora: Língua Portuguesa (25 questões — mais que qualquer bloco de TI), Macro e
Microeconomia (10), Lógica e Estatística (10), Direito Administrativo (5).

Se o usuário pedir para aumentar o dataset, essa é a busca de maior retorno — não anos
anteriores de TI.

## Comandos

```bash
python converter_html.py <bruto.json>          # rota HTML -> schema
python converter_bacen.py                      # prova do BACEN (OCR) -> schema
python mesclar.py --add <lote.jsonl> [...]     # mescla com backup
python validar.py dataset/questoes.jsonl
python relatorio.py dataset/questoes.jsonl
python analise.py                              # cobertura, reciclagem, deriva
python analise_gabarito.py                     # marcadores + modelo
python analise_sequencia.py                    # balanceamento por bloco
python analise_estrutural.py                   # comprimento e pontuação
python analise_pares.py                        # pares C/E
python analise_restritivos.py                  # marcadores restritivos x comprimento
python analise_mineracao.py                    # mineração de n-gramas + hedge/causal
python extrair_tema.py --listar                # temas de estudo catalogados
python extrair_tema.py deep-learning           # recorta um tema + perfil da banca
```

**Para instruir o usuário num tema de estudo, use a skill `instrutor-estudos`.** O
`extrair_tema.py` é a etapa 1 dela. Ao fechar um tema novo, **acrescente-o ao dict `TEMAS`**
do script — ele acumula.

`analise_restritivos.py` deduplica por texto do item (48 grupos duplicados no dataset) e
exporta `carregar()`, `z_duas_proporcoes()` e `ic95()` — reuse daí em vez de reimplementar.

## Estado do repositório

Remoto: `https://github.com/EuclidesPinheiro/cebraspeAnalise.git` — sincronizado.

O git deste ambiente carrega contornos da antiga VPN corporativa que **não são mais
necessários**: `http.sslverify=false` (risco de segurança, o push funciona com verificação
ligada), `http.version=HTTP/1.1` e um `postbuffer` de 500 MB. O usuário foi avisado; não
mexa sem pedir.

Os PDFs de origem (120 do Qconcursos + a prova da Cebraspe) estão versionados. Se o
repositório for público isso redistribui conteúdo de terceiros — já sinalizado ao usuário,
decisão dele.
