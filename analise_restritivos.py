"""Marcadores restritivos em itens curtos: o gabarito tende a ERRADO?

Hipotese levantada em 2024-25 (treino) e verificada em 2026 (teste, held-out).
Convencao do projeto: split temporal, nunca aleatorio; Bonferroni sobre o numero
de hipoteses testadas.
"""

import json
import math
import re
import unicodedata
from collections import Counter

ARQ = "dataset/questoes.jsonl"
LIMITE_PALAVRAS = 18

# Termos pedidos, na forma literal. As variantes existem porque "vedado" e
# "obrigatorio" flexionam; sao testadas a parte, como analise de sensibilidade.
MARCADORES = [
    "nao pode",
    "impossivel",
    "vedado",
    "incapaz",
    "apenas",
    "somente",
    "exclusivamente",
    "unicamente",
    "necessariamente",
    "obrigatorio",
    "imprescindivel",
]

VARIANTES = {
    "nao pode": ["nao pode", "nao podem", "nao podera", "nao poderao", "nao pode ser"],
    "impossivel": ["impossivel", "impossiveis"],
    "vedado": ["vedado", "vedada", "vedados", "vedadas", "veda", "vedar"],
    "incapaz": ["incapaz", "incapazes"],
    "apenas": ["apenas"],
    "somente": ["somente"],
    "exclusivamente": ["exclusivamente", "exclusivo", "exclusiva", "exclusivos", "exclusivas"],
    "unicamente": ["unicamente", "unico", "unica"],
    "necessariamente": ["necessariamente"],
    "obrigatorio": ["obrigatorio", "obrigatoria", "obrigatorios", "obrigatorias", "obrigatoriamente"],
    "imprescindivel": ["imprescindivel", "imprescindiveis"],
}


def normalizar(texto):
    t = unicodedata.normalize("NFD", texto.lower())
    return "".join(c for c in t if unicodedata.category(c) != "Mn")


def compilar(termos):
    return {t: re.compile(r"\b" + re.escape(t) + r"\b") for t in termos}


RX_LITERAL = compilar(MARCADORES)
RX_VARIANTE = {base: [re.compile(r"\b" + re.escape(v) + r"\b") for v in vs]
               for base, vs in VARIANTES.items()}


def chave_dedup(texto):
    t = normalizar(texto)
    return re.sub(r"[^a-z0-9 ]", " ", re.sub(r"\s+", " ", t)).strip()


def carregar(dedup=True):
    regs = []
    vistos = set()
    with open(ARQ, encoding="utf-8") as f:
        for linha in f:
            d = json.loads(linha)
            item = d.get("item") or ""
            if dedup:
                k = chave_dedup(item)
                if k in vistos:
                    continue
                vistos.add(k)
            norm = normalizar(item)
            regs.append({
                "id": d["id"],
                "ano": d["ano"],
                "gab": d["gabarito"],
                "item": item,
                "norm": norm,
                "n_palavras": len(item.split()),
                "hits": [m for m, rx in RX_LITERAL.items() if rx.search(norm)],
                "hits_var": [b for b, rxs in RX_VARIANTE.items()
                             if any(rx.search(norm) for rx in rxs)],
            })
    return regs


# --- estatistica (sem scipy, conforme convencao do projeto) ---------------

def norm_cdf(z):
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


def z_duas_proporcoes(x1, n1, x2, n2):
    """z e p bilateral para diferenca de duas proporcoes (pooled)."""
    if n1 == 0 or n2 == 0:
        return float("nan"), float("nan"), float("nan")
    p1, p2 = x1 / n1, x2 / n2
    p = (x1 + x2) / (n1 + n2)
    se = math.sqrt(p * (1 - p) * (1 / n1 + 1 / n2))
    if se == 0:
        return float("nan"), float("nan"), p1 - p2
    z = (p1 - p2) / se
    return z, 2 * (1 - norm_cdf(abs(z))), p1 - p2


def ic95(x, n):
    """Intervalo de Wilson."""
    if n == 0:
        return (float("nan"), float("nan"))
    z = 1.959964
    p = x / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    m = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (c - m, c + m)


def taxa_e(grupo):
    n = len(grupo)
    x = sum(1 for r in grupo if r["gab"] == "E")
    return x, n, (x / n if n else float("nan"))


def linha(rot, grupo):
    x, n, p = taxa_e(grupo)
    lo, hi = ic95(x, n)
    return f"  {rot:<34} n={n:>5}  E={p:6.1%}  IC95=[{lo:.1%}, {hi:.1%}]"


# --- execucao ------------------------------------------------------------

def bloco(regs, titulo, chave_hits="hits"):
    print(f"\n{titulo}")
    print("=" * len(titulo))
    curtos = [r for r in regs if r["n_palavras"] <= LIMITE_PALAVRAS]
    marc = [r for r in curtos if r[chave_hits]]
    curtos_sem = [r for r in curtos if not r[chave_hits]]
    longos = [r for r in regs if r["n_palavras"] > LIMITE_PALAVRAS]

    print(linha("TODOS", regs))
    print(linha(f"curtos (<={LIMITE_PALAVRAS} pal.)", curtos))
    print(linha("curtos SEM marcador", curtos_sem))
    print(linha("curtos COM marcador  <-- alvo", marc))
    print(linha(f"longos (>{LIMITE_PALAVRAS} pal.)", longos))

    x1, n1, _ = taxa_e(marc)
    # Contraste principal: controla comprimento (curto vs curto)
    x2, n2, _ = taxa_e(curtos_sem)
    z, p, dif = z_duas_proporcoes(x1, n1, x2, n2)
    print(f"\n  alvo vs curtos-sem-marcador: dif={dif:+.1%} p.p.  z={z:+.2f}  p={p:.4f}")
    # Contraste secundario: contra o resto todo
    resto = [r for r in regs if not (r["n_palavras"] <= LIMITE_PALAVRAS and r[chave_hits])]
    x3, n3, _ = taxa_e(resto)
    z2, p2, dif2 = z_duas_proporcoes(x1, n1, x3, n3)
    print(f"  alvo vs todo o resto:        dif={dif2:+.1%} p.p.  z={z2:+.2f}  p={p2:.4f}")
    return marc, curtos_sem, (z, p, dif)


def por_marcador(regs, titulo, n_hip, chave_hits="hits"):
    print(f"\n{titulo}  (Bonferroni: alfa=0,05/{n_hip} = {0.05 / n_hip:.4f})")
    curtos = [r for r in regs if r["n_palavras"] <= LIMITE_PALAVRAS]
    base = [r for r in curtos if not r[chave_hits]]
    xb, nb, pb = taxa_e(base)
    print(f"  baseline (curtos sem marcador): n={nb}  E={pb:.1%}")
    print(f"  {'marcador':<18} {'n':>4} {'E%':>7} {'dif':>8} {'z':>6} {'p':>8}  sig")
    linhas = []
    for m in MARCADORES:
        g = [r for r in curtos if m in r[chave_hits]]
        x, n, p = taxa_e(g)
        if n == 0:
            linhas.append((m, 0, float("nan"), float("nan"), float("nan"), float("nan")))
            continue
        z, pv, dif = z_duas_proporcoes(x, n, xb, nb)
        linhas.append((m, n, p, dif, z, pv))
    for m, n, p, dif, z, pv in sorted(linhas, key=lambda t: -(t[1] or 0)):
        if n == 0:
            print(f"  {m:<18} {0:>4}       -        -      -        -")
            continue
        sig = "*" if pv < 0.05 / n_hip else ("(bruto)" if pv < 0.05 else "")
        print(f"  {m:<18} {n:>4} {p:>6.1%} {dif:>+8.1%} {z:>+6.2f} {pv:>8.4f}  {sig}")


def main():
    import sys
    dedup = "--com-duplicatas" not in sys.argv
    regs = carregar(dedup=dedup)
    treino = [r for r in regs if r["ano"] in (2024, 2025)]
    teste = [r for r in regs if r["ano"] == 2026]

    print(f"dedup por texto do item: {dedup}")
    print(f"registros: {len(regs)}  treino(2024-25)={len(treino)}  teste(2026)={len(teste)}")

    print("\n\n########## TREINO 2024-2025 (levantamento) ##########")
    marc_tr, _, res_tr = bloco(treino, "Literal (termos exatos pedidos)")
    por_marcador(treino, "Por marcador, isolado (treino)", n_hip=len(MARCADORES))

    print("\n\n########## TESTE 2026 (verificacao held-out) ##########")
    marc_te, _, res_te = bloco(teste, "Literal (termos exatos pedidos)")
    por_marcador(teste, "Por marcador, isolado (teste 2026)", n_hip=len(MARCADORES))

    print("\n\n########## SENSIBILIDADE: variantes flexionadas ##########")
    bloco(treino, "Treino 2024-25 (com variantes)", chave_hits="hits_var")
    bloco(teste, "Teste 2026 (com variantes)", chave_hits="hits_var")

    print("\n\n########## SENSIBILIDADE: corte de comprimento ##########")
    for lim in (10, 14, 18, 22, 26, 30, 10**6):
        for rot, base in (("treino", treino), ("2026", teste)):
            alvo = [r for r in base if r["n_palavras"] <= lim and r["hits"]]
            ctrl = [r for r in base if r["n_palavras"] <= lim and not r["hits"]]
            x1, n1, p1 = taxa_e(alvo)
            x2, n2, p2 = taxa_e(ctrl)
            z, pv, dif = z_duas_proporcoes(x1, n1, x2, n2)
            rotlim = "sem corte" if lim > 1000 else f"<={lim:>3}"
            print(f"  {rotlim:>9} {rot:<7} alvo n={n1:>4} E={p1:6.1%} | ctrl n={n2:>4} "
                  f"E={p2:6.1%} | dif={dif:+6.1%} z={z:+5.2f} p={pv:.4f}")

    print("\n\n########## DESEMPENHO DA REGRA 'marcado+curto => ERRADO' ##########")
    for rot, base in (("treino 2024-25", treino), ("TESTE 2026", teste)):
        alvo = [r for r in base if r["n_palavras"] <= LIMITE_PALAVRAS and r["hits"]]
        x, n, p = taxa_e(alvo)
        cob = n / len(base) if base else 0
        print(f"  {rot:<15} acertos={x}/{n} = {p:.1%}  cobertura={cob:.1%} das questoes")

    print("\n\n########## AMOSTRA DE ITENS ALVO (2026) ##########")
    for r in marc_te[:25]:
        print(f"  [{r['gab']}] ({r['n_palavras']}p, {'/'.join(r['hits'])}) {r['item'][:110]}")

    print("\n\n########## DISTRIBUICAO C/E GERAL ##########")
    for rot, base in (("2024", [r for r in regs if r["ano"] == 2024]),
                      ("2025", [r for r in regs if r["ano"] == 2025]),
                      ("2026", teste)):
        c = Counter(r["gab"] for r in base)
        tot = sum(c.values())
        print(f"  {rot}: C={c['C']} ({c['C']/tot:.1%})  E={c['E']} ({c['E']/tot:.1%})  n={tot}")


if __name__ == "__main__":
    main()
