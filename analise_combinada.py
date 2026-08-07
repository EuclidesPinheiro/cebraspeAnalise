"""
Efeito combinado: marcador linguístico + restrição de balanceamento do bloco.

Os dois sinais têm naturezas diferentes e isso muda o desenho do teste:

  - o LINGUÍSTICO está sempre disponível: só depende do texto do item;
  - o de BLOCO é condicional: só existe se você já sabe a resposta de algum
    item do mesmo comando.

Então o cenário realista é: numa prova, você responde com segurança os itens
que estudou e fica em dúvida no resto. A pergunta é quanto o que você já sabe
informa sobre o que você não sabe.

Simulação: revela-se k itens de cada bloco de 2026 e prevê-se os n-k restantes.
A distribuição de balanceamento vem SÓ do treino (2024-25); os itens revelados
são sorteados, porque supor que você conhece justamente os mais fáceis
inflaria o resultado.

Combinação em log-odds (naive Bayes): os canais são estruturalmente
independentes — um lê o texto, o outro conta gabaritos vizinhos.

Uso:
    python analise_combinada.py
"""

import json
import math
import random
import sys
from collections import Counter, defaultdict
from math import comb
from pathlib import Path

import numpy as np

from analise_gabarito import features, logistica, prever
from analise_sequencia import chave_ordem

ENTRADA = Path("dataset/questoes.jsonl")
SAIDA = Path("dataset/analise-combinada.json")
SEMENTE = 20260807
REPETICOES = 200


def logit(p, eps=1e-6):
    p = min(max(p, eps), 1 - eps)
    return math.log(p / (1 - p))


def sigmoide(z):
    return 1 / (1 + math.exp(-max(min(z, 30), -30)))


def blocos_de(qs):
    """(prova, comando) -> itens ordenados. Só blocos de 2 a 6 itens."""
    d = defaultdict(list)
    for q in qs:
        if q["comando"]:
            d[(q["prova"], q["comando"])].append(q)
    return [sorted(v, key=chave_ordem) for v in d.values() if 2 <= len(v) <= 6]


def prior_balanceamento(blocos_treino, p_global):
    """
    P(total de C = T | tamanho n), estimado no treino com suavização de
    Laplace contra a binomial — evita zero absoluto em células pouco vistas.
    """
    prior = {}
    for n in range(2, 7):
        grupo = [b for b in blocos_treino if len(b) == n]
        cont = Counter(sum(1 for q in b if q["gabarito"] == "C") for b in grupo)
        peso_nulo = 5.0          # equivale a 5 blocos "binomiais" de pseudo-contagem
        dist = []
        for T in range(n + 1):
            binom = comb(n, T) * (p_global ** T) * ((1 - p_global) ** (n - T))
            dist.append(cont.get(T, 0) + peso_nulo * binom)
        s = sum(dist)
        prior[n] = [x / s for x in dist], len(grupo)
    return prior


def p_bloco(n, k, j, prior):
    """
    P(um item desconhecido é C), sabendo j CERTOs entre k itens revelados
    de um bloco de n. Posterior sobre o total T via verossimilhança
    hipergeométrica, depois esperança da fração restante.
    """
    dist, _ = prior[n]
    num = den = 0.0
    for T in range(n + 1):
        if T < j or (n - T) < (k - j):
            continue
        vero = comb(T, j) * comb(n - T, k - j) / comb(n, k)
        w = dist[T] * vero
        den += w
        num += w * (T - j) / (n - k)
    return num / den if den > 0 else 0.5


def main():
    qs = [json.loads(l) for l in ENTRADA.open(encoding="utf-8")]
    treino = [q for q in qs if q["ano"] in (2024, 2025)]
    teste = [q for q in qs if q["ano"] == 2026]
    p_global = sum(1 for q in treino if q["gabarito"] == "C") / len(treino)

    # ---------------- modelo linguístico (mesmo do nível 2)
    nomes = list(features("x").keys())
    Xtr_raw = np.array([[features(q["item"])[n] for n in nomes] for q in treino])
    mu, sd = Xtr_raw.mean(0), Xtr_raw.std(0)
    sd[sd == 0] = 1.0
    Xtr = np.hstack([np.ones((len(treino), 1)), (Xtr_raw - mu) / sd])
    ytr = np.array([1.0 if q["gabarito"] == "E" else 0.0 for q in treino])
    w = logistica(Xtr, ytr)

    def p_ling_certo(item):
        x = np.array([features(item)[n] for n in nomes])
        xz = np.hstack([[1.0], (x - mu) / sd])
        return float(1 - prever(xz.reshape(1, -1), w)[0])   # P(CERTO)

    bl_tr = blocos_de(treino)
    bl_te = blocos_de(teste)
    prior = prior_balanceamento(bl_tr, p_global)

    print(f"treino: {len(treino)} questoes, {len(bl_tr)} blocos")
    print(f"teste : {len(teste)} questoes, {len(bl_te)} blocos")
    print(f"P(CERTO) treino = {p_global:.4f}\n")
    print("prior de balanceamento estimado no treino:")
    for n in range(2, 7):
        dist, ng = prior[n]
        print(f"  n={n} ({ng:4d} blocos): " +
              " ".join(f"{T}C={p:.3f}" for T, p in enumerate(dist)))

    # ---------------- simulação
    rng = random.Random(SEMENTE)
    print("\n" + "=" * 78)
    print("SIMULACAO EM 2026 — revela k itens do bloco, preve os demais")
    print("=" * 78)
    print(f"{'k':>3} {'n_prev':>7} {'ling':>8} {'bloco':>8} {'combinado':>10} "
          f"{'ganho':>8}")

    resultados = []
    for k in (1, 2, 3):
        acertos = {"ling": 0, "bloco": 0, "comb": 0}
        total = 0
        for _ in range(REPETICOES):
            for b in bl_te:
                n = len(b)
                if n - k < 1 or k >= n:
                    continue
                idx = list(range(n))
                rng.shuffle(idx)
                revelados, ocultos = idx[:k], idx[k:]
                j = sum(1 for i in revelados if b[i]["gabarito"] == "C")
                pb = p_bloco(n, k, j, prior)
                for i in ocultos:
                    real = b[i]["gabarito"]
                    pl = p_ling_certo(b[i]["item"])
                    pc = sigmoide(logit(pl) + logit(pb) - logit(p_global))
                    total += 1
                    acertos["ling"] += (("C" if pl > .5 else "E") == real)
                    acertos["bloco"] += (("C" if pb > .5 else "E") == real)
                    acertos["comb"] += (("C" if pc > .5 else "E") == real)
        if not total:
            continue
        a = {kk: v / total for kk, v in acertos.items()}
        n_prev = total // REPETICOES
        print(f"{k:>3} {n_prev:>7} {a['ling']:>7.1%} {a['bloco']:>7.1%} "
              f"{a['comb']:>9.1%} {a['comb'] - max(a['ling'], a['bloco']):>+7.1%}")
        resultados.append({"k": k, "n_previstos": n_prev,
                           "acc_linguistico": round(100 * a["ling"], 1),
                           "acc_bloco": round(100 * a["bloco"], 1),
                           "acc_combinado": round(100 * a["comb"], 1)})

    # ---------------- caso limite: sabe todos menos um
    print("\n" + "=" * 78)
    print("CASO LIMITE — sabe n-1 itens do bloco, preve o ultimo")
    print("=" * 78)
    ac = {"ling": 0, "bloco": 0, "comb": 0}
    tot = 0
    detalhe = defaultdict(lambda: [0, 0])
    for b in bl_te:
        n = len(b)
        for oculto in range(n):
            revelados = [i for i in range(n) if i != oculto]
            j = sum(1 for i in revelados if b[i]["gabarito"] == "C")
            pb = p_bloco(n, n - 1, j, prior)
            pl = p_ling_certo(b[oculto]["item"])
            pc = sigmoide(logit(pl) + logit(pb) - logit(p_global))
            real = b[oculto]["gabarito"]
            tot += 1
            ac["ling"] += (("C" if pl > .5 else "E") == real)
            ac["bloco"] += (("C" if pb > .5 else "E") == real)
            ac["comb"] += (("C" if pc > .5 else "E") == real)
            d = detalhe[n]
            d[0] += (("C" if pb > .5 else "E") == real)
            d[1] += 1
    print(f"  n previsoes: {tot}")
    for rot, v in ac.items():
        p = v / tot
        se = math.sqrt(p * (1 - p) / tot)
        print(f"    {rot:10s} {p:6.1%}   IC95 [{p-1.96*se:5.1%}, {p+1.96*se:5.1%}]")
    print("\n  so o sinal de bloco, por tamanho:")
    for n in sorted(detalhe):
        c, t = detalhe[n]
        if t >= 30:
            print(f"    blocos de {n}: {c/t:6.1%}  (n={t})")

    SAIDA.write_text(json.dumps({
        "blocos_treino": len(bl_tr), "blocos_teste": len(bl_te),
        "prior": {str(n): prior[n][0] for n in range(2, 7)},
        "simulacao": resultados,
        "limite": {r: round(100 * v / tot, 1) for r, v in ac.items()},
        "limite_n": tot,
    }, ensure_ascii=False), encoding="utf-8")
    print(f"\n-> {SAIDA}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
