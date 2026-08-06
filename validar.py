"""
Checagens de integridade sobre dataset/questoes.jsonl.

Sai com código != 0 se qualquer checagem FALHA. Checagens marcadas como
REVISÃO apenas listam itens para inspeção manual.

Uso:
    python validar.py [caminho.jsonl] [--esperado N]
"""

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

OBRIGATORIOS = ("id", "ano", "orgao", "disciplina", "item", "gabarito")
SUJEIRA = re.compile(r"[\x01\x02\x03\x04�\xa0]")
ITEM_MIN, ITEM_MAX = 40, 3000
RE_REMISSIVO = re.compile(
    r"(código|codigo|tabela|figura|imagem|quadro|comandos?|programa|script|"
    r"trecho|situação|texto|diagrama|modelo|consulta)[^.]{0,60}\ba seguir\b"
    r"|\ba seguir\b[^.]{0,20}(código|tabela|figura|imagem|quadro)"
    r"|(precedente|anterior|apresentad[oa])s?\b[^.]{0,40}(código|tabela|figura)",
    re.I,
)

# Reexportações parciais conhecidas: faixas globais já cobertas por outros
# arquivos do mesmo ano (verificado pelos marcadores N: do rodapé).
RE_CODIGO_INLINE = re.compile(
    r"[{};]|\b(SELECT|INSERT|CREATE TABLE|FROM|WHERE|import |def |class |"
    r"public |print\(|return |function |var |const |SELECT\b)", re.I
)


def _tem_codigo(item):
    """Heurística: o item já traz o código/consulta na própria camada de texto."""
    return len(RE_CODIGO_INLINE.findall(item)) >= 3


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("jsonl", nargs="?", default="dataset/questoes.jsonl")
    ap.add_argument("--esperado", type=int, default=None,
                    help="total de questões esperado (opcional)")
    args = ap.parse_args()

    qs = [json.loads(l) for l in Path(args.jsonl).open(encoding="utf-8")]
    falhas, revisao = [], []

    def check(ok, msg):
        print(f"[{'OK' if ok else 'FALHA'}] {msg}")
        if not ok:
            falhas.append(msg)

    print(f"registros: {len(qs)}  ({args.jsonl})\n")

    # 1. total
    if args.esperado is not None:
        check(len(qs) == args.esperado,
              f"total == {args.esperado} (obtido {len(qs)})")

    # 2. ids duplicados
    dup = [i for i, n in Counter(q["id"] for q in qs).items() if n > 1]
    check(not dup, f"nenhum id duplicado (achados: {dup[:5]})")

    # 3. campos obrigatórios
    vazios = defaultdict(int)
    for q in qs:
        for c in OBRIGATORIOS:
            if q.get(c) in (None, "", []):
                vazios[c] += 1
    check(not vazios, f"campos obrigatórios preenchidos (vazios: {dict(vazios)})")

    # 4. sujeira de codificação
    sujos = []
    for q in qs:
        for k, v in q.items():
            if isinstance(v, str) and SUJEIRA.search(v):
                sujos.append((q["id"], k))
            elif isinstance(v, list):
                for x in v:
                    if isinstance(x, str) and SUJEIRA.search(x):
                        sujos.append((q["id"], k))
    check(not sujos, f"sem \\x01-\\x04, \\ufffd ou \\xa0 (achados: {sujos[:5]})")

    # 5. tamanho do item -> REVISÃO
    fora = [(q["id"], len(q["item"])) for q in qs
            if not ITEM_MIN <= len(q["item"]) <= ITEM_MAX]
    print(f"[{'OK' if not fora else 'REVISÃO'}] len(item) em "
          f"[{ITEM_MIN},{ITEM_MAX}] — {len(fora)} fora")
    revisao += [f"item fora de faixa: {i} ({n} chars)" for i, n in fora]

    # 6. ids crescentes dentro de cada arquivo -> REVISÃO (muda de órgão quebra)
    por_arq = defaultdict(list)
    for q in qs:
        por_arq[q["origem"]["arquivo"]].append(q["id"])
    desord = [a for a, ids in por_arq.items() if ids != sorted(ids)]
    print(f"[{'OK' if not desord else 'REVISÃO'}] ids crescentes por arquivo — "
          f"{len(desord)} arquivo(s) fora de ordem")
    revisao += [f"ids não crescentes em {a}" for a in desord]

    # 7. distribuição de gabaritos (checagem crítica de desalinhamento)
    g = Counter(q["gabarito"] for q in qs)
    n = sum(g.values())
    pc = g["C"] / n if n else 0
    check(0.40 <= pc <= 0.60,
          f"distribuição de C entre 40%-60% (obtido {pc:.1%}: {g['C']}C/{g['E']}E)")

    # 7b. distribuição por arquivo -> REVISÃO
    porarq_g = defaultdict(Counter)
    for q in qs:
        porarq_g[q["origem"]["arquivo"]][q["gabarito"]] += 1
    extremos = [a for a, c in porarq_g.items()
                if sum(c.values()) >= 20 and not 0.15 <= c["C"] / sum(c.values()) <= 0.85]
    print(f"[{'OK' if not extremos else 'REVISÃO'}] distribuição por arquivo — "
          f"{len(extremos)} arquivo(s) extremo(s)")
    revisao += [f"gabarito muito enviesado em {a}" for a in extremos]

    # 8. remissões a conteúdo externo sem asset.
    # Muitas questões dizem "o código a seguir" e trazem o código na própria
    # camada de texto — só é órfã de fato quem remete e não tem nem asset nem
    # sinal de código embutido.
    orfas = [q["id"] for q in qs
             if RE_REMISSIVO.search(q["item"]) and not q["assets"]
             and not q["conteudo_incompleto"] and not _tem_codigo(q["item"])]
    print(f"[{'OK' if not orfas else 'REVISÃO'}] remissões a código/tabela com "
          f"asset — {len(orfas)} sem asset")
    revisao += [f"remissão sem asset: {i}" for i in orfas]

    # ------------------------------------------------------------- resumo
    print(f"\n{'-' * 60}")
    print(f"FALHAS: {len(falhas)}   REVISÃO MANUAL: {len(revisao)}")
    for r in revisao[:40]:
        print(f"  . {r}")
    if len(revisao) > 40:
        print(f"  . (+{len(revisao) - 40} outros)")

    if revisao:
        destino = Path(args.jsonl).with_name("revisao_manual.txt")
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text("\n".join(revisao), encoding="utf-8")
        print(f"\nlista de revisão manual -> {destino}")
    return 1 if falhas else 0


if __name__ == "__main__":
    sys.exit(main())
