"""Mineracao sistematica de n-gramas preditivos do gabarito.

Generaliza a busca manual por marcadores: em vez de 11 palavras escolhidas a
dedo, testa TODO n-grama frequente do treino, corrige por Bonferroni sobre o
numero real de testes e verifica os sobreviventes em 2026 (held-out).

Objetivo NAO e maximizar AUC -- o teto ja e conhecido (0,578). E encontrar
regras de alta precisao e baixa cobertura, uteis em prova.
"""

import importlib.util
import re
from collections import Counter, defaultdict

_spec = importlib.util.spec_from_file_location("ar", "analise_restritivos.py")
ar = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ar)

MIN_FREQ_TREINO = 25   # abaixo disso a estimativa e ruido
MIN_FREQ_TESTE = 5     # para o item entrar na verificacao de 2026


def ngramas(norm, n):
    toks = re.findall(r"[a-z0-9]+", norm)
    if n == 1:
        return set(toks)
    return {" ".join(toks[i:i + n]) for i in range(len(toks) - n + 1)}


def indexar(regs, ns=(1, 2)):
    idx = defaultdict(list)
    for r in regs:
        for n in ns:
            for g in ngramas(r["norm"], n):
                idx[g].append(r)
    return idx


def taxa(grupo):
    x = sum(1 for r in grupo if r["gab"] == "E")
    return x, len(grupo), (x / len(grupo) if grupo else float("nan"))


def main():
    regs = ar.carregar(True)
    tr = [r for r in regs if r["ano"] in (2024, 2025)]
    te = [r for r in regs if r["ano"] == 2026]

    idx_tr = indexar(tr)
    candidatos = {g: v for g, v in idx_tr.items() if len(v) >= MIN_FREQ_TREINO}
    n_testes = len(candidatos)
    alfa = 0.05 / n_testes

    print(f"treino n={len(tr)}  teste n={len(te)}")
    print(f"n-gramas testados (freq >= {MIN_FREQ_TREINO}): {n_testes}")
    print(f"Bonferroni: alfa = 0,05/{n_testes} = {alfa:.2e}\n")

    achados = []
    for g, grupo in candidatos.items():
        resto = [r for r in tr if r not in grupo] if False else None
        x1, n1, p1 = taxa(grupo)
        # complemento por diferenca, sem varrer a lista toda
        xt = sum(1 for r in tr if r["gab"] == "E")
        x2, n2 = xt - x1, len(tr) - n1
        z, pv, dif = ar.z_duas_proporcoes(x1, n1, x2, n2)
        if pv < alfa:
            achados.append((g, n1, p1, dif, z, pv))

    print(f"sobreviveram a Bonferroni no treino: {len(achados)}")
    if not achados:
        print("\n>>> NENHUM n-grama isolado sobrevive a correcao. "
              "O 'exclusivamente' foi encontrado sem correcao pelo vocabulario inteiro.\n")

    # relaxado: significativo bruto + efeito grande, para ver o que existe
    brutos = []
    xt = sum(1 for r in tr if r["gab"] == "E")
    for g, grupo in candidatos.items():
        x1, n1, p1 = taxa(grupo)
        x2, n2 = xt - x1, len(tr) - n1
        z, pv, dif = ar.z_duas_proporcoes(x1, n1, x2, n2)
        if pv < 0.05 and abs(dif) >= 0.15:
            brutos.append((g, n1, p1, dif, z, pv))
    brutos.sort(key=lambda t: -abs(t[3]))

    print(f"\n{'='*78}")
    print(f"CANDIDATOS no treino (p<0,05 bruto e |dif|>=15 p.p.): {len(brutos)}")
    print(f"{'='*78}")
    print(f"  {'n-grama':<26}{'n_tr':>5}{'E%_tr':>8}{'dif':>8}{'p_tr':>10}"
          f"{'n_26':>6}{'E%_26':>8}  replica?")

    idx_te = indexar(te)
    sobreviventes = []
    for g, n1, p1, dif, z, pv in brutos:
        grupo_te = idx_te.get(g, [])
        x3, n3, p3 = taxa(grupo_te)
        if n3 >= MIN_FREQ_TESTE:
            mesma_direcao = (p3 - 0.5) * (p1 - 0.5) > 0
            forte = abs(p3 - 0.5) >= 0.15
            rep = "SIM" if (mesma_direcao and forte) else ("direcao" if mesma_direcao else "NAO")
            if rep == "SIM":
                sobreviventes.append((g, n1, p1, n3, p3))
            p3s = f"{p3:>8.1%}"
        else:
            rep = f"n<{MIN_FREQ_TESTE}"
            p3s = f"{'-':>8}"
        print(f"  {g:<26}{n1:>5}{p1:>8.1%}{dif:>+8.1%}{pv:>10.5f}{n3:>6}{p3s}  {rep}")

    print(f"\n{'='*78}")
    print("REGRAS QUE REPLICAM EM 2026 (mesma direcao e >=65% ou <=35%)")
    print(f"{'='*78}")
    if not sobreviventes:
        print("  nenhuma")
    for g, n1, p1, n3, p3 in sobreviventes:
        lado = "ERRADO" if p1 > 0.5 else "CERTO"
        cob = n3 / len(te)
        print(f"  '{g}' -> {lado:<6} | treino {p1:.1%} (n={n1}) | 2026 {p3:.1%} (n={n3}) "
              f"| cobertura 2026 {cob:.1%}")

    # --- hipoteses estruturais ainda nao testadas -------------------------
    print(f"\n\n{'='*78}")
    print("HIPOTESES ESTRUTURAIS (nao sao n-gramas)")
    print(f"{'='*78}")

    testes = {
        "negacao ('nao' isolado)": lambda r: re.search(r"\bnao\b", r["norm"]),
        "totalizador (todo/todos/qualquer/nenhum)":
            lambda r: re.search(r"\b(todo|toda|todos|todas|qualquer|nenhum|nenhuma)\b", r["norm"]),
        "conectivo causal (pois/porque/ja que/uma vez que)":
            lambda r: re.search(r"\b(pois|porque|ja que|uma vez que|visto que|dado que)\b", r["norm"]),
        "hedge (pode/podem/geralmente/normalmente/tipicamente)":
            lambda r: re.search(r"\b(pode|podem|geralmente|normalmente|tipicamente|em geral)\b", r["norm"]),
        "condicional (se/caso/desde que)":
            lambda r: re.search(r"\b(se|caso|desde que)\b", r["norm"]),
        "'deve' / 'devem'": lambda r: re.search(r"\b(deve|devem)\b", r["norm"]),
        "'permite' / 'possibilita'": lambda r: re.search(r"\b(permite|permitem|possibilita)\b", r["norm"]),
    }
    print(f"  {'hipotese':<52}{'n_tr':>6}{'E%_tr':>8}{'p_tr':>9}{'n_26':>6}{'E%_26':>8}{'p_26':>9}")
    n_hip = len(testes)
    for nome, f in testes.items():
        linha = f"  {nome:<52}"
        for base in (tr, te):
            g = [r for r in base if f(r)]
            c = [r for r in base if not f(r)]
            x1, n1, p1 = taxa(g)
            x2, n2, _ = taxa(c)
            z, pv, d = ar.z_duas_proporcoes(x1, n1, x2, n2)
            linha += f"{n1:>6}{p1:>8.1%}{pv:>9.4f}"
        print(linha)
    print(f"\n  (Bonferroni para esse bloco: alfa = 0,05/{n_hip} = {0.05/n_hip:.4f})")

    # --- 'exclusivamente' e artefato de disciplina? -----------------------
    print(f"\n\n{'='*78}")
    print("CHECAGEM: 'exclusivamente' esta concentrado em alguma disciplina?")
    print(f"{'='*78}")
    import json
    disc = {}
    with open(ar.ARQ, encoding="utf-8") as f:
        for l in f:
            d = json.loads(l)
            disc[d["id"]] = d.get("disciplina", "?")
    alvo = [r for r in tr + te if "exclusivamente" in r["hits"]]
    cont = Counter(disc.get(r["id"], "?") for r in alvo)
    print(f"  total de itens com 'exclusivamente': {len(alvo)}")
    for d, n in cont.most_common():
        g = [r for r in alvo if disc.get(r["id"]) == d]
        x, nn, p = taxa(g)
        print(f"    {d:<40} n={nn:>3}  E={p:.0%}")


if __name__ == "__main__":
    main()
