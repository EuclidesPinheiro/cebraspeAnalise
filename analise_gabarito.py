"""
Nível 2: o gabarito é previsível pelo texto do item?

Duas frentes, ambas avaliadas FORA DA AMOSTRA:
  A. marcadores linguísticos hipotetizados -> regressão logística
  B. termos discriminativos descobertos pelo próprio método (log-odds bayesiano)

Split TEMPORAL, não aleatório: treina em 2024-2025, testa em 2026. Split
aleatório inflaria o resultado, porque questões recicladas cairiam dos dois
lados — e o uso real é justamente prever um ano futuro.

Sem sklearn no ambiente: a regressão logística é gradiente descendente com L2,
e a AUC sai da estatística de Mann-Whitney.

Uso:
    python analise_gabarito.py
"""

import json
import math
import re
import sys
import unicodedata
from collections import Counter
from pathlib import Path

import numpy as np

ENTRADA = Path("dataset/questoes.jsonl")
SAIDA = Path("dataset/analise-gabarito.json")

# ------------------------------------------------------- marcadores hipotetizados
MARCADORES = {
    "absoluto": r"\b(sempre|nunca|jamais|todos?|toda|todas|qualquer|nenhum|nenhuma|"
                r"cada|invariavelmente)\b",
    "exclusividade": r"\b(apenas|somente|exclusivamente|unicamente|s[óo]mente)\b",
    "obrigatoriedade": r"\b(necessariamente|obrigatori\w+|imprescind\w+|indispens\w+|"
                       r"deve[m]?\s+ser|dever[áa][^\s]*)\b",
    "impossibilidade": r"(n[ãa]o\s+(pode|podem|é\s+poss[íi]vel|permite|admite)|"
                       r"imposs[íi]vel|incapaz|veda\w+|proib\w+)",
    "hedge": r"\b(pode|podem|poder[áa]|geralmente|normalmente|tipicamente|"
             r"costuma\w*|em\s+geral|usualmente)\b",
    "negacao": r"\b(n[ãa]o|nem|tampouco|sem\s+que)\b",
    "comparativo": r"\b(mais|menos|maior|menor|melhor|pior|superior|inferior)\b",
    "condicional": r"\b(caso|se\s+|desde\s+que|contanto|salvo)\b",
    "enumeracao": r"\b(primeiro|segundo|terceiro|respectivamente|a\s+seguir)\b",
    "quantificador_num": r"\b\d+\s*(%|por\s+cento)|\b\d{1,3}\b",
}


def _sem_acento(s):
    return "".join(c for c in unicodedata.normalize("NFD", s)
                   if unicodedata.category(c) != "Mn")


def features(item):
    t = item.lower()
    f = {}
    for nome, padrao in MARCADORES.items():
        f[nome] = 1.0 if re.search(padrao, t, re.I) else 0.0
    f["log_tam"] = math.log(max(len(item), 1))
    f["n_siglas"] = min(len(re.findall(r"\b[A-Z]{2,6}\b", item)), 6) / 6.0
    f["tem_parenteses"] = 1.0 if "(" in item else 0.0
    f["n_virgulas"] = min(item.count(","), 8) / 8.0
    return f


# ----------------------------------------------------------------- estatística
def teste_proporcao(k, n, p0):
    """z de uma proporção contra a base. Devolve (p_obs, z, p_valor bicaudal)."""
    if n == 0:
        return None, None, None
    p = k / n
    se = math.sqrt(p0 * (1 - p0) / n)
    z = (p - p0) / se if se else 0.0
    pv = 2 * (1 - _phi(abs(z)))
    return p, z, pv


def _phi(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def auc(y, s):
    """AUC via Mann-Whitney, com tratamento de empates."""
    ordem = np.argsort(s, kind="mergesort")
    r = np.empty(len(s), float)
    sr = s[ordem]
    i = 0
    while i < len(sr):
        j = i
        while j + 1 < len(sr) and sr[j + 1] == sr[i]:
            j += 1
        r[ordem[i:j + 1]] = (i + j) / 2.0 + 1
        i = j + 1
    n1 = y.sum()
    n0 = len(y) - n1
    if n1 == 0 or n0 == 0:
        return float("nan")
    return (r[y == 1].sum() - n1 * (n1 + 1) / 2) / (n1 * n0)


def logistica(X, y, lam=1.0, passos=3000, lr=0.5):
    n, d = X.shape
    w = np.zeros(d)
    for _ in range(passos):
        z = X @ w
        p = 1 / (1 + np.exp(-np.clip(z, -30, 30)))
        g = X.T @ (p - y) / n
        g[1:] += lam * w[1:] / n           # sem regularizar o intercepto
        w -= lr * g
    return w


def prever(X, w):
    return 1 / (1 + np.exp(-np.clip(X @ w, -30, 30)))


# ------------------------------------------------------- B. log-odds bayesiano
def log_odds(docs_a, docs_b, min_df=12):
    """
    Monroe et al. (2008): log-odds-ratio com prior de Dirichlet informativo.
    Robusto para termos raros, ao contrário da razão bruta de frequências.
    """
    ca, cb = Counter(), Counter()
    for d in docs_a:
        ca.update(d)
    for d in docs_b:
        cb.update(d)
    vocab = {t for t in set(ca) | set(cb) if ca[t] + cb[t] >= min_df}
    na, nb = sum(ca[t] for t in vocab), sum(cb[t] for t in vocab)
    total = Counter()
    total.update(ca)
    total.update(cb)
    n_tot = sum(total[t] for t in vocab)
    a0 = 500.0

    saida = []
    for t in vocab:
        alpha = a0 * total[t] / n_tot
        ya, yb = ca[t] + alpha, cb[t] + alpha
        delta = math.log(ya / (na + a0 - ya)) - math.log(yb / (nb + a0 - yb))
        var = 1 / ya + 1 / yb
        saida.append({"termo": t, "z": delta / math.sqrt(var),
                      "n_a": ca[t], "n_b": cb[t]})
    saida.sort(key=lambda x: -x["z"])
    return saida


def tokenizar(s):
    return re.findall(r"[a-z0-9]{3,}", _sem_acento(s.lower()))


# --------------------------------------------------------------------- main
def main():
    qs = [json.loads(l) for l in ENTRADA.open(encoding="utf-8")]
    treino = [q for q in qs if q["ano"] in (2024, 2025)]
    teste = [q for q in qs if q["ano"] == 2026]
    print(f"treino (2024-25): {len(treino)}   teste (2026): {len(teste)}")

    base_tr = sum(1 for q in treino if q["gabarito"] == "E") / len(treino)
    base_te = sum(1 for q in teste if q["gabarito"] == "E") / len(teste)
    print(f"P(ERRADO) treino={base_tr:.1%}  teste={base_te:.1%}\n")

    # ---------------- A1. teste de cada marcador, com Bonferroni
    print("=" * 74)
    print("A1. MARCADORES ISOLADOS (treino), Bonferroni sobre "
          f"{len(MARCADORES)} hipoteses")
    print("=" * 74)
    alfa = 0.05 / len(MARCADORES)
    marcadores_rel = []
    for nome, padrao in MARCADORES.items():
        rx = re.compile(padrao, re.I)
        com = [q for q in treino if rx.search(q["item"])]
        k = sum(1 for q in com if q["gabarito"] == "E")
        p, z, pv = teste_proporcao(k, len(com), base_tr)
        if p is None or len(com) < 30:
            print(f"  {nome:18s} n={len(com):5d}  (amostra pequena)")
            continue
        passa = pv < alfa
        marcadores_rel.append({"marcador": nome, "n": len(com),
                               "p_erro": round(100 * p, 1),
                               "delta_pp": round(100 * (p - base_tr), 1),
                               "z": round(z, 2), "p_valor": pv,
                               "significativo": passa})
        print(f"  {nome:18s} n={len(com):5d}  P(E)={p:6.1%}  "
              f"delta={100*(p-base_tr):+5.1f}pp  z={z:+6.2f}  "
              f"p={pv:.2e}  {'SIM' if passa else 'nao'}")

    # ---------------- A2. modelo
    nomes = list(features("x").keys())
    def mat(lote):
        X = np.array([[features(q["item"])[n] for n in nomes] for q in lote])
        mu, sd = X.mean(0), X.std(0)
        return X, mu, sd

    Xtr_raw, mu, sd = mat(treino)
    sd[sd == 0] = 1.0
    Xtr = np.hstack([np.ones((len(treino), 1)), (Xtr_raw - mu) / sd])
    ytr = np.array([1.0 if q["gabarito"] == "E" else 0.0 for q in treino])

    Xte_raw = np.array([[features(q["item"])[n] for n in nomes] for q in teste])
    Xte = np.hstack([np.ones((len(teste), 1)), (Xte_raw - mu) / sd])
    yte = np.array([1.0 if q["gabarito"] == "E" else 0.0 for q in teste])

    w = logistica(Xtr, ytr)
    ptr, pte = prever(Xtr, w), prever(Xte, w)

    print("\n" + "=" * 74)
    print("A2. MODELO — treinado em 2024-25, avaliado em 2026")
    print("=" * 74)
    acc_tr = ((ptr > 0.5) == ytr).mean()
    acc_te = ((pte > 0.5) == yte).mean()
    baseline = max(base_te, 1 - base_te)
    print(f"  acuracia treino : {acc_tr:.1%}")
    print(f"  acuracia teste  : {acc_te:.1%}   (chutar a maioria: {baseline:.1%})")
    print(f"  AUC treino      : {auc(ytr, ptr):.3f}")
    print(f"  AUC teste       : {auc(yte, pte):.3f}   (0.5 = aleatorio)")

    print("\n  pesos (padronizados, positivo = empurra para ERRADO):")
    for nome, coef in sorted(zip(nomes, w[1:]), key=lambda x: -abs(x[1])):
        print(f"    {coef:+6.3f}  {nome}")

    # calibração em decis
    print("\n  calibracao no teste (o modelo sabe o que nao sabe?):")
    ordem = np.argsort(pte)
    calib = []
    for b in range(5):
        idx = ordem[b * len(ordem) // 5:(b + 1) * len(ordem) // 5]
        prev, obs = pte[idx].mean(), yte[idx].mean()
        calib.append({"previsto": round(100 * prev, 1), "observado": round(100 * obs, 1),
                      "n": len(idx)})
        print(f"    quintil {b+1}: previsto {prev:5.1%}  observado {obs:5.1%}  n={len(idx)}")

    # cobertura x acurácia — o que interessa na prova
    print("\n  uso pratico: so responder quando o modelo esta confiante")
    cobertura = []
    for lim in (0.50, 0.55, 0.60, 0.65, 0.70):
        sel = (pte >= lim) | (pte <= 1 - lim)
        if sel.sum() < 20:
            continue
        a = ((pte[sel] > 0.5) == yte[sel]).mean()
        cobertura.append({"limiar": lim, "cobertura": round(100 * sel.mean(), 1),
                          "acuracia": round(100 * a, 1), "n": int(sel.sum())})
        print(f"    |p-0.5| >= {lim-0.5:.2f}: cobre {sel.mean():5.1%} das questoes "
              f"(n={sel.sum():4d}), acerta {a:5.1%}")

    # ---------------- B. termos descobertos
    print("\n" + "=" * 74)
    print("B. TERMOS DISCRIMINATIVOS descobertos (log-odds bayesiano, treino)")
    print("=" * 74)
    docs_e = [tokenizar(q["item"]) for q in treino if q["gabarito"] == "E"]
    docs_c = [tokenizar(q["item"]) for q in treino if q["gabarito"] == "C"]
    termos = log_odds(docs_e, docs_c)

    print("\n  puxam para ERRADO:")
    for t in termos[:14]:
        print(f"    z={t['z']:+6.2f}  {t['termo']:22s} E={t['n_a']:4d} C={t['n_b']:4d}")
    print("\n  puxam para CERTO:")
    for t in termos[-14:][::-1]:
        print(f"    z={t['z']:+6.2f}  {t['termo']:22s} E={t['n_a']:4d} C={t['n_b']:4d}")

    # validação fora da amostra dos termos descobertos
    print("\n  validacao em 2026 dos 20 termos mais extremos de cada lado:")
    top_e = {t["termo"] for t in termos[:20]}
    top_c = {t["termo"] for t in termos[-20:]}
    for rotulo, conj, esperado in (("ERRADO", top_e, "E"), ("CERTO", top_c, "C")):
        alvo = [q for q in teste if conj & set(tokenizar(q["item"]))]
        if not alvo:
            continue
        acerto = sum(1 for q in alvo if q["gabarito"] == esperado) / len(alvo)
        print(f"    itens de 2026 com termo do grupo {rotulo}: n={len(alvo):4d}, "
              f"{acerto:5.1%} sao {esperado}  (base {base_te if esperado=='E' else 1-base_te:.1%})")

    SAIDA.write_text(json.dumps({
        "treino": len(treino), "teste": len(teste),
        "base_treino_E": round(100 * base_tr, 1), "base_teste_E": round(100 * base_te, 1),
        "marcadores": marcadores_rel,
        "modelo": {"acuracia_treino": round(100 * acc_tr, 1),
                   "acuracia_teste": round(100 * acc_te, 1),
                   "baseline_teste": round(100 * baseline, 1),
                   "auc_treino": round(auc(ytr, ptr), 3),
                   "auc_teste": round(auc(yte, pte), 3),
                   "pesos": {n: round(float(c), 3) for n, c in zip(nomes, w[1:])},
                   "calibracao": calib, "cobertura": cobertura},
        "termos_erro": termos[:20], "termos_certo": termos[-20:][::-1],
    }, ensure_ascii=False), encoding="utf-8")
    print(f"\n-> {SAIDA}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
