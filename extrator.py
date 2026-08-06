"""
Extrator de questões Qconcursos (PDF -> JSONL).

Pipeline 100% determinístico. O único OCR do projeto vive em gabarito.py,
restrito ao alfabeto {C, E}.

Uso:
    python extrator.py 2025/1.pdf 2025/4.pdf ...        # arquivos avulsos
    python extrator.py --todos                          # 2025/ + 2026/
    python extrator.py --todos --out dataset/questoes.jsonl
"""

import argparse
import json
import os
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

import pymupdf

import ligaduras
from ligaduras import LigaduraError

# ---------------------------------------------------------------- tesseract
# gabarito.py usa pytesseract; no Windows o binário raramente está no PATH.
def _localizar_tesseract():
    import shutil
    import pytesseract

    if shutil.which("tesseract"):
        return
    for cand in (
        Path(os.environ.get("LOCALAPPDATA", "")) / "Programs/Tesseract-OCR/tesseract.exe",
        Path("C:/Program Files/Tesseract-OCR/tesseract.exe"),
        Path("C:/Program Files (x86)/Tesseract-OCR/tesseract.exe"),
    ):
        if cand.exists():
            pytesseract.pytesseract.tesseract_cmd = str(cand)
            return


# ------------------------------------------------------------------ regexes
RE_HDR = re.compile(r"^(19|20)\d{2}\nCESPE / CEBRASPE\n")
RE_QID = re.compile(r"^(Q\d{6,8})\b")
RE_PROVA = re.compile(r"^CESPE / CEBRASPE - \d{4} - ")
RE_MARCADORES = re.compile(r"^(\s*\d{1,5}:\s*\n?)+$")
RE_JULGUE = re.compile(r"julgu[ea]", re.I)
RE_FIM_SENTENCA = re.compile(r"[.:](?=\s|$)")
RE_SEP_ASSUNTO = re.compile(r"\s+,\s+")

DESCARTE = {"Certo", "Errado", "www.qconcursos.com"}
TOL_PAREAMENTO = 1.5   # pt: y0 da linha 1 da prova == y0 do header
PASSO_CONTINUACAO = 20  # pt: distância vertical máxima entre linhas de um mesmo campo


class ExtracaoError(Exception):
    pass


# ------------------------------------------------------------------- blocos
def _separar_fluxos(blocos):
    """
    Separa o fluxo principal (ordem de leitura) do grupo de metadados,
    que o cairo emite depois. O corte é a primeira queda de y0.
    """
    corte = len(blocos)
    for i in range(1, len(blocos)):
        if blocos[i][1] < blocos[i - 1][1] - 1:
            corte = i
            break
    principal, meta = blocos[:corte], blocos[corte:]
    # checagem de conteúdo: nenhum bloco de metadata pode ter ficado no principal
    for b in principal:
        if RE_QID.match(b[4]) or RE_PROVA.match(b[4]):
            raise ExtracaoError(
                f"corte de fluxos incorreto: bloco de metadata no fluxo principal "
                f"({b[4][:40]!r})"
            )
    return principal, meta


def _parse_metadados(meta):
    """
    Do grupo de metadados do documento inteiro (lista de (pagina, bloco), em
    ordem), devolve [{'id','disciplina','assuntos','prova','pno_prova','y_prova'}].

    O parse é documento-a-documento, não página-a-página: um registro pode
    começar no rodapé de uma página (bloco Q) e terminar no topo da seguinte
    (linha da prova) — caso real quando a questão abre no topo de uma página.
    """
    registros = []
    atual = None
    pendente = None   # fragmento '>' que chegou antes do seu bloco Q
    for pno, b in meta:
        x0, y0, x1, y1, txt, _, _ = b
        linhas = [l for l in txt.strip().split("\n") if l.strip()]
        if not linhas:
            continue
        m = RE_QID.match(txt)
        if not m and linhas[0] == ">" and (atual is None or atual["prova"] is not None):
            # o registro partiu na virada de página: '>' + disciplina ficaram no
            # rodapé da página anterior e o 'Q<id>' abre a página seguinte
            pendente = linhas
            continue
        if m:
            proprias = linhas[1:]
            if pendente and ">" not in proprias:
                proprias = pendente + proprias
            pendente = None
            atual = {
                "id": m.group(1),
                "linhas": proprias,
                "prova": None,
                "pno_prova": None,
                "y_prova": None,
                "_ultimo_y": y0,
                "_pno": pno,
            }
            registros.append(atual)
            continue
        if atual is None:
            continue
        if RE_PROVA.match(txt):
            atual["prova"] = [" ".join(linhas)]
            atual["pno_prova"] = pno
            atual["y_prova"] = y0
            atual["_ultimo_y"] = y0
            atual["_pno"] = pno
            continue
        if atual["prova"] is None:
            # ainda no bloco de disciplina/assuntos (fragmentado)
            atual["linhas"] += linhas
            atual["_ultimo_y"] = y0
            atual["_pno"] = pno
        else:
            # continuação do nome da prova, só se na mesma página e contígua
            if pno == atual["_pno"] and 0 < y0 - atual["_ultimo_y"] <= PASSO_CONTINUACAO:
                atual["prova"].append(" ".join(linhas))
                atual["_ultimo_y"] = y0
            # senão: bloco espúrio (sobrescritos de fórmula) -> descartado

    saida = []
    for r in registros:
        if ">" not in r["linhas"]:
            raise ExtracaoError(
                f"metadata de {r['id']} sem marcador '>': {r['linhas'][:3]}"
            )
        linhas = [l for l in r["linhas"] if l != ">"]
        disciplina = linhas[0] if linhas else ""
        assuntos_txt = " ".join(linhas[1:]).strip()
        assuntos = [a.strip() for a in RE_SEP_ASSUNTO.split(assuntos_txt) if a.strip()]
        saida.append(
            {
                "id": r["id"],
                "disciplina": disciplina,
                "assuntos": assuntos,
                "prova": " ".join(r["prova"] or []),
                "pno_prova": r["pno_prova"],
                "y_prova": r["y_prova"],
            }
        )
    return saida


def _normalizar_prova(s):
    s = re.sub(r"\s+", " ", s).strip()
    s = re.sub(r"\s+\)", ")", s)
    s = re.sub(r"\)\s*-", ") -", s)
    return s


def _partir_prova(prova, orgao):
    """prova -> (cargo, especialidade). Usa o órgão do header como âncora."""
    resto = re.sub(r"^CESPE / CEBRASPE\s*-\s*\d{4}\s*-\s*", "", prova)
    if resto.startswith(orgao):
        resto = resto[len(orgao):]
    resto = re.sub(r"^\s*[-–]\s*", "", resto).strip()
    m = re.split(r"\s*[-–]\s*Especialidade:\s*", resto, maxsplit=1)
    if len(m) == 2:
        return m[0].strip(" -–"), m[1].strip()
    m = re.split(r"\s*Especialidade:\s*", resto, maxsplit=1)
    if len(m) == 2:
        return m[0].strip(" -–"), m[1].strip()
    return resto, None


def _partir_comando_item(blocos):
    """
    Comando e item costumam ser blocos distintos — essa fronteira é mais
    confiável que qualquer heurística de sentença (há comandos que terminam
    sem ponto final). Só quando o PDF funde os dois num único bloco é que
    caímos no corte pela primeira sentença que contém 'julgue/julga'.

    Sem 'julgue' a questão não repete o comando: tudo é item.
    """
    if len(blocos) >= 2 and RE_JULGUE.search(blocos[0]):
        return blocos[0].strip(), "\n".join(blocos[1:]).strip()

    texto = "\n".join(blocos)
    m = RE_JULGUE.search(texto)
    if m:
        fim = RE_FIM_SENTENCA.search(texto, m.end())
        if fim and texto[fim.end():].strip():
            return texto[:fim.end()].strip(), texto[fim.end():].strip()
    return "", texto.strip()


def _limpar(s):
    s = re.sub(r"[ \t]+", " ", s.replace("\n", " "))
    return re.sub(r"\s+", " ", s).strip()


# ------------------------------------------------------------------ extração
def extrair_arquivo(caminho, dir_assets, fn_gabaritos, resolucao):
    """
    Devolve (questoes, avisos) para um PDF.

    fn_gabaritos(n) é chamada só depois de conhecido o número de questões, para
    que a extração do gabarito possa validar a contagem esperada.
    """
    rel = Path(caminho).as_posix()
    avisos = []

    # --- ligaduras: identidade por glifo, resolvida globalmente (ver ligaduras.py)
    doc, fontes = ligaduras.abrir(caminho)
    mapa = ligaduras.mapa_tokens(doc, fontes, resolucao)

    # --- coleta blocos
    principal = []     # [(pno, bloco)]
    brutos_meta = []   # [(pno, bloco)]
    imagens = []       # [(pno, y0, xref)]
    for pno in range(doc.page_count):
        pg = doc[pno]
        blocos = pg.get_text("blocks")
        pri, met = _separar_fluxos(blocos)
        principal += [(pno, b) for b in pri]
        brutos_meta += [(pno, b) for b in met]
        for info in pg.get_image_info(xrefs=True):
            if info["xref"]:            # ignora imagens inline (sem objeto próprio)
                imagens.append((pno, info["bbox"][1], info["xref"]))
    metadados = _parse_metadados(brutos_meta)

    # --- segmenta o fluxo principal por header
    segmentos = []
    atual = None
    for pno, b in principal:
        txt = b[4]
        if RE_HDR.match(txt):
            linhas = [l for l in txt.strip().split("\n") if l.strip()]
            atual = {
                "pno": pno,
                "y0": b[1],
                "ano": int(linhas[0]),
                "banca": linhas[1],
                "orgao": " ".join(linhas[2:]).strip(),
                "conteudo": [],
            }
            segmentos.append(atual)
            continue
        if atual is None:
            continue
        s = txt.strip()
        if s in DESCARTE or RE_MARCADORES.match(txt):
            continue
        atual["conteudo"].append(s)

    if not segmentos:
        raise ExtracaoError(f"{rel}: nenhum header de questão encontrado")

    # --- pareia metadata <-> header pelo y0 da linha 1 da prova (idêntico ao header)
    pendentes = list(metadados)
    for seg in segmentos:
        alvo = None
        for i, r in enumerate(pendentes):
            if r["pno_prova"] == seg["pno"] \
                    and abs(r["y_prova"] - seg["y0"]) <= TOL_PAREAMENTO:
                alvo = i
                break
        if alvo is None:
            raise ExtracaoError(
                f"{rel}: sem metadata pareável para header em "
                f"pág {seg['pno'] + 1} y0={seg['y0']:.1f}"
            )
        seg["meta"] = pendentes.pop(alvo)
    if pendentes:
        raise ExtracaoError(
            f"{rel}: {len(pendentes)} bloco(s) de metadata sem header correspondente"
        )

    # --- atribui imagens ao segmento pela posição geométrica
    pos = [(s["pno"], s["y0"]) for s in segmentos]
    for pno, y0, xref in imagens:
        idx = None
        for i, p in enumerate(pos):
            if p <= (pno, y0):
                idx = i
            else:
                break
        if idx is not None:
            segmentos[idx].setdefault("imgs", []).append(xref)

    # --- invariante questão <-> gabarito
    gabaritos, avs_g = fn_gabaritos(len(segmentos))
    avisos += avs_g
    nums = sorted(gabaritos)
    if len(nums) != len(segmentos):
        raise ExtracaoError(
            f"{rel}: {len(segmentos)} questões x {len(nums)} gabaritos — abortado"
        )

    dir_assets = Path(dir_assets)
    questoes = []
    for i, seg in enumerate(segmentos):
        meta = seg["meta"]
        qid = meta["id"]
        prova = _normalizar_prova(ligaduras.aplicar(meta["prova"], mapa))
        orgao = ligaduras.aplicar(seg["orgao"], mapa).strip()
        cargo, especialidade = _partir_prova(prova, orgao)

        comando, item = _partir_comando_item(
            [ligaduras.aplicar(b, mapa) for b in seg["conteudo"]]
        )

        assets = []
        for n, xref in enumerate(seg.get("imgs", []), start=1):
            dir_assets.mkdir(parents=True, exist_ok=True)
            destino = dir_assets / f"{qid}_{n}.png"
            pix = pymupdf.Pixmap(doc, xref)
            if pix.n - pix.alpha >= 4:          # CMYK -> RGB
                pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
            pix.save(destino)
            assets.append(f"assets/{destino.name}")

        questoes.append(
            {
                "id": qid,
                "ano": seg["ano"],
                "banca": ligaduras.aplicar(seg["banca"], mapa).strip(),
                "orgao": orgao,
                "prova": prova,
                "cargo": cargo,
                "especialidade": especialidade,
                "disciplina": ligaduras.aplicar(meta["disciplina"], mapa).strip(),
                "assuntos": [ligaduras.aplicar(a, mapa) for a in meta["assuntos"]],
                "comando": _limpar(comando),
                "item": _limpar(item),
                "tipo": "CE",
                "gabarito": gabaritos[nums[i]],
                "assets": assets,
                "conteudo_incompleto": bool(assets),
                "origem": {
                    "arquivo": rel,
                    "pagina": seg["pno"] + 1,
                    "indice_no_arquivo": i + 1,
                },
            }
        )
    return questoes, avisos


# ------------------------------------------------------------------ gabarito
def obter_gabaritos(gabarito, caminho, esperado, cache=None):
    """
    gabarito.py é a via primária. Quando ele se recusa, reaproveitamos as suas
    próprias primitivas (_coletar_marcadores / _classificar) para os dois casos
    que ele não cobre no corpus completo:

      - bloco de gabarito partido em duas páginas (nenhuma delas concentra o
        total, e uma delas pode ficar abaixo de MIN_MARCADORES);
      - glifo isolado que o OCR não classifica no recorte padrão.

    Nada de OCR novo é escrito: o retry apenas varia GLIFO_W/DPI do módulo.
    """
    rel = Path(caminho).as_posix()
    if cache is not None and rel in cache:
        salvo = {int(k): v for k, v in cache[rel]["gabaritos"].items()}
        if esperado is None or len(salvo) == esperado:
            return salvo, list(cache[rel]["avisos"])

    try:
        r = gabarito.extrair_gabaritos(str(caminho), esperado), []
        if cache is not None:
            cache[rel] = {"gabaritos": r[0], "avisos": r[1]}
        return r
    except gabarito.GabaritoError as e:
        avisos = [f"{caminho}: gabarito.py recusou ({e}); usando fallback"]

    doc = pymupdf.open(str(caminho))
    marcadores = gabarito._coletar_marcadores(doc)
    if not marcadores:
        raise ExtracaoError(f"{caminho}: nenhum marcador 'N:' encontrado")

    marcadores.sort(key=lambda m: m[1])
    nums = [m[1] for m in marcadores]
    if nums != list(range(nums[0], nums[0] + len(nums))):
        raise ExtracaoError(f"{caminho}: numeração de gabarito não contígua -> {nums}")

    largura, dpi = gabarito.GLIFO_W, gabarito.DPI
    out, ruins = {}, []
    try:
        for pno, num, bbox in marcadores:
            letra = None
            for gabarito.GLIFO_W, gabarito.DPI in ((11, 600), (14, 600), (11, 900), (16, 450)):
                letra = gabarito._classificar(doc[pno], bbox)
                if letra:
                    break
            if letra is None:
                ruins.append(num)
            out[num] = letra
    finally:
        gabarito.GLIFO_W, gabarito.DPI = largura, dpi

    if ruins:
        raise ExtracaoError(f"{caminho}: glifos não classificados nos itens {ruins}")
    if esperado is not None and len(out) != esperado:
        raise ExtracaoError(
            f"{caminho}: esperado {esperado} gabaritos, obtido {len(out)}"
        )
    if cache is not None:
        cache[rel] = {"gabaritos": out, "avisos": avisos}
    return out, avisos


# ---------------------------------------------------------------------- main
def _ordem(p):
    return (p.parent.name, int(re.search(r"(\d+)", p.stem).group()))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pdfs", nargs="*")
    ap.add_argument("--todos", action="store_true")
    ap.add_argument("--out", default="dataset/questoes.jsonl")
    ap.add_argument("--sem-cache", action="store_true",
                    help="ignora o cache de gabaritos e refaz o OCR")
    args = ap.parse_args()

    _localizar_tesseract()
    import gabarito  # importa depois de resolver o binário do tesseract

    if args.todos:
        alvos = sorted(
            [p for d in ("2025", "2026") for p in Path(d).glob("*.pdf")], key=_ordem
        )
    else:
        alvos = sorted([Path(p) for p in args.pdfs], key=_ordem)
    if not alvos:
        ap.error("nenhum PDF informado")

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    dir_assets = out.parent / "assets"

    # ---- passe 1: votação global das ligaduras (sem OCR, só texto)
    print("passe 1/2: identificando ligaduras...", file=sys.stderr)
    votos = defaultdict(lambda: defaultdict(list))
    sem_voto = defaultdict(set)
    for pdf in alvos:
        doc, fontes = ligaduras.abrir(pdf)
        ligaduras.coletar_votos(doc, fontes, votos, sem_voto)
        doc.close()
    resolucao, avisos_lig = ligaduras.resolver(votos, sem_voto)
    (out.parent / "ligaduras.json").write_text(
        json.dumps(resolucao, indent=1, sort_keys=True), encoding="utf-8"
    )
    print(f"  {len(resolucao)} glifos de ligadura resolvidos "
          f"({dict(Counter(resolucao.values()))})", file=sys.stderr)

    vistos = {}
    duplicados = []
    falhas = []
    avisos = list(avisos_lig)
    total_lidas = 0

    # cache do OCR de gabaritos (determinístico) para permitir reprocessar
    # o parsing sem repetir ~2.400 classificações
    arq_cache = out.parent / "gabaritos.json"
    cache = {}
    if arq_cache.exists() and not args.sem_cache:
        cache = json.loads(arq_cache.read_text(encoding="utf-8"))
        print(f"  cache de gabaritos: {len(cache)} arquivos", file=sys.stderr)

    print("passe 2/2: extraindo...", file=sys.stderr)
    with out.open("w", encoding="utf-8") as fh:
        for pdf in alvos:
            rel = pdf.as_posix()
            try:
                questoes, avs = extrair_arquivo(
                    pdf, dir_assets,
                    lambda n, p=pdf: obter_gabaritos(gabarito, p, n, cache),
                    resolucao,
                )
            except (ExtracaoError, LigaduraError, gabarito.GabaritoError) as e:
                falhas.append(f"{rel}: {e}")
                print(f"FALHA  {e}", file=sys.stderr)
                continue
            avisos += avs
            total_lidas += len(questoes)
            for q in questoes:
                if q["id"] in vistos:
                    duplicados.append((q["id"], vistos[q["id"]], rel))
                    continue
                vistos[q["id"]] = rel
                fh.write(json.dumps(q, ensure_ascii=False) + "\n")
            print(f"{rel}: {len(questoes)} questões", file=sys.stderr)

    arq_cache.write_text(json.dumps(cache, indent=1), encoding="utf-8")
    print(
        f"\nlidas={total_lidas}  escritas={len(vistos)}  "
        f"duplicadas={len(duplicados)}  arquivos_com_falha={len(falhas)}",
        file=sys.stderr,
    )
    for a in avisos:
        print(f"AVISO  {a}", file=sys.stderr)
    for qid, orig, dup in duplicados:
        print(f"DUP    {qid}: já extraída de {orig}, repetida em {dup}", file=sys.stderr)
    return 1 if falhas else 0


if __name__ == "__main__":
    sys.exit(main())
