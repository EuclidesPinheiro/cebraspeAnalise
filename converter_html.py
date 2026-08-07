"""
Converte a coleta HTML do Qconcursos (print=true) para o schema do questoes.jsonl.

Diferente do extrator.py, aqui não há PDF: os dados vêm da camada HTML da página
de impressão, já estruturados. Não há ligaduras corrompidas nem gabarito
vetorizado, então nem ligaduras.py nem gabarito.py participam. A separação
comando/item reusa a função do extrator para os registros saírem idênticos aos
que já estão na base.

Uso:
    python converter_html.py C:/Users/elano/Downloads/qconcursos-2024-bruto.json
    python converter_html.py <bruto.json> --out dataset/questoes-2024.jsonl
"""

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

from extrator import _limpar, _normalizar_prova, _partir_comando_item, _partir_prova

# campos que validar.py exige preenchidos
OBRIGATORIOS = ("id", "ano", "orgao", "disciplina", "item", "gabarito")


def converter(bruto):
    """bruto (lista de registros do coletor) -> (completos, incompletos)."""
    completos, incompletos = [], []

    for r in bruto:
        prova = _normalizar_prova(r.get("prova") or "")
        orgao = (r.get("orgao") or "").strip()

        # sem prova não há como derivar cargo/especialidade
        if prova:
            cargo, especialidade = _partir_prova(prova, orgao)
        else:
            cargo, especialidade = None, None

        comando, item = _partir_comando_item(r.get("blocos") or [])

        # As imagens do enunciado não foram baixadas: a URL foi capturada, os
        # bytes não. O conteúdo continua incompleto — só não há asset local.
        imgs = r.get("imgs") or []

        q = {
            "id": r.get("id", ""),
            "ano": r.get("ano") or 0,
            "banca": (r.get("banca") or "").strip(),
            "orgao": orgao,
            "prova": prova,
            "cargo": cargo,
            "especialidade": especialidade,
            "disciplina": (r.get("disciplina") or "").strip(),
            "assuntos": r.get("assuntos") or [],
            "comando": _limpar(comando),
            "item": _limpar(item),
            "tipo": "CE",
            "gabarito": r.get("gabarito"),
            "assets": [],
            "conteudo_incompleto": bool(imgs),
            "origem": {
                "arquivo": f"qconcursos-2024/pagina-{r['pagina']:03d}",
                "pagina": r["pagina"],
                "indice_no_arquivo": r["idx"],
            },
        }

        faltando = [c for c in OBRIGATORIOS if q.get(c) in (None, "", [])]
        (incompletos if faltando else completos).append(q)

    return completos, incompletos


def escrever(caminho, questoes):
    caminho.parent.mkdir(parents=True, exist_ok=True)
    with caminho.open("w", encoding="utf-8") as f:
        for q in questoes:
            f.write(json.dumps(q, ensure_ascii=False) + "\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("bruto")
    ap.add_argument("--out", default="dataset/questoes-2024.jsonl")
    ap.add_argument("--base", default="dataset/questoes.jsonl",
                    help="base existente, só para relatar sobreposição de ids")
    args = ap.parse_args()

    bruto = json.loads(Path(args.bruto).read_text(encoding="utf-8"))
    completos, incompletos = converter(bruto)

    out = Path(args.out)
    escrever(out, completos)
    if incompletos:
        escrever(out.with_name(out.stem + "-sem-metadados.jsonl"), incompletos)

    print(f"lidos={len(bruto)}  completos={len(completos)}  "
          f"incompletos={len(incompletos)}")

    g = Counter(q["gabarito"] for q in completos)
    n = sum(g.values())
    print(f"gabaritos: {g['C']}C / {g['E']}E  ->  {g['C'] / n:.1%} C")
    print(f"sem comando: {sum(1 for q in completos if not q['comando'])}")
    print(f"conteudo_incompleto: {sum(1 for q in completos if q['conteudo_incompleto'])}")

    base = Path(args.base)
    if base.exists():
        ids_base = {json.loads(l)["id"] for l in base.open(encoding="utf-8")}
        novos = {q["id"] for q in completos}
        print(f"base existente: {len(ids_base)}  |  sobreposicao de ids: "
              f"{len(ids_base & novos)}")

    print(f"\n-> {out}")
    if incompletos:
        print(f"-> {out.with_name(out.stem + '-sem-metadados.jsonl')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
