"""
Extração de gabaritos de PDFs do Qconcursos.

Contexto: na impressão via Firefox/cairo, as letras C/E do rodapé de respostas
são convertidas em paths VETORIAIS (não texto, não imagem raster). Os números
("1:", "2:") permanecem como texto extraível.

Estratégia: ancorar na bbox do número (confiável) e classificar apenas o glifo
imediatamente à direita, entre duas classes possíveis.
"""

import io
import re
from collections import Counter

import pymupdf
import pytesseract
from PIL import Image

# Largura do recorte à direita do número, em pontos PDF.
GLIFO_W = 11
DPI = 600
MIN_MARCADORES = 10  # página de gabarito precisa concentrar ao menos isso


class GabaritoError(Exception):
    pass


def _coletar_marcadores(doc):
    """Retorna [(pagina, numero, bbox)] para todo span no formato 'N:'."""
    achados = []
    for pno in range(doc.page_count):
        for blk in doc[pno].get_text("dict")["blocks"]:
            for ln in blk.get("lines", []):
                for sp in ln["spans"]:
                    # ancora no fim do span para ter o x1 correto do ':'
                    if re.fullmatch(r"\s*\d{1,4}:\s*", sp["text"]):
                        num = int(re.search(r"\d+", sp["text"]).group())
                        achados.append((pno, num, sp["bbox"]))
    return achados


def _classificar(page, bbox):
    x0, y0, x1, y1 = bbox
    clip = pymupdf.Rect(x1 - 1, y0 - 2, x1 + GLIFO_W, y1 + 2)
    pix = page.get_pixmap(clip=clip, dpi=DPI)
    img = Image.open(io.BytesIO(pix.tobytes("png")))
    txt = pytesseract.image_to_string(
        img, config="--psm 10 -c tessedit_char_whitelist=CE"
    ).strip()
    return txt[:1] if txt[:1] in ("C", "E") else None


def extrair_gabaritos(path, esperado=None):
    """
    Retorna {numero_global: 'C'|'E'} ordenado.
    Levanta GabaritoError se a extração não for confiável.
    """
    doc = pymupdf.open(path)
    marcadores = _coletar_marcadores(doc)
    if not marcadores:
        raise GabaritoError(f"{path}: nenhum marcador 'N:' encontrado")

    pno, qtd = Counter(m[0] for m in marcadores).most_common(1)[0]
    if qtd < MIN_MARCADORES:
        raise GabaritoError(
            f"{path}: página de gabarito não identificada "
            f"(máx {qtd} marcadores na pág {pno + 1})"
        )

    page = doc[pno]
    alvos = sorted((m for m in marcadores if m[0] == pno), key=lambda m: m[1])

    nums = [m[1] for m in alvos]
    if nums != list(range(nums[0], nums[0] + len(nums))):
        raise GabaritoError(f"{path}: numeração não contígua -> {nums}")

    out = {}
    falhas = []
    for _, num, bbox in alvos:
        letra = _classificar(page, bbox)
        if letra is None:
            falhas.append(num)
        out[num] = letra

    if falhas:
        raise GabaritoError(f"{path}: glifos não classificados nos itens {falhas}")
    if esperado is not None and len(out) != esperado:
        raise GabaritoError(f"{path}: esperado {esperado} gabaritos, obtido {len(out)}")

    return out


if __name__ == "__main__":
    import sys
    from pathlib import Path

    total = Counter()
    for arq in sorted(sys.argv[1:]):
        try:
            g = extrair_gabaritos(arq)
            total.update(g.values())
            print(f"{Path(arq).name}: {len(g)} itens  "
                  f"({sum(v == 'C' for v in g.values())}C / "
                  f"{sum(v == 'E' for v in g.values())}E)")
        except GabaritoError as e:
            print(f"FALHA  {e}")

    n = sum(total.values())
    if n:
        pc = total["C"] / n
        print(f"\nTOTAL: {n} | C={total['C']} E={total['E']} | %C = {pc:.1%}")
        if not 0.40 <= pc <= 0.60:
            print("ALERTA: distribuição fora de 40-60%. Suspeite de desalinhamento.")
