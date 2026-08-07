"""
Converte a prova de Conhecimentos Específicos do BACEN 2024 (itens 51-120) para
o schema do questoes.jsonl.

Origem: topicos/BACEN_ESPECIFICA.txt — transcrição por OCR do PDF da Cebraspe.
A camada de texto do PDF é inútil: fontes Type0/Identity-H sem ToUnicode, com
os glifos mapeados na Área de Uso Privado (, , ...) e sem nome de
glifo nem codepoint válido. Não há como recuperar sem OCR.

Duas coisas que a fonte NÃO tem e que ficam nulas:
  - id do Qconcursos  -> sintetizado como BACEN2024-0NN (NN = nº na prova)
  - gabarito          -> None (a Cebraspe publica em arquivo separado)

Por causa do gabarito nulo estes registros NÃO passam no validar.py e por isso
vão para arquivo próprio, fora do questoes-2024.jsonl.

Uso:
    python converter_bacen.py
    python converter_bacen.py --out dataset/questoes-bacen-2024.jsonl
"""

import argparse
import csv
import json
import re
import sys
from collections import Counter
from pathlib import Path

from extrator import _limpar

FONTE = Path("topicos/BACEN_ESPECIFICA.txt")
GABARITO = Path("topicos/gabarito_bcb2024_ti.csv")

# Faixas conferidas contra a nota "Banco Central - Pré-estudo": a contagem de
# itens de cada bloco bate exatamente com o peso declarado no edital.
BLOCOS = [
    (51, 64, "Ciência de Dados"),          # edital: CIÊNCIA DE DADOS (14)
    (65, 71, "Segurança da Informação"),   # edital: SEGURANÇA DA INFORMAÇÃO (7)
    (72, 95, "Engenharia de Software"),    # edital: ENGENHARIA DE SOFTWARE (24)
    (96, 112, "Infraestrutura em TI"),     # edital: INFRAESTRUTURA EM TI (17)
    (113, 116, "Banco de Dados"),          # edital: BANCOS DE DADOS (4)
    (117, 120, "Gestão em TI"),            # edital: GESTÃO EM TI (4)
]

# Disciplina no vocabulário do Qconcursos.
#
# Três blocos do edital não existem como disciplina na taxonomia do Qconcursos
# (Ciência de Dados, Infraestrutura em TI, Gestão em TI). O destino de cada item
# foi decidido empiricamente, medindo onde o próprio Qconcursos coloca o mesmo
# tema no acervo de 4.480 questões:
#
#     IA / ML / MLOps ........... Engenharia de Software    (205/205)
#     Scrum / Kanban / ágil ..... Engenharia de Software    (110/117)
#     contêiner / IaC ........... Engenharia de Software    (32/56, 13/18)
#     ITIL ...................... Governança de TI          (123/130)
#     protocolos / SO / nuvem ... Redes de Computadores     (29/41, 29/103)
#     alta disponibilidade ...... Segurança da Informação   (20/20)
#
# Por isso o bloco INFRAESTRUTURA EM TI se divide em três disciplinas: o
# Qconcursos não tem um balde único para infraestrutura.
DISCIPLINA = {
    **{n: "Engenharia de Software" for n in range(51, 65)},   # Ciência de Dados
    **{n: "Segurança da Informação" for n in range(65, 72)},
    **{n: "Engenharia de Software" for n in range(72, 96)},
    **{n: "Engenharia de Software" for n in (96, 97, 98, 99)},      # contêiner/IaC
    **{n: "Redes de Computadores" for n in (100, 101, 102, 103, 104,
                                            105, 106, 109, 110, 111, 112)},
    **{n: "Segurança da Informação" for n in (107, 108)},           # disponibilidade
    **{n: "Banco de Dados" for n in range(113, 117)},
    **{n: "Engenharia de Software" for n in (117, 118)},            # Scrum/Kanban
    **{n: "Governança de TI" for n in (119, 120)},                  # gov. dados/ITIL
}

RE_ITEM = re.compile(r"^(\d{2,3})\.\s+(.*)$")
RE_RUIDO = re.compile(r"^(={3,}|-{3,}|S ESPECIFICOS|===\s*[A-ZÇÃÉÍ ]+\s*===)", re.I)

PROVA = "CESPE / CEBRASPE - 2024 - BACEN - Especialidade: Tecnologia da Informação"


def _bloco_edital(n):
    """Bloco do edital a que o item pertence — usado só no relatório."""
    for ini, fim, nome in BLOCOS:
        if ini <= n <= fim:
            return nome
    raise ValueError(f"item {n} fora das faixas conhecidas")


def _disciplina(n):
    try:
        return DISCIPLINA[n]
    except KeyError:
        raise ValueError(f"item {n} sem disciplina mapeada")


RE_JULGUE = re.compile(r"julgu[ea]", re.I)


def _separar_comando_no_fim(item_buf):
    """
    Devolve (item, comando_do_proximo_grupo).

    Tudo que vem depois de um item numerado é, a princípio, continuação dele —
    itens 94 e 95 terminam com 'Ao ser executado...' e um bloco de resultado.
    Só o último parágrafo é promovido a comando do próximo grupo, e apenas se
    contiver 'julgue': é isso que distingue um enunciado de comando de uma
    continuação de item. Nenhum item da prova contém a palavra.
    """
    texto = "\n".join(item_buf).strip()
    paragrafos = re.split(r"\n\s*\n", texto)
    if len(paragrafos) >= 2 and RE_JULGUE.search(paragrafos[-1]) \
            and "```" not in paragrafos[-1]:
        return "\n\n".join(paragrafos[:-1]).strip(), paragrafos[-1].strip()
    return texto, None


def parsear(texto):
    """Devolve [(numero, comando, item_bruto)] preservando blocos de código."""
    linhas = texto.split("\n")

    # descarta o cabeçalho/nota de procedência até a régua de '='
    try:
        inicio = next(i for i, l in enumerate(linhas) if l.startswith("=" * 10)) + 1
    except StopIteration:
        inicio = 0
    linhas = linhas[inicio:]

    registros = []
    comando_buf, item_buf, num = [], [], None
    em_codigo = False

    def fechar():
        nonlocal comando_buf
        if num is None:
            return
        item, novo_comando = _separar_comando_no_fim(item_buf)
        registros.append((num, "\n".join(comando_buf).strip(), item))
        if novo_comando:
            comando_buf = [novo_comando]

    for linha in linhas:
        if linha.strip().startswith("```"):
            em_codigo = not em_codigo
            (item_buf if num is not None else comando_buf).append(linha)
            continue

        if em_codigo:
            (item_buf if num is not None else comando_buf).append(linha)
            continue

        m = RE_ITEM.match(linha.strip())
        if m:
            fechar()
            num = int(m.group(1))
            item_buf = [m.group(2)]
            continue

        if RE_RUIDO.match(linha.strip()):
            continue

        if num is None:
            comando_buf.append(linha)
        else:
            item_buf.append(linha)

    fechar()
    return registros


def carregar_gabarito(caminho):
    """CSV item,gabarito -> ({n: 'C'|'E'}, {n anulados}). ANULADO não entra no mapa."""
    gabs, anulados = {}, set()
    with caminho.open(encoding="utf-8-sig", newline="") as f:
        for linha in csv.DictReader(f):
            if not (linha.get("item") or "").strip():
                continue
            n = int(linha["item"])
            v = (linha.get("gabarito") or "").strip().upper()
            if v == "ANULADO":
                anulados.add(n)
            elif v in ("C", "E"):
                gabs[n] = v
            else:
                raise ValueError(f"gabarito nao reconhecido no item {n}: {v!r}")
    return gabs, anulados


def montar(registros, gabs, anulados):
    questoes = []
    for n, comando, item in sorted(registros):
        if n in anulados:
            continue
        questoes.append({
            "id": f"BACEN2024-{n:03d}",
            "ano": 2024,
            "banca": "CESPE / CEBRASPE",
            "orgao": "BACEN",
            "prova": PROVA,
            "cargo": None,                     # não consta na fonte
            "especialidade": "Tecnologia da Informação",
            "disciplina": _disciplina(n),
            "assuntos": [],                    # a fonte não traz taxonomia
            "comando": _limpar(comando),
            # o item preserva quebras: há blocos de código em 87, 94, 95 e 96
            "item": item.strip(),
            "tipo": "CE",
            "gabarito": gabs[n],
            "assets": [],
            "conteudo_incompleto": False,
            "origem": {
                "arquivo": "topicos/BACEN_ESPECIFICA.pdf",
                "pagina": None,
                "indice_no_arquivo": n,
            },
        })
    return questoes


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="dataset/questoes-bacen-2024.jsonl")
    ap.add_argument("--gabarito", default=str(GABARITO))
    args = ap.parse_args()

    registros = parsear(FONTE.read_text(encoding="utf-8"))
    gabs, anulados = carregar_gabarito(Path(args.gabarito))

    extraidos = {n for n, _, _ in registros}
    sem_gabarito = sorted(extraidos - set(gabs) - anulados)
    if sem_gabarito:
        raise SystemExit(f"ERRO: itens sem gabarito no CSV: {sem_gabarito}")

    questoes = montar(registros, gabs, anulados)

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8") as f:
        for q in questoes:
            f.write(json.dumps(q, ensure_ascii=False) + "\n")

    nums = [int(q["id"].split("-")[1]) for q in questoes]
    g = Counter(q["gabarito"] for q in questoes)
    print(f"itens na prova: {len(registros)}   anulados: {len(anulados)} "
          f"{sorted(anulados)}   mantidos: {len(questoes)}")
    print(f"faixa: {min(nums)}-{max(nums)}")
    print(f"gabaritos: {g['C']}C / {g['E']}E  ->  {g['C'] / len(questoes):.1%} C")
    print(f"sem comando: {sum(1 for q in questoes if not q['comando'])}")
    print(f"com bloco de codigo: {sum(1 for q in questoes if '```' in q['item'])}")
    print("\npor bloco do edital:")
    for ini, fim, nome in BLOCOS:
        n = sum(1 for q in questoes
                if ini <= int(q["id"].split("-")[1]) <= fim)
        anul = len([a for a in anulados if ini <= a <= fim])
        print(f"  {n:3d}  {nome}  (itens {ini}-{fim}: {fim - ini + 1} - {anul} anulados)")

    print("\npor disciplina (vocabulario Qconcursos):")
    for d, c in Counter(q["disciplina"] for q in questoes).most_common():
        print(f"  {c:3d}  {d}")
    print(f"\n-> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
