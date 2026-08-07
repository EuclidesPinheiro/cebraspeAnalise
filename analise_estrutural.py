"""
Correlatos ESTRUTURAIS do gabarito: comprimento, pontuação, números, siglas.

A pergunta que interessa não é "comprimento correlaciona?" — correlaciona. É se
o efeito sobrevive ao controle de confundimento. Um item longo pode ser mais
CERTO só porque assuntos que rendem itens longos calham de ter mais CERTO.

Dois controles:
  1. DENTRO DO BLOCO — itens sob o mesmo comando tratam do mesmo assunto, na
     mesma prova, escritos pela mesma banca no mesmo dia. Comparar o item mais
     longo com o mais curto do bloco elimina assunto, ano e órgão de uma vez.
  2. MEDIAÇÃO — o efeito de comprimento some quando se controla por hedge?
     Frases com "pode/geralmente" são mais longas E mais CERTO; talvez o
     comprimento seja só um proxy do hedge.

Split temporal: 2024-25 treina/descreve, 2026 confirma.

Uso:
    python analise_estrutural.py
"""

import json
import math
import re
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

from analise_gabarito import logistica, prever
from analise_sequencia import chave_ordem

ENTRADA = Path("dataset/questoes.jsonl")
SAIDA = Path("dataset/analise-estrutural.json")

RE_HEDGE = re.compile(r"\b(pode|podem|poder[áa]|geralmente|normalmente|"
                      r"tipicamente|costuma\w*|usualmente)\b", re.I)


def _phi(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def pval(z):
    return 2 * (1 - _phi(abs(z)))


def medidas(item):
    palavras = re.findall(r"\S+", item)
    n_pal = len(palavras)
    return {
        "n_palavras": n_pal,
        "n_chars": len(item),
        "n_sentencas": max(len(re.findall(r"[.!?](?=\s|$)", item)), 1),
        "palavra_media": (sum(len(p) for p in palavras) / n_pal) if n_pal else 0,
        "n_virgulas": item.count(","),
        "n_parenteses": item.count("("),
        "n_dois_pontos": item.count(":"),
        "n_siglas": len(re.findall(r"\b[A-Z]{2,6}\b", item)),
        "n_que": len(re.findall(r"\bque\b", item, re.I)),
        "tem_numero": 1 if re.search(r"\d", item) else 0,
        "tem_percentual": 1 if re.search(r"\d\s*%", item) else 0,
    }


def por_quantil(qs, chave, k=5):
    """P(CERTO) por quantil da medida. Devolve linhas + teste de tendencia."""
    vals = [(medidas(q["item"])[chave], q["gabarito"]) for q in qs]
    vals.sort(key=lambda x: x[0])
    n = len(vals)
    linhas = []
    for b in range(k):
        fatia = vals[b * n // k:(b + 1) * n // k]
        if not fatia:
            continue
        c = sum(1 for _, g in fatia if g == "C")
        linhas.append({"quantil": b + 1, "n": len(fatia),
                       "mediana": fatia[len(fatia) // 2][0],
                       "pct_C": round(100 * c / len(fatia), 1)})
    # correlação ponto-bisserial entre a medida e 1{CERTO}
    x = np.array([v for v, _ in vals], float)
    y = np.array([1.0 if g == "C" else 0.0 for _, g in vals])
    if x.std() == 0:
        return linhas, 0.0, 1.0
    r = float(np.corrcoef(x, y)[0, 1])
    z = r * math.sqrt(len(x) - 1)
    return linhas, r, pval(z)


def main():
    qs = [json.loads(l) for l in ENTRADA.open(encoding="utf-8")]
    treino = [q for q in qs if q["ano"] in (2024, 2025)]
    teste = [q for q in qs if q["ano"] == 2026]

    medidas_lista = list(medidas("x y").keys())
    alfa = 0.05 / len(medidas_lista)
    print(f"treino {len(treino)} | teste {len(teste)} | "
          f"Bonferroni sobre {len(medidas_lista)} medidas (alfa={alfa:.4f})\n")

    print("=" * 78)
    print("1. CADA MEDIDA vs P(CERTO)  — treino, depois confirmação em 2026")
    print("=" * 78)
    print(f"{'medida':16s} {'r':>7} {'p':>10} {'sig':>4}   "
          f"{'P(C) Q1':>8} {'Q5':>7} {'delta':>7}   {'r 2026':>7}")
    resultados = []
    for m in medidas_lista:
        linhas, r, p = por_quantil(treino, m)
        _, r_te, _ = por_quantil(teste, m)
        q1, q5 = linhas[0]["pct_C"], linhas[-1]["pct_C"]
        sig = "SIM" if p < alfa else "-"
        replica = "ok" if (r * r_te > 0 and abs(r_te) > 0.02) else ""
        print(f"{m:16s} {r:+7.3f} {p:10.2e} {sig:>4}   "
              f"{q1:7.1f}% {q5:6.1f}% {q5-q1:+6.1f}   {r_te:+7.3f} {replica}")
        resultados.append({"medida": m, "r_treino": round(r, 4),
                           "p_treino": p, "significativo": p < alfa,
                           "r_teste": round(r_te, 4), "quantis": linhas})

    # ------------------------------------------------ detalhe do comprimento
    print("\n" + "=" * 78)
    print("2. COMPRIMENTO EM PALAVRAS — detalhe")
    print("=" * 78)
    for rot, lote in (("treino 2024-25", treino), ("teste 2026", teste)):
        linhas, r, p = por_quantil(lote, "n_palavras")
        print(f"\n  {rot}  (r={r:+.3f}, p={p:.2e})")
        for l in linhas:
            barra = "#" * round(l["pct_C"] / 2)
            print(f"    Q{l['quantil']}  mediana {l['mediana']:4d} palavras   "
                  f"P(C)={l['pct_C']:5.1f}%  n={l['n']:5d}  {barra}")

    # ------------------------------------------------ 3. controle DENTRO do bloco
    print("\n" + "=" * 78)
    print("3. CONTROLE: dentro do mesmo bloco de comando")
    print("=" * 78)
    print("   mesmo assunto, mesma prova, mesmo dia — o item mais LONGO do")
    print("   bloco e' mais CERTO que o mais CURTO?\n")
    blocos = defaultdict(list)
    for q in qs:
        if q["comando"]:
            blocos[(q["prova"], q["comando"])].append(q)

    vitorias = empates = derrotas = 0
    for itens in blocos.values():
        if not (2 <= len(itens) <= 6):
            continue
        itens = sorted(itens, key=lambda q: len(q["item"]))
        curto, longo = itens[0], itens[-1]
        if len(curto["item"]) == len(longo["item"]):
            continue
        if longo["gabarito"] == curto["gabarito"]:
            empates += 1
        elif longo["gabarito"] == "C":
            vitorias += 1
        else:
            derrotas += 1
    disc = vitorias + derrotas
    if disc:
        p_v = vitorias / disc
        se = math.sqrt(0.25 / disc)
        z = (p_v - 0.5) / se
        print(f"   blocos com gabaritos discordantes: {disc}  "
              f"(empatados, sem informacao: {empates})")
        print(f"   o mais LONGO e' o CERTO em {vitorias} deles ({p_v:.1%})")
        print(f"   z={z:+.2f}  p={pval(z):.2e}  "
              f"IC95 [{p_v-1.96*se:.1%}, {p_v+1.96*se:.1%}]")
        print(f"   -> {'EFEITO SOBREVIVE ao controle' if pval(z) < 0.01 else 'efeito NAO sobrevive'}")

    # ------------------------------------------------ 4. mediação pelo hedge
    print("\n" + "=" * 78)
    print("4. MEDIACAO: o comprimento e' so um proxy de hedge?")
    print("=" * 78)
    y = np.array([1.0 if q["gabarito"] == "C" else 0.0 for q in treino])
    tam = np.array([math.log(len(q["item"])) for q in treino])
    hed = np.array([1.0 if RE_HEDGE.search(q["item"]) else 0.0 for q in treino])
    tamz = (tam - tam.mean()) / tam.std()

    m1 = logistica(np.column_stack([np.ones(len(y)), tamz]), y)
    m2 = logistica(np.column_stack([np.ones(len(y)), tamz, hed]), y)
    print(f"   coef. do comprimento sozinho          : {m1[1]:+.4f}")
    print(f"   coef. do comprimento com hedge no modelo: {m2[1]:+.4f}  "
          f"(hedge: {m2[2]:+.4f})")
    reducao = 100 * (1 - abs(m2[1]) / abs(m1[1])) if m1[1] else 0
    print(f"   reducao do coeficiente: {reducao:.1f}%")
    print(f"   -> {'comprimento e' + chr(39) + ' majoritariamente hedge' if reducao > 50 else 'comprimento tem efeito PROPRIO'}")

    # correlação entre as duas variáveis
    print(f"\n   corr(log comprimento, hedge) = {np.corrcoef(tam, hed)[0,1]:+.3f}")

    SAIDA.write_text(json.dumps({
        "medidas": resultados,
        "dentro_do_bloco": {"discordantes": disc, "longo_e_certo": vitorias,
                            "pct": round(100 * p_v, 1) if disc else None,
                            "z": round(z, 2) if disc else None},
        "mediacao": {"coef_sozinho": round(float(m1[1]), 4),
                     "coef_com_hedge": round(float(m2[1]), 4),
                     "reducao_pct": round(reducao, 1)},
    }, ensure_ascii=False), encoding="utf-8")
    print(f"\n-> {SAIDA}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
