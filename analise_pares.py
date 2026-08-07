"""
Pares C/E quase idênticos — o léxico da falsificação.

Procura itens com texto muito parecido mas GABARITO OPOSTO. O diff entre os
dois mostra literalmente o que a banca trocou para transformar uma afirmação
verdadeira em falsa.

Filtro que elimina o falso positivo conhecido: exige que o diff seja pequeno
MAS NÃO VAZIO. Itens que remetem a conteúdo ausente ("o código precedente")
têm texto idêntico e diff zero — foi o que criou o falso quinteto de Java na
análise de reciclagem. Exigir ao menos uma palavra trocada os descarta.

Saídas:
    dataset/analise-pares.json   estruturado
    dataset/pares-c-e.txt        legível, para estudar

Uso:
    python analise_pares.py [--limiar 0.80] [--max-diff 10]
"""

import argparse
import difflib
import json
import math
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path

ENTRADA = Path("dataset/questoes.jsonl")
SAIDA_JSON = Path("dataset/analise-pares.json")
SAIDA_TXT = Path("dataset/pares-c-e.txt")

STOP = set("""a o as os um uma de do da dos das em no na nos nas por para com sem
sob sobre entre ate apos e ou mas que se como quando onde qual quais ser sao foi
era esta estao tem ha seu sua seus suas ao aos pelo pela pelos pelas""".split())


def _sa(s):
    return "".join(c for c in unicodedata.normalize("NFD", s)
                   if unicodedata.category(c) != "Mn")


def toks(s):
    return [w for w in re.findall(r"[a-z0-9]{3,}", _sa(s.lower())) if w not in STOP]


def palavras(s):
    """Tokenização para o diff: preserva a grafia original."""
    return re.findall(r"\w+|[^\w\s]", s, re.UNICODE)


def achar_pares(qs, limiar, max_diff):
    docs = [toks(q["item"]) for q in qs]
    N = len(docs)
    df = Counter()
    for d in docs:
        df.update(set(d))
    idf = {t: math.log(N / (1 + n)) for t, n in df.items()}

    vecs = []
    for d in docs:
        tf = Counter(d)
        v = {t: (1 + math.log(c)) * idf[t] for t, c in tf.items()}
        nrm = math.sqrt(sum(x * x for x in v.values())) or 1.0
        vecs.append({t: x / nrm for t, x in v.items()})

    inv = defaultdict(list)
    for i, d in enumerate(docs):
        for t in set(d):
            if 2 <= df[t] <= 80:
                inv[t].append(i)

    comp = Counter()
    for ids in inv.values():
        if len(ids) > 80:
            continue
        for a, b in combinations(sorted(ids), 2):
            comp[(a, b)] += 1

    pares = []
    for (a, b), n in comp.items():
        if n < 4:
            continue
        if qs[a]["gabarito"] == qs[b]["gabarito"]:
            continue                      # queremos gabaritos OPOSTOS
        va, vb = vecs[a], vecs[b]
        if len(va) > len(vb):
            va, vb = vb, va
        sim = sum(x * vb.get(t, 0.0) for t, x in va.items())
        if sim < limiar:
            continue
        # orienta: certo -> errado
        i_c, i_e = (a, b) if qs[a]["gabarito"] == "C" else (b, a)
        pc, pe = palavras(qs[i_c]["item"]), palavras(qs[i_e]["item"])
        sm = difflib.SequenceMatcher(None, pc, pe, autojunk=False)
        ops = [o for o in sm.get_opcodes() if o[0] != "equal"]
        mudadas = sum(max(o[2] - o[1], o[4] - o[3]) for o in ops)
        if not (1 <= mudadas <= max_diff):
            continue                      # diff vazio = remissao a conteudo ausente
        trocas = []
        for tag, i1, i2, j1, j2 in ops:
            de, para = " ".join(pc[i1:i2]), " ".join(pe[j1:j2])
            trocas.append({"tipo": tag, "certo": de, "errado": para})
        pares.append({
            "sim": round(sim, 3), "n_palavras_mudadas": mudadas,
            "id_certo": qs[i_c]["id"], "id_errado": qs[i_e]["id"],
            "disciplina": qs[i_c]["disciplina"],
            "orgaos": sorted({qs[i_c]["orgao"], qs[i_e]["orgao"]} - {""}),
            "anos": sorted({qs[i_c]["ano"], qs[i_e]["ano"]}),
            "texto_certo": qs[i_c]["item"], "texto_errado": qs[i_e]["item"],
            "trocas": trocas,
        })
    pares.sort(key=lambda p: (p["n_palavras_mudadas"], -p["sim"]))
    return pares


def marcar(txt_c, txt_e):
    """Devolve as duas frases com as diferenças entre colchetes."""
    pc, pe = palavras(txt_c), palavras(txt_e)
    sm = difflib.SequenceMatcher(None, pc, pe, autojunk=False)
    out_c, out_e = [], []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            out_c += pc[i1:i2]
            out_e += pe[j1:j2]
        else:
            if i2 > i1:
                out_c.append("[[" + " ".join(pc[i1:i2]) + "]]")
            if j2 > j1:
                out_e.append("[[" + " ".join(pe[j1:j2]) + "]]")
    junta = lambda ws: re.sub(r"\s+([,.;:)])", r"\1", " ".join(ws))
    return junta(out_c), junta(out_e)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limiar", type=float, default=0.80)
    ap.add_argument("--max-diff", type=int, default=10)
    args = ap.parse_args()

    qs = [json.loads(l) for l in ENTRADA.open(encoding="utf-8")]
    pares = achar_pares(qs, args.limiar, args.max_diff)
    print(f"{len(qs)} questoes | limiar {args.limiar} | diff ate {args.max_diff} palavras")
    print(f"pares C/E encontrados: {len(pares)}\n")

    if not pares:
        print("nenhum par — tente baixar o limiar")
        return 0

    print("por disciplina:")
    for d, c in Counter(p["disciplina"] for p in pares).most_common():
        print(f"  {c:3d}  {d}")

    print(f"\ndistribuicao do tamanho do diff:")
    for n, c in sorted(Counter(p["n_palavras_mudadas"] for p in pares).items()):
        print(f"  {n:2d} palavra(s): {c}")

    # -------- léxico agregado: o que vira o que
    lex = Counter()
    for p in pares:
        for t in p["trocas"]:
            if t["tipo"] != "replace":
                continue
            de, para = t["certo"].lower().strip(), t["errado"].lower().strip()
            if de and para and len(de) < 40 and len(para) < 40:
                lex[(de, para)] += 1
    print("\n" + "=" * 74)
    print("LEXICO DA FALSIFICACAO — o que a banca troca (certo -> errado)")
    print("=" * 74)
    for (de, para), c in lex.most_common(25):
        print(f"  {c}x   {de!r:32s} -> {para!r}")

    # -------- palavras que APARECEM no errado e somem no certo
    add, rem = Counter(), Counter()
    for p in pares:
        for t in p["trocas"]:
            for w in re.findall(r"\w+", t["errado"].lower()):
                if w not in STOP and len(w) > 2:
                    add[w] += 1
            for w in re.findall(r"\w+", t["certo"].lower()):
                if w not in STOP and len(w) > 2:
                    rem[w] += 1
    print("\n  palavras que ENTRAM na versao errada:")
    for w, c in add.most_common(15):
        print(f"    {c:3d}x  {w}")
    print("\n  palavras que SAEM da versao certa:")
    for w, c in rem.most_common(15):
        print(f"    {c:3d}x  {w}")

    # -------- arquivo legível
    linhas = ["PARES CERTO/ERRADO QUASE IDENTICOS",
              f"gerado de {ENTRADA} | limiar {args.limiar} | "
              f"diff <= {args.max_diff} palavras", "",
              "As diferencas entre as duas versoes estao entre [[colchetes]].", ""]
    for i, p in enumerate(pares, 1):
        mc, me = marcar(p["texto_certo"], p["texto_errado"])
        linhas += ["=" * 78,
                   f"{i}. {p['disciplina']} | sim={p['sim']} | "
                   f"{p['n_palavras_mudadas']} palavra(s) | {', '.join(p['orgaos'])} "
                   f"| {'/'.join(str(a) for a in p['anos'])}",
                   "",
                   f"  CERTO  ({p['id_certo']}):", f"    {mc}", "",
                   f"  ERRADO ({p['id_errado']}):", f"    {me}", ""]
    SAIDA_TXT.write_text("\n".join(linhas), encoding="utf-8")

    SAIDA_JSON.write_text(json.dumps({
        "limiar": args.limiar, "max_diff": args.max_diff,
        "total": len(pares), "pares": pares,
        "lexico": [{"certo": d, "errado": p, "n": c} for (d, p), c in lex.most_common(60)],
        "entram_no_errado": add.most_common(40),
        "saem_do_certo": rem.most_common(40),
    }, ensure_ascii=False), encoding="utf-8")
    print(f"\n-> {SAIDA_JSON}")
    print(f"-> {SAIDA_TXT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
