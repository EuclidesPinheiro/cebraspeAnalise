"""Relatório agregado sobre dataset/questoes.jsonl (só contadores, sem texto de questão)."""

import argparse
import json
from collections import Counter
from pathlib import Path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("jsonl", nargs="?", default="dataset/questoes.jsonl")
    ap.add_argument("--top", type=int, default=25)
    args = ap.parse_args()

    qs = [json.loads(l) for l in Path(args.jsonl).open(encoding="utf-8")]

    print(f"TOTAL: {len(qs)} questões\n")

    ano = Counter(q["ano"] for q in qs)
    print("por ano:", dict(sorted(ano.items())))
    print("arquivos:", len({q["origem"]["arquivo"] for q in qs}))
    print("gabarito:", dict(Counter(q["gabarito"] for q in qs)))
    com_asset = [q for q in qs if q["assets"]]
    print(f"com assets: {len(com_asset)}  "
          f"(imagens: {sum(len(q['assets']) for q in com_asset)})")
    print(f"conteudo_incompleto: {sum(1 for q in qs if q['conteudo_incompleto'])}")
    print(f"sem comando: {sum(1 for q in qs if not q['comando'])}")

    org = Counter(q["orgao"] for q in qs)
    print(f"\nórgãos distintos: {len(org)}")
    for k, v in org.most_common(15):
        print(f"  {v:5d}  {k}")

    dis = Counter(q["disciplina"] for q in qs)
    print(f"\nDISCIPLINAS ({len(dis)} distintas)")
    for k, v in dis.most_common():
        print(f"  {v:5d}  {k}")

    ass = Counter(a for q in qs for a in q["assuntos"])
    print(f"\nASSUNTOS ({len(ass)} distintos) — top {args.top}")
    for k, v in ass.most_common(args.top):
        print(f"  {v:5d}  {k}")
    print(f"  ... sem assunto: {sum(1 for q in qs if not q['assuntos'])} questões")


if __name__ == "__main__":
    main()
