"""
Procura estrutura ESCONDIDA na sequência de gabaritos.

Hipótese: o CESPE não sorteia C/E de forma independente. Se houver
balanceamento dentro de um bloco de itens sob o mesmo comando, ou
anticorrelação entre itens vizinhos, o gabarito de um item carrega informação
sobre o do vizinho — e isso é explorável sem saber o conteúdo.

Três testes, todos contra o modelo nulo de moedas independentes:
  1. blocos sob o mesmo comando: a distribuição de C é mais achatada que a binomial?
  2. itens vizinhos na prova: P(igual ao anterior) difere de 50%?
  3. corridas (runs): há menos sequências longas do mesmo gabarito que o esperado?

O id do Qconcursos é sequencial dentro de uma prova, então a ordem por id
aproxima a ordem de aplicação. Provas do BACEN usam o nº do item, que é exato.

Uso:
    python analise_sequencia.py
"""

import json
import math
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ENTRADA = Path("dataset/questoes.jsonl")


def _phi(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def z_para_p(z):
    return 2 * (1 - _phi(abs(z)))


def chave_ordem(q):
    """Posição aproximada do item na prova."""
    m = re.match(r"Q(\d+)$", q["id"])
    if m:
        return int(m.group(1))
    m = re.match(r"BACEN2024-(\d+)$", q["id"])
    return int(m.group(1)) if m else 0


def main():
    qs = [json.loads(l) for l in ENTRADA.open(encoding="utf-8")]
    p_c = sum(1 for q in qs if q["gabarito"] == "C") / len(qs)
    print(f"{len(qs)} questoes | P(CERTO) global = {p_c:.4f}\n")

    # ---------------------------------------------------------- 1. blocos
    print("=" * 74)
    print("1. BLOCOS SOB O MESMO COMANDO — a banca equilibra C e E?")
    print("=" * 74)
    blocos = defaultdict(list)
    for q in qs:
        if q["comando"]:
            blocos[(q["prova"], q["comando"])].append(q)

    # só blocos plausíveis: itens contíguos e tamanho tipico de CESPE
    validos = []
    for (prova, _), itens in blocos.items():
        if 2 <= len(itens) <= 8:
            validos.append(sorted(itens, key=chave_ordem))
    print(f"blocos reconstruidos: {len(validos)}  "
          f"(itens: {sum(len(b) for b in validos)})")

    for k in (2, 3, 4, 5):
        grupo = [b for b in validos if len(b) == k]
        if len(grupo) < 40:
            continue
        obs = Counter(sum(1 for q in b if q["gabarito"] == "C") for b in grupo)
        n = len(grupo)
        print(f"\n  blocos de {k} itens (n={n}):")
        print(f"    {'nº de C':>8} {'observado':>10} {'esperado':>10} {'z':>7}")
        qui = 0.0
        for c in range(k + 1):
            esp = n * math.comb(k, c) * (p_c ** c) * ((1 - p_c) ** (k - c))
            o = obs.get(c, 0)
            se = math.sqrt(esp * (1 - esp / n)) if esp > 0 else 0
            z = (o - esp) / se if se > 0.5 else float("nan")
            if esp > 0:
                qui += (o - esp) ** 2 / esp
            marca = "  <<" if abs(z) > 2.5 else ""
            print(f"    {c:>8} {o:>10} {esp:>10.1f} {z:>7.2f}{marca}")
        # homogêneos (todos iguais) vs esperado
        homo_o = obs.get(0, 0) + obs.get(k, 0)
        homo_e = n * ((p_c ** k) + ((1 - p_c) ** k))
        se = math.sqrt(homo_e * (1 - homo_e / n))
        zh = (homo_o - homo_e) / se if se > 0 else float("nan")
        print(f"    blocos homogeneos: obs={homo_o}  esp={homo_e:.1f}  "
              f"z={zh:+.2f}  p={z_para_p(zh):.2e}")
        print(f"    qui-quadrado (gl={k}): {qui:.2f}")

    # ---------------------------------------------------- 2. vizinhos
    print("\n" + "=" * 74)
    print("2. ITENS VIZINHOS NA MESMA PROVA — o gabarito anterior informa?")
    print("=" * 74)
    por_prova = defaultdict(list)
    for q in qs:
        if q["prova"]:
            por_prova[q["prova"]].append(q)

    igual = dif = 0
    for prova, itens in por_prova.items():
        itens = sorted(itens, key=chave_ordem)
        for a, b in zip(itens, itens[1:]):
            # só conta se realmente contíguos na numeração
            if chave_ordem(b) - chave_ordem(a) != 1:
                continue
            if a["gabarito"] == b["gabarito"]:
                igual += 1
            else:
                dif += 1
    tot = igual + dif
    if tot:
        p_ig = igual / tot
        # sob independência, P(igual) = p^2 + (1-p)^2
        p0 = p_c ** 2 + (1 - p_c) ** 2
        se = math.sqrt(p0 * (1 - p0) / tot)
        z = (p_ig - p0) / se
        print(f"  pares contiguos: {tot}")
        print(f"  P(gabarito igual ao anterior) = {p_ig:.4f}")
        print(f"  esperado sob independencia    = {p0:.4f}")
        print(f"  z = {z:+.2f}   p = {z_para_p(z):.2e}")
        print(f"  -> {'ANTICORRELACAO' if z < -2.58 else 'CORRELACAO' if z > 2.58 else 'nada detectavel'}")

    # ---------------------------------------------------- 3. corridas
    print("\n" + "=" * 74)
    print("3. CORRIDAS (runs) DENTRO DA PROVA")
    print("=" * 74)
    corridas_obs = Counter()
    total_runs = n_itens = 0
    for prova, itens in por_prova.items():
        itens = sorted(itens, key=chave_ordem)
        seq, atual = [], []
        for q in itens:
            if atual and chave_ordem(q) - chave_ordem(atual[-1]) != 1:
                seq.append(atual)
                atual = []
            atual.append(q)
        if atual:
            seq.append(atual)
        for trecho in seq:
            if len(trecho) < 4:
                continue
            g = [q["gabarito"] for q in trecho]
            n_itens += len(g)
            r = 1
            comp = 1
            for i in range(1, len(g)):
                if g[i] == g[i - 1]:
                    comp += 1
                else:
                    corridas_obs[comp] += 1
                    comp = 1
                    r += 1
            corridas_obs[comp] += 1
            total_runs += r
    if n_itens:
        esp_runs = n_itens * 2 * p_c * (1 - p_c)
        print(f"  itens em trechos contiguos: {n_itens}")
        print(f"  corridas observadas: {total_runs}   esperado: {esp_runs:.0f}")
        print(f"  (mais corridas = alternancia excessiva; menos = agrupamento)")
        # Sob independencia o comprimento das corridas e' ~geometrico(1/2) para
        # p~0.5: a fracao de corridas de comprimento c vale 0.5^c. Compara-se a
        # FRACAO, nao a contagem — os totais de corridas diferem entre obs e nulo.
        print("\n  comprimento das corridas (fracao do total de corridas):")
        for c in sorted(corridas_obs):
            if c > 6:
                break
            frac_o = corridas_obs[c] / total_runs
            frac_e = (p_c ** c) * (1 - p_c) + ((1 - p_c) ** c) * p_c
            print(f"    {c:2d}: obs={corridas_obs[c]:5d} ({frac_o:5.1%})   "
                  f"esperado {frac_e:5.1%}")

    print("\n" + "=" * 74)
    print("NOTA: a ordem vem do id do Qconcursos, que e sequencial dentro de uma")
    print("prova mas NAO garante que o nº do item na prova seja o mesmo. Trechos")
    print("nao contiguos foram descartados; ainda assim, leia como aproximacao.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
