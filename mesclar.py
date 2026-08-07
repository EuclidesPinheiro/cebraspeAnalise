"""
Mescla lotes de questões no dataset canônico.

Preserva a ordem do arquivo base e anexa os lotes na ordem informada, para que
o diff continue legível. Aborta se houver id repetido — id duplicado é o sinal
de que o mesmo lote entrou duas vezes, e o dataset não deve absorver isso em
silêncio.

Uso:
    python mesclar.py --base dataset/questoes.jsonl \
        --add dataset/questoes-2024.jsonl dataset/questoes-bacen-2024.jsonl
"""

import argparse
import json
import shutil
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path


def ler(caminho):
    with Path(caminho).open(encoding="utf-8") as f:
        return [json.loads(l) for l in f if l.strip()]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="dataset/questoes.jsonl")
    ap.add_argument("--add", nargs="+", required=True)
    ap.add_argument("--out", default=None, help="padrão: sobrescreve --base")
    ap.add_argument("--sem-backup", action="store_true")
    args = ap.parse_args()

    base = Path(args.base)
    out = Path(args.out) if args.out else base

    questoes = ler(base)
    print(f"base: {len(questoes):5d}  {base}")

    for caminho in args.add:
        lote = ler(caminho)
        questoes.extend(lote)
        print(f"lote: {len(lote):5d}  {caminho}")

    dup = [i for i, n in Counter(q["id"] for q in questoes).items() if n > 1]
    if dup:
        raise SystemExit(
            f"ABORTADO: {len(dup)} id(s) duplicado(s) apos a mesclagem: {dup[:10]}"
        )

    if out.exists() and not args.sem_backup:
        carimbo = datetime.now().strftime("%Y%m%d-%H%M%S")
        bkp = out.with_name(f"{out.stem}.{carimbo}.bak{out.suffix}")
        shutil.copy2(out, bkp)
        print(f"\nbackup: {bkp}")

    with out.open("w", encoding="utf-8") as f:
        for q in questoes:
            f.write(json.dumps(q, ensure_ascii=False) + "\n")

    g = Counter(q["gabarito"] for q in questoes)
    n = len(questoes)
    print(f"\ntotal:  {n}")
    print(f"gabaritos: {g['C']}C / {g['E']}E  ->  {g['C'] / n:.1%} C")
    print("\npor ano:")
    for ano, c in sorted(Counter(q["ano"] for q in questoes).items()):
        print(f"  {ano}: {c}")
    print(f"\n-> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
