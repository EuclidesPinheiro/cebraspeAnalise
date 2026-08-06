"""
Resolução de ligaduras corrompidas na exportação Firefox/cairo.

As ligaduras (fi, fl, ff, ffi) foram emitidas por fontes Type0/Identity-H sem
ToUnicode útil; o texto extraído traz os códigos 0x01..0x04 no lugar.

O mapa NÃO é global nem por documento: o cairo gera VÁRIOS subsets da mesma
fonte no mesmo PDF (f-0-0, f-1-0, f-2-1, ...), cada um com ordenação de glifos
própria. Num mesmo arquivo, 0x01 pode ser 'fi' num subset e 'fl' noutro.

Identidade correta do glifo = hash do seu contorno na tabela `glyf` do subset
embutido. O mesmo contorno tem o mesmo hash em qualquer subset e em qualquer
arquivo do corpus, então basta ancorar cada hash uma vez, globalmente.

Fluxo:
    1. abrir(pdf)          -> doc com as fontes renomeadas para 'F<xref>',
                              e {nome_fonte: {codigo: hash_do_glifo}}
    2. coletar_votos(...)  -> acumula votos hash -> 'fi'/'fl'/... por léxico
    3. resolver(votos)     -> {hash: ligadura}
    4. blocos(page, ...)   -> blocos de texto já com as ligaduras resolvidas
"""

import hashlib
import re
import struct
from collections import defaultdict

import pymupdf

CODIGOS = range(1, 5)
RE_CODIGO = re.compile("[\x01-\x04]")
RE_TOKEN = re.compile(r"\S*[\x01-\x04]\S*")
SHA1_VAZIO = hashlib.sha1(b"").hexdigest()[:12]

# Tokens cuja ligadura não é fi nem fl (poucos; servem de âncora de voto).
EXCECOES = {
    "bu@er": "ff", "bu@ers": "ff", "kerckho@s": "ff", "di@erent": "ff",
    "di@e-hellman": "ffi", "o@ce": "ffi", "sni@ng": "ffi",
}

# Fragmentos que só aparecem se a substituição estiver correta.
CHAVES = {
    "fl": (
        "fluxo", "flex", "float", "flow", "flash", "flood", "florest",
        "flutuan", "fluenc", "fluênc", "flete", "fletid", "fletem", "flitam",
        "flito", "flitant", "flake", "flyway", "flatten", "flag", "flamm",
        "flip", "flush",
    ),
    "fi": (
        "fica", "fico", "ficaç", "ficad", "ficar", "ficam", "ficand", "ficou",
        "ficá", "ficaz", "ficient", "ficiên", "ficienc", "fication", "fina",
        "final", "finai", "finan", "finit", "fine", "fini", "firewall",
        "firma", "firmware", "first", "fiscal", "filho", "filtr", "fila",
        # "fio" ficou de fora de propósito: casa dentro de 'overfiow'/'workfiow'
        # e tornava ambíguo o voto dos glifos que são, na verdade, 'fl'.
        "filia", "file", "fixa", "fixo", "fibra", "fim", "fins",
        "fitting", "fisic", "físic", "fissio", "fismo", "fidedign", "fideli",
        "fiabil", "fiança", "fiável", "fiáveis", "fiada", "figura", "fique",
        "fish", "perfil", "fidenc", "fidênc", "firmad", "firmar", "firmaç",
        "fiel", "fiar", "grafia", "grafic", "gráfic", "ficia", "ficiá",
    ),
}


class LigaduraError(Exception):
    pass


# ------------------------------------------------------- TrueType (subsets)
def _tabelas(buf):
    n = struct.unpack(">H", buf[4:6])[0]
    t = {}
    for i in range(n):
        off = 12 + 16 * i
        tag = buf[off:off + 4].decode("latin1")
        o, l = struct.unpack(">II", buf[off + 8:off + 16])
        t[tag] = (o, l)
    return t


def _cmap(buf, t):
    """Mapa codigo -> gid, unindo as subtabelas (0xF0xx normalizado)."""
    o, _ = t["cmap"]
    ntab = struct.unpack(">H", buf[o + 2:o + 4])[0]
    fora = {}
    for i in range(ntab):
        _, _, off = struct.unpack(">HHI", buf[o + 4 + 8 * i:o + 12 + 8 * i])
        so = o + off
        fmt = struct.unpack(">H", buf[so:so + 2])[0]
        if fmt == 0:
            for c in CODIGOS:
                fora.setdefault(c, buf[so + 6 + c])
        elif fmt == 4:
            segx2 = struct.unpack(">H", buf[so + 6:so + 8])[0]
            seg = segx2 // 2
            end = struct.unpack(f">{seg}H", buf[so + 14:so + 14 + segx2])
            sta = struct.unpack(f">{seg}H", buf[so + 16 + segx2:so + 16 + 2 * segx2])
            dlt = struct.unpack(f">{seg}h", buf[so + 16 + 2 * segx2:so + 16 + 3 * segx2])
            rob = so + 16 + 3 * segx2
            ro = struct.unpack(f">{seg}H", buf[rob:rob + segx2])
            for i2 in range(seg):
                for c in CODIGOS:
                    for cc in (c, 0xF000 + c):
                        if not sta[i2] <= cc <= end[i2]:
                            continue
                        if ro[i2] == 0:
                            g = (cc + dlt[i2]) & 0xFFFF
                        else:
                            gp = rob + 2 * i2 + ro[i2] + 2 * (cc - sta[i2])
                            if gp + 2 > len(buf):
                                continue
                            g = struct.unpack(">H", buf[gp:gp + 2])[0]
                            if g:
                                g = (g + dlt[i2]) & 0xFFFF
                        if g:
                            fora.setdefault(c, g)
        elif fmt == 6:
            first, cnt = struct.unpack(">HH", buf[so + 6:so + 10])
            gg = struct.unpack(f">{cnt}H", buf[so + 10:so + 10 + 2 * cnt])
            for k, g in enumerate(gg):
                if first + k in CODIGOS:
                    fora.setdefault(first + k, g)
    return fora


def _hash_glifo(buf, t, gid):
    fmt = struct.unpack(">h", buf[t["head"][0] + 50:t["head"][0] + 52])[0]
    lo, ll = t["loca"]
    if fmt == 0:
        offs = [o * 2 for o in struct.unpack(f">{ll // 2}H", buf[lo:lo + ll])]
    else:
        offs = struct.unpack(f">{ll // 4}I", buf[lo:lo + ll])
    if gid + 1 >= len(offs):
        return None
    go = t["glyf"][0]
    h = hashlib.sha1(buf[go + offs[gid]:go + offs[gid + 1]]).hexdigest()[:12]
    return None if h == SHA1_VAZIO else h


# ------------------------------------------------------------------ abertura
def abrir(caminho):
    """
    Abre o PDF renomeando cada fonte para 'F<xref>' (em memória), de forma que
    span['font'] identifique o subset exato — o nome original é o mesmo para
    todos os subsets e não serviria.

    Devolve (doc, fontes) com fontes = {'F<xref>': {codigo: hash}}.
    """
    orig = pymupdf.open(caminho)
    xrefs = set()
    for pno in range(orig.page_count):
        for x, *_ in orig.get_page_fonts(pno):
            xrefs.add(x)
    for x in xrefs:
        orig.xref_set_key(x, "BaseFont", f"/F{x}")
        tipo, val = orig.xref_get_key(x, "DescendantFonts")
        if tipo != "null":
            for m in re.finditer(r"(\d+) 0 R", val):
                orig.xref_set_key(int(m.group(1)), "BaseFont", f"/F{x}")

    doc = pymupdf.open("pdf", orig.tobytes())
    orig.close()

    fontes = {}
    for x in xrefs:
        try:
            _, _, _, buf = doc.extract_font(x)
            if not buf:
                continue
            t = _tabelas(buf)
            if "glyf" not in t or "loca" not in t:
                continue
            nglyphs = struct.unpack(">H", buf[t["maxp"][0] + 4:t["maxp"][0] + 6])[0]
            # Type0/Identity-H: codigo == gid; TrueType simples: via cmap
            direto = {c: c for c in CODIGOS if c < nglyphs}
            viacmap = _cmap(buf, t) if "cmap" in t else {}
            m = {}
            for c in CODIGOS:
                for gid in (viacmap.get(c), direto.get(c)):
                    if gid is None or gid >= nglyphs:
                        continue
                    h = _hash_glifo(buf, t, gid)
                    if h:
                        m[c] = h
                        break
            if m:
                fontes[f"F{x}"] = m
        except Exception:
            continue
    return doc, fontes


# --------------------------------------------------------------- linhas/voto
def _linha(line, fontes):
    """(texto_da_linha, [hash_ou_None por caractere])"""
    txt, ids = [], []
    for sp in line["spans"]:
        m = fontes.get(sp["font"], {})
        for ch in sp["text"]:
            o = ord(ch)
            txt.append(ch)
            ids.append(m.get(o) if o in CODIGOS else None)
    return "".join(txt), ids


def _normaliza(tok):
    return re.sub(r"^\W+|\W+$", "", RE_CODIGO.sub("@", tok)).lower()


def _voto(tok):
    esqueleto = RE_CODIGO.sub("@", tok)
    exc = EXCECOES.get(_normaliza(tok))
    if exc:
        return exc
    achados = {
        lig for lig, chaves in CHAVES.items()
        if any(k in esqueleto.replace("@", lig).lower() for k in chaves)
    }
    return achados.pop() if len(achados) == 1 else None


def coletar_votos(doc, fontes, votos, sem_voto):
    """Acumula votos {hash: {ligadura: [tokens]}} e tokens não ancoráveis."""
    for pg in doc:
        for blk in pg.get_text("dict")["blocks"]:
            for ln in blk.get("lines", []):
                txt, ids = _linha(ln, fontes)
                if not any(ids):
                    continue
                for m in RE_TOKEN.finditer(txt):
                    hs = {h for h in ids[m.start():m.end()] if h}
                    v = _voto(m.group(0))
                    for h in hs:
                        if v and len(hs) == 1:
                            votos[h][v].append(m.group(0))
                        else:
                            sem_voto[h].add(RE_CODIGO.sub("@", m.group(0)))


def resolver(votos, sem_voto):
    """{hash: ligadura} + lista de avisos. Levanta em caso de conflito."""
    res, avisos = {}, []
    for h, v in votos.items():
        if len(v) > 1:
            raise LigaduraError(
                f"glifo {h} com votos conflitantes: "
                + ", ".join(f"{k}={x[:2]}" for k, x in v.items())
            )
        res[h] = next(iter(v))
    for h in sem_voto:
        if h not in res:
            res[h] = "fi"
            avisos.append(
                f"glifo {h} sem token ancorável; assumido 'fi' "
                f"(exemplos: {sorted(sem_voto[h])[:4]})"
            )
    return res, avisos


# ---------------------------------------------------------------- aplicação
def mapa_tokens(doc, fontes, resolucao):
    """
    {token_bruto: token_resolvido} do documento.

    A resolução acontece no nível do span (onde a fonte é conhecida), mas é
    aplicada depois sobre o texto de get_text('blocks') — cuja segmentação em
    blocos é a que o parser usa. Os dois modos produzem a mesma sequência de
    caracteres, então o casamento por token é exato.
    """
    mapa = {}
    for pg in doc:
        for blk in pg.get_text("dict")["blocks"]:
            for ln in blk.get("lines", []):
                txt, ids = _linha(ln, fontes)
                if not any(ids):
                    continue
                for m in RE_TOKEN.finditer(txt):
                    bruto = m.group(0)
                    resolvido = "".join(
                        resolucao.get(h, "fi") if h else c
                        for c, h in zip(bruto, ids[m.start():m.end()])
                    )
                    anterior = mapa.setdefault(bruto, resolvido)
                    if anterior != resolvido:
                        raise LigaduraError(
                            f"token {bruto!r} resolvido de duas formas: "
                            f"{anterior!r} e {resolvido!r}"
                        )
    return mapa


def aplicar(texto, mapa):
    """Normaliza nbsp e resolve as ligaduras de um texto de bloco."""
    texto = RE_TOKEN.sub(lambda m: mapa.get(m.group(0), RE_CODIGO.sub("fi", m.group(0))),
                         texto)
    return texto.replace("\xa0", " ")
