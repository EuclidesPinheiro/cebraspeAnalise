"""Extrai e perfila as questões de um tema de estudo.

Etapa 1 e 2 do protocolo de instrutor de estudos: recorta o tema no acervo,
mede o estilo da banca e despeja o texto integral agrupado por subtema para
leitura.

    python extrair_tema.py --listar
    python extrair_tema.py deep-learning
    python extrair_tema.py deep-learning --saida /tmp/dl.md

Para um tema ainda não catalogado, use --regex (e depois adicione ao TEMAS):

    python extrair_tema.py adhoc --regex "kubernetes|container|docker"

ARMADILHA JÁ PAGA: sem \\b, `bert` casa com "co(bert)ura", "a(bert)a" e
"desco(bert)a" — isso inflou uma extração de 94 para 128 questões. Toda sigla
curta PRECISA de fronteira de palavra. O script avisa se você esquecer.
"""

import argparse
import json
import re
import sys
import unicodedata
from collections import Counter, defaultdict

ARQ = "dataset/questoes.jsonl"

# Siglas/palavras curtas que viram lixo sem \b. Ampliar conforme aparecerem.
CURTAS_PERIGOSAS = {
    "bert", "gpt", "gan", "cnn", "rnn", "gru", "mlp", "vae", "rag", "llm",
    "sgd", "tpu", "gpu", "api", "ia", "ml", "bi", "vpn", "dns", "sql", "orm",
}

TEMAS = {
    "deep-learning": {
        "titulo": "Deep Learning e Redes Neurais Artificiais",
        "regex": (
            r"rede neural|redes neurais|neuronio|perceptron|backpropagation|retropropagacao"
            r"|deep learning|aprendizado profundo|aprendizagem profunda|funcao de ativacao"
            r"|funcoes de ativacao|\brelu\b|sigmoid|softmax|convoluc|\bcnn\b|\brnn\b|\blstm\b"
            r"|\bgru\b|transformer|transformador|autoatencao|mecanismo de atencao|autoencoder"
            r"|\bvae\b|\bgan\b|\bgans\b|adversaria|dropout|overfitting|underfitting"
            r"|camada oculta|camadas ocultas|camada de saida|camada de entrada|embedding"
            r"|fine-tuning|fine tuning|transfer learning|\bllm\b|\bllms\b|modelo de linguagem"
            r"|modelos de linguagem|\bbert\b|\bgpt\b|chatgpt|modelos de difusao"
            r"|descida do gradiente|gradiente descendente|\bsgd\b|vanishing gradient"
            r"|feedforward|feed-forward|multicamada|\bmlp\b|\btpu\b|tensorflow|pytorch|keras"
            r"|tokenizador|espaco latente|\brag\b|prompt|ia generativa|generativ"
        ),
        "subtemas": [
            ("1_FUNDAMENTOS (neuronio, camadas, ativacao, feedforward)",
             r"neuronio|perceptron|camada oculta|camadas ocultas|camada de saida|camada de entrada"
             r"|funcao de ativacao|funcoes de ativacao|\brelu\b|sigmoid|softmax|feedforward"
             r"|feed-forward|multicamada|\bmlp\b"),
            ("2_TREINAMENTO (gradiente, backprop, otimizacao, hardware)",
             r"backpropagation|retropropagacao|descida do gradiente|gradiente descendente"
             r"|\bsgd\b|vanishing|\btpu\b|epoca"),
            ("3_GENERALIZACAO (overfitting, dropout, regularizacao)",
             r"overfitting|underfitting|dropout|regulariza|validacao cruzada"),
            ("4_CNN / VISAO", r"convoluc|\bcnn\b|pooling"),
            ("5_SEQUENCIA E TRANSFORMER",
             r"\brnn\b|\blstm\b|\bgru\b|recorrente|transformer|transformador|autoatencao"
             r"|mecanismo de atencao"),
            ("6_GENERATIVOS (GAN, autoencoder, difusao)",
             r"\bgan\b|\bgans\b|adversaria|autoencoder|\bvae\b|modelos de difusao|espaco latente"),
            ("7_LLM / PLN APLICADO",
             r"\bllm\b|\bllms\b|modelo de linguagem|modelos de linguagem|\bbert\b|\bgpt\b"
             r"|chatgpt|embedding|tokenizador|\brag\b|prompt|fine-tuning|fine tuning"
             r"|transfer learning|ia generativa|generativ"),
            ("8_FERRAMENTAS E CONCEITO GERAL",
             r"tensorflow|pytorch|keras|deep learning|aprendizado profundo|aprendizagem profunda"
             r"|rede neural|redes neurais"),
        ],
    },
}


def normalizar(texto):
    t = unicodedata.normalize("NFD", (texto or "").lower())
    return "".join(c for c in t if unicodedata.category(c) != "Mn")


def chave_dedup(texto):
    t = normalizar(texto)
    return re.sub(r"[^a-z0-9 ]", " ", re.sub(r"\s+", " ", t)).strip()


def avisar_regex(padrao):
    """Alerta para siglas sem fronteira de palavra — o erro do `bert`/`cobertura`."""
    problemas = []
    for termo in re.split(r"\|", padrao):
        limpo = termo.strip()
        nu = re.sub(r"\\b|\\", "", limpo)
        if nu in CURTAS_PERIGOSAS and not limpo.startswith(r"\b"):
            problemas.append(nu)
    if problemas:
        print("  !! ALERTA: sigla(s) sem \\b — vai casar dentro de outra palavra:",
              ", ".join(sorted(set(problemas))), file=sys.stderr)
        print("     Ex.: 'bert' casa com cobertura/aberta/descoberta.\n", file=sys.stderr)


def carregar(dedup=True):
    regs, vistos = [], set()
    with open(ARQ, encoding="utf-8") as f:
        for linha in f:
            d = json.loads(linha)
            item = d.get("item") or ""
            if dedup:
                k = chave_dedup(item)
                if k in vistos:
                    continue
                vistos.add(k)
            d["_norm"] = normalizar(item)
            regs.append(d)
    return regs


def taxa_e(g):
    x = sum(1 for r in g if r["gabarito"] == "E")
    return x, len(g), (x / len(g) if g else float("nan"))


def perfilar(alvo, todos, titulo):
    print(f"\n{'='*70}\n{titulo}\n{'='*70}")
    xe, n, pe = taxa_e(alvo)
    _, nt, pt = taxa_e(todos)
    print(f"questões do tema: {n}  (acervo: {nt})")
    print(f"taxa de ERRADO no tema: {pe:.1%}   |   acervo inteiro: {pt:.1%}")
    if n >= 20:
        resto = [r for r in todos if r["id"] not in {a["id"] for a in alvo}]
        xr, nr, _ = taxa_e(resto)
        import math
        p = (xe + xr) / (n + nr)
        se = math.sqrt(p * (1 - p) * (1 / n + 1 / nr)) if n and nr else 0
        if se:
            z = (pe - xr / nr) / se
            print(f"  z = {z:+.2f}  ->  {'tende a ERRADO' if z > 1.96 else 'tende a CERTO' if z < -1.96 else 'sem desvio significativo'}")

    print("\ndensidade por ano (questões do tema por mil do acervo):")
    tot, dl = Counter(r["ano"] for r in todos), Counter(r["ano"] for r in alvo)
    for a in sorted(tot):
        pea = taxa_e([r for r in alvo if r["ano"] == a])[2]
        pes = f"{pea:.0%}" if dl[a] else "-"
        print(f"  {a}: {dl[a]:>3}/{tot[a]:<5} = {1000*dl[a]/tot[a]:>3.0f} por mil   (E={pes})")

    print("\npor disciplina:")
    for d, c in Counter(r.get("disciplina") for r in alvo).most_common(8):
        print(f"  {d:<38} {c}")
    print("\npor órgão (top 12):")
    for (a, o), c in Counter((r["ano"], r.get("orgao")) for r in alvo).most_common(12):
        print(f"  {a} {o:<28} {c}")


def agrupar(alvo, subtemas):
    vis, grupos = set(), defaultdict(list)
    for nome, pat in subtemas:
        rx = re.compile(pat)
        for r in alvo:
            if r["id"] in vis:
                continue
            if rx.search(r["_norm"]):
                grupos[nome].append(r)
                vis.add(r["id"])
    resto = [r for r in alvo if r["id"] not in vis]
    if resto:
        grupos["9_OUTROS"] = resto
    return grupos


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("tema", nargs="?", help="chave em TEMAS, ou nome livre com --regex")
    ap.add_argument("--regex", help="padrão ad hoc (texto normalizado, sem acento)")
    ap.add_argument("--saida", default="tema_questoes.md")
    ap.add_argument("--listar", action="store_true")
    ap.add_argument("--com-duplicatas", action="store_true")
    a = ap.parse_args()

    if a.listar or not a.tema:
        print("temas catalogados:")
        for k, v in TEMAS.items():
            print(f"  {k:<20} {v['titulo']}")
        print("\nnovo tema: --regex \"padrao1|padrao2\"  (depois adicione ao dict TEMAS)")
        return

    if a.tema in TEMAS:
        cfg = TEMAS[a.tema]
    elif a.regex:
        cfg = {"titulo": a.tema, "regex": a.regex, "subtemas": []}
    else:
        print(f"tema '{a.tema}' não catalogado. Use --regex ou --listar.", file=sys.stderr)
        sys.exit(1)

    avisar_regex(cfg["regex"])
    rx = re.compile(cfg["regex"])
    todos = carregar(dedup=not a.com_duplicatas)
    alvo = [r for r in todos if rx.search(r["_norm"])]
    if not alvo:
        print("nenhuma questão casou. Revise o padrão (texto SEM acento).", file=sys.stderr)
        sys.exit(1)

    perfilar(alvo, todos, cfg["titulo"])

    grupos = agrupar(alvo, cfg["subtemas"]) if cfg["subtemas"] else {"TODAS": alvo}
    with open(a.saida, "w", encoding="utf-8") as f:
        f.write(f"# {cfg['titulo']} — {len(alvo)} questões\n")
        for nome in list(grupos):
            g = grupos[nome]
            e = sum(1 for r in g if r["gabarito"] == "E")
            f.write(f"\n## {nome} — {len(g)} itens, {e}E/{len(g)-e}C\n\n")
            for r in sorted(g, key=lambda r: (r["ano"], r.get("orgao") or "")):
                f.write(f"[{r['gabarito']}] {r['ano']} {r.get('orgao')}: {r['item']}\n\n")

    print("\nagrupamento por subtema:")
    for nome, g in grupos.items():
        e = sum(1 for r in g if r["gabarito"] == "E")
        print(f"  {nome:<56} {len(g):>3} ({e}E/{len(g)-e}C)")
    print(f"\ntexto integral -> {a.saida}   (LEIA o arquivo antes de opinar sobre o tema)")


if __name__ == "__main__":
    main()
