#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
ALPHA B3 - Painel de Contexto (versao 4)
- Horario sempre em Brasilia (America/Sao_Paulo), mesmo rodando em servidor UTC.
- Graficos SVG com eixos: escala Y com grade e valores, eixo X com datas.
- BCB: coleta por intervalo de datas.
"""

import csv
import io
import json
import urllib.request
from datetime import datetime, timedelta, timezone

try:
    from zoneinfo import ZoneInfo
    TZ = ZoneInfo("America/Sao_Paulo")
except Exception:
    TZ = timezone(timedelta(hours=-3))


def agora():
    return datetime.now(TZ)


AGORA = agora().strftime("%d/%m/%Y %H:%M")
ARQ = "dashboard.html"
ERROS = []


# ----------------------------------------------------------------------
# COLETA
# ----------------------------------------------------------------------
def baixar(url, timeout=45):
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AlphaB3/4.0",
        "Accept": "*/*",
    })
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", errors="replace")


def iso_para_br(d):
    p = d.split("-")
    if len(p) == 3:
        return "%s/%s/%s" % (p[2], p[1], p[0])
    return d


def bcb(codigo, dias, ultimos):
    fim = agora()
    ini = fim - timedelta(days=dias)
    url = ("https://api.bcb.gov.br/dados/serie/bcdata.sgs.%s/dados"
           "?formato=json&dataInicial=%s&dataFinal=%s"
           ) % (codigo, ini.strftime("%d/%m/%Y"), fim.strftime("%d/%m/%Y"))
    arr = json.loads(baixar(url))
    out = []
    for it in arr:
        try:
            out.append((it["data"], float(str(it["valor"]).replace(",", "."))))
        except (KeyError, ValueError, TypeError):
            continue
    if not out:
        raise Exception("resposta sem registros")
    return out[-ultimos:] if ultimos else out


def fred(serie, cosd="2024-01-01"):
    url = ("https://fred.stlouisfed.org/graph/fredgraph.csv"
           "?id=%s&cosd=%s") % (serie, cosd)
    out = []
    linhas = csv.reader(io.StringIO(baixar(url)))
    next(linhas, None)
    for row in linhas:
        if len(row) < 2:
            continue
        v = row[1].strip()
        if v in ("", ".", "NA"):
            continue
        try:
            out.append((iso_para_br(row[0].strip()), float(v)))
        except ValueError:
            continue
    return out


def coletar():
    d = {}
    for nome, cod, dias, ult in [("ptax", 10813, 260, 130),
                                 ("cdi", 12, 480, 260),
                                 ("selic", 432, 150, 30),
                                 ("ipca", 433, 1300, 36)]:
        try:
            d[nome] = bcb(cod, dias, ult)
        except Exception as e:
            d[nome] = []
            ERROS.append("BCB %s (%s): %s" % (cod, nome, e))
        if not d[nome]:
            ERROS.append("BCB %s (%s): sem registros" % (cod, nome))

    for nome, cod in [("sp500", "SP500"), ("vix", "VIXCLS"),
                      ("ust10", "DGS10"), ("dxy", "DTWEXBGS")]:
        try:
            d[nome] = fred(cod)
        except Exception as e:
            d[nome] = []
            ERROS.append("FRED %s (%s): %s" % (cod, nome, e))
        if not d[nome]:
            ERROS.append("FRED %s (%s): sem registros" % (cod, nome))
    return d


# ----------------------------------------------------------------------
# FORMATO E CALCULO
# ----------------------------------------------------------------------
def fmt(v, casas=2):
    padrao = "{:,.%df}" % casas
    return padrao.format(v).replace(",", "X").replace(".", ",").replace("X", ".")


def casas_eixo(amplitude):
    if amplitude >= 1000:
        return 0
    if amplitude >= 100:
        return 1
    if amplitude >= 10:
        return 1
    if amplitude >= 1:
        return 2
    return 3


def media(serie, n):
    if len(serie) < n:
        return None
    vals = [x[1] for x in serie[-n:]]
    return sum(vals) / float(n)


def composto(serie, n):
    if len(serie) < n:
        return None
    acc = 1.0
    for _, v in serie[-n:]:
        acc *= (1.0 + v / 100.0)
    return (acc - 1.0) * 100.0


def variacao(serie):
    if len(serie) < 2:
        return None
    antes = serie[-2][1]
    if antes == 0:
        return None
    return (serie[-1][1] / antes - 1.0) * 100.0


def var_html(v):
    if v is None:
        return '<span class="n">&#8212;</span>'
    if v > 0.05:
        return '<span class="up">&#9650; +%s%%</span>' % fmt(abs(v), 2)
    if v < -0.05:
        return '<span class="dn">&#9660; -%s%%</span>' % fmt(abs(v), 2)
    return '<span class="n">&#9648; %s%%</span>' % fmt(abs(v), 2)


# ----------------------------------------------------------------------
# GRAFICOS EM SVG
# ----------------------------------------------------------------------
def svg(serie, w=560, h=210, cor="#35d07f", barras=False, eixos=True):
    if len(serie) < 2:
        return '<div class="vazio">sem dados</div>'
    vals = [x[1] for x in serie]
    n = len(vals)
    vmin, vmax = min(vals), max(vals)
    if vmax == vmin:
        vmax = vmin + 1.0

    if eixos:
        ml, mr, mt, mb = 58.0, 14.0, 12.0, 26.0
        folga = (vmax - vmin) * 0.08
    else:
        ml = mr = 2.0
        mt = mb = 4.0
        folga = (vmax - vmin) * 0.14

    vmin -= folga
    vmax += folga
    pw = w - ml - mr
    ph = h - mt - mb
    base = mt + ph

    def px(i):
        return ml + pw * (i / float(n - 1))

    def py(v):
        return mt + ph - ph * ((v - vmin) / (vmax - vmin))

    partes = []

    if eixos:
        casas = casas_eixo(vmax - vmin)
        for k in range(4):
            v = vmin + (vmax - vmin) * k / 3.0
            y = py(v)
            partes.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" '
                          'stroke="#232b36" stroke-width="1"/>' % (ml, y, w - mr, y))
            partes.append('<text x="%.1f" y="%.1f" text-anchor="end" font-size="9" '
                          'fill="#8b97a8">%s</text>' % (ml - 7, y + 3, fmt(v, casas)))
        for j, i in enumerate([0, n // 2, n - 1]):
            ancora = "start" if j == 0 else ("end" if j == 2 else "middle")
            partes.append('<text x="%.1f" y="%.1f" text-anchor="%s" font-size="9" '
                          'fill="#8b97a8">%s</text>'
                          % (px(i), h - 8, ancora, serie[i][0][:5]))

    if barras:
        bw = pw / float(n) * 0.66
        for i, v in enumerate(vals):
            yv = py(v)
            x = max(ml, px(i) - bw / 2.0)
            partes.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" '
                          'fill="%s" opacity="0.65"/>'
                          % (x, min(yv, base), bw, abs(base - yv), cor))
    else:
        pts = " ".join("%.1f,%.1f" % (px(i), py(v)) for i, v in enumerate(vals))
        if eixos:
            area = "%.1f,%.1f %s %.1f,%.1f" % (px(0), base, pts, px(n - 1), base)
            partes.append('<polygon points="%s" fill="%s" opacity="0.10"/>'
                          % (area, cor))
        partes.append('<polyline points="%s" fill="none" stroke="%s" '
                      'stroke-width="2" stroke-linejoin="round"/>' % (pts, cor))

    return ('<svg viewBox="0 0 %d %d" style="width:100%%;height:auto">%s</svg>'
            % (w, h, "".join(partes)))


def legenda_serie(serie):
    if len(serie) < 2:
        return ""
    return ('<div class="cap"><span>%s</span><span>%s</span></div>'
            % (serie[0][0], serie[-1][0]))


def card_grafico(titulo, serie, barras=False, cor="#35d07f", n=None):
    s = serie[-n:] if (n and len(serie) > n) else serie
    if len(s) < 2:
        return ('<div class="card"><h3>%s</h3>'
                '<div class="vazio">sem dados - ver rodape</div></div>') % titulo
    return ('<div class="card"><h3>%s</h3>%s%s</div>'
            % (titulo, svg(s, 560, 210, cor, barras, True), legenda_serie(s)))


# ----------------------------------------------------------------------
# BLOCOS
# ----------------------------------------------------------------------
def kpi(titulo, valor, detalhe, serie=None, cor="#35d07f", barras=False):
    spark = ""
    if serie and len(serie) > 1:
        spark = '<div class="spark">%s</div>' % svg(serie[-30:], 240, 42, cor, barras, False)
    return ('<div class="kpi"><div class="kpi-t">%s</div>'
            '<div class="kpi-v">%s</div><div class="kpi-d">%s</div>%s</div>'
            ) % (titulo, valor, detalhe, spark)


def montar_kpis(d):
    k = []

    s = d.get("ptax", [])
    if s:
        dt, v = s[-1]
        k.append(kpi("PTAX venda", "R$ " + fmt(v, 4),
                     "Ultima: %s &middot; %s" % (dt, var_html(variacao(s))), s))

    s = d.get("cdi", [])
    if s:
        dt, v = s[-1]
        c12 = composto(s, 252)
        det = "Ultima: %s" % dt
        if c12 is not None:
            det += " &middot; 12m: " + fmt(c12, 2) + "%"
        k.append(kpi("CDI ao dia", fmt(v, 3) + "%", det, s))

    s = d.get("selic", [])
    if s:
        dt, v = s[-1]
        k.append(kpi("Selic meta", fmt(v, 2) + "% a.a.",
                     "Ultima: %s" % dt, s))

    s = d.get("ipca", [])
    if s:
        dt, v = s[-1]
        c12 = composto(s, 12)
        val = (fmt(c12, 2) + "%") if c12 is not None else fmt(v, 2) + "%"
        k.append(kpi("IPCA 12 meses", val,
                     "Mes: %s%% &middot; %s" % (fmt(v, 2), dt), s, "#f0b429", True))

    s = d.get("sp500", [])
    if s:
        dt, v = s[-1]
        k.append(kpi("S&P 500", fmt(v, 0),
                     "Ultima: %s &middot; %s" % (dt, var_html(variacao(s))), s))

    s = d.get("vix", [])
    if s:
        dt, v = s[-1]
        k.append(kpi("VIX", fmt(v, 2),
                     "Ultima: %s &middot; %s" % (dt, var_html(variacao(s))), s, "#f85149"))

    s = d.get("ust10", [])
    if s:
        dt, v = s[-1]
        k.append(kpi("Treasury 10y", fmt(v, 2) + "%",
                     "Ultima: %s &middot; %s" % (dt, var_html(variacao(s))), s))

    s = d.get("dxy", [])
    if s:
        dt, v = s[-1]
        k.append(kpi("DXY indice amplo", fmt(v, 2),
                     "Ultima: %s &middot; %s" % (dt, var_html(variacao(s))), s))

    if not k:
        return ('<div class="nota">Nenhum dado foi coletado. '
                'Verifique o rodape desta pagina.</div>')
    return "".join(k)


def pill(texto, classe):
    return '<span class="pill %s">%s</span>' % (classe, texto)


def montar_sinais(d):
    linhas = []

    s = d.get("ptax", [])
    m20 = media(s, 20)
    if s and m20:
        v = s[-1][1]
        dif = (v / m20 - 1.0) * 100.0
        if dif >= 0.5:
            estado, cls = "Pressao compradora", "alto"
        elif dif <= -0.5:
            estado, cls = "Pressao vendedora", "baixo"
        else:
            estado, cls = "Neutro", "neutro"
        linhas.append(("Dolar (PTAX)", estado, cls,
                       "PTAX R$ %s vs media 20d R$ %s (%s%%) &middot; regra: +/-0,5%%"
                       % (fmt(v, 4), fmt(m20, 4), fmt(dif, 2))))
    else:
        linhas.append(("Dolar (PTAX)", "dados insuficientes", "neutro",
                       "precisa de 20 observacoes"))

    s = d.get("vix", [])
    if s:
        v = s[-1][1]
        if v < 15:
            estado, cls = "Volatilidade baixa", "baixo"
        elif v <= 20:
            estado, cls = "Volatilidade normal", "neutro"
        elif v <= 28:
            estado, cls = "Volatilidade elevada", "alto"
        else:
            estado, cls = "Estresse", "alto"
        linhas.append(("Volatilidade (VIX)", estado, cls,
                       "VIX %s &middot; regra: <15 baixa, 15-20 normal, 20-28 elevada, >28 estresse"
                       % fmt(v, 2)))
    else:
        linhas.append(("Volatilidade (VIX)", "dados insuficientes", "neutro",
                       "sem observacoes"))

    s = d.get("sp500", [])
    m50 = media(s, 50)
    if s and m50:
        v = s[-1][1]
        dif = (v / m50 - 1.0) * 100.0
        if dif >= 1.0:
            estado, cls = "Apetite a risco", "baixo"
        elif dif <= -1.0:
            estado, cls = "Aversao a risco", "alto"
        else:
            estado, cls = "Neutro", "neutro"
        linhas.append(("Apetite a risco (S&P 500)", estado, cls,
                       "S&P %s vs media 50d %s (%s%%) &middot; regra: +/-1,0%%"
                       % (fmt(v, 0), fmt(m50, 0), fmt(dif, 2))))
    else:
        linhas.append(("Apetite a risco (S&P 500)", "dados insuficientes", "neutro",
                       "precisa de 50 observacoes"))

    html = []
    for nome, estado, cls, regra in linhas:
        html.append("<tr><td>%s</td><td>%s</td><td class='regra'>%s</td></tr>"
                    % (nome, pill(estado, cls), regra))
    return "".join(html)


def montar_graficos(d):
    blocos = [
        card_grafico("PTAX venda (BCB 10813)", d.get("ptax", []), False, "#35d07f", 120),
        card_grafico("S&P 500 (FRED SP500)", d.get("sp500", []), False, "#35d07f", 250),
        card_grafico("VIX (FRED VIXCLS)", d.get("vix", []), False, "#f85149", 250),
        card_grafico("Treasury 10 anos (FRED DGS10)", d.get("ust10", []), False, "#f0b429", 250),
        card_grafico("DXY indice amplo (FRED DTWEXBGS)", d.get("dxy", []), False, "#58a6ff", 250),
        card_grafico("IPCA mensal % (BCB 433)", d.get("ipca", []), True, "#f0b429", 24),
        card_grafico("CDI ao dia % (BCB 12)", d.get("cdi", []), False, "#35d07f", 120),
    ]
    return "".join(blocos)


def montar_fontes(d):
    mapa = [
        ("PTAX venda", "BCB &middot; serie 10813", "ptax"),
        ("CDI ao dia", "BCB &middot; serie 12", "cdi"),
        ("Selic meta", "BCB &middot; serie 432", "selic"),
        ("IPCA mensal", "BCB &middot; serie 433", "ipca"),
        ("S&P 500", "FRED &middot; SP500", "sp500"),
        ("VIX", "FRED &middot; VIXCLS", "vix"),
        ("Treasury 10 anos", "FRED &middot; DGS10", "ust10"),
        ("DXY indice amplo", "FRED &middot; DTWEXBGS", "dxy"),
    ]
    linhas = []
    for nome, fonte, chave in mapa:
        s = d.get(chave, [])
        if s:
            status = pill("OK", "baixo")
            ult = s[-1][0]
        else:
            status = pill("SEM DADOS", "alto")
            ult = "-"
        linhas.append("<tr><td>%s</td><td>%s</td><td>%d</td><td>%s</td><td>%s</td></tr>"
                      % (nome, fonte, len(s), ult, status))
    return "".join(linhas)


TEMPLATE = """<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ALPHA B3 - Painel de Contexto</title>
<style>
body{margin:0;background:#0d1117;color:#e6edf3;
font-family:-apple-system,"Segoe UI",Roboto,Arial,sans-serif}
.wrap{max-width:1300px;margin:0 auto;padding:22px}
header{border-bottom:1px solid #232b36;padding-bottom:14px;margin-bottom:20px}
h1{font-size:19px;margin:0;letter-spacing:.4px}
h1 b{color:#35d07f;font-weight:600}
.sub{color:#8b97a8;font-size:12px;margin-top:6px}
h2{font-size:12px;text-transform:uppercase;letter-spacing:1.1px;color:#8b97a8;
margin:26px 0 10px;font-weight:600}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:10px}
.kpi{background:#161b22;border:1px solid #232b36;border-radius:10px;padding:13px}
.kpi-t{font-size:10.5px;color:#8b97a8;text-transform:uppercase;letter-spacing:.6px}
.kpi-v{font-size:21px;font-weight:600;margin:5px 0 2px}
.kpi-d{font-size:10.5px;color:#8b97a8;line-height:1.5}
.spark{margin-top:8px}
table{width:100%;border-collapse:collapse;background:#161b22;
border:1px solid #232b36;border-radius:10px;overflow:hidden}
th,td{padding:10px 12px;text-align:left;font-size:12.5px;
border-bottom:1px solid #232b36}
th{color:#8b97a8;font-size:10.5px;text-transform:uppercase;
letter-spacing:.6px;font-weight:600}
tr:last-child td{border-bottom:none}
td.regra{color:#8b97a8;font-size:11.5px}
.pill{display:inline-block;padding:2px 9px;border-radius:20px;
font-size:11px;font-weight:600}
.alto{background:rgba(248,81,73,.15);color:#f85149}
.baixo{background:rgba(53,208,127,.15);color:#35d07f}
.neutro{background:rgba(139,151,168,.15);color:#8b97a8}
.up{color:#35d07f}
.dn{color:#f85149}
.n{color:#8b97a8}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(420px,1fr));gap:12px}
.card{background:#161b22;border:1px solid #232b36;border-radius:10px;padding:14px}
.card h3{margin:0 0 8px;font-size:12.5px;font-weight:600}
.cap{display:flex;justify-content:space-between;color:#8b97a8;
font-size:10.5px;margin-top:5px}
.vazio{color:#8b97a8;font-size:12px;padding:18px 0;text-align:center}
.nota{background:#161b22;border:1px solid #232b36;border-left:3px solid #f0b429;
border-radius:8px;padding:14px;font-size:12.5px;line-height:1.65;color:#c9d1d9}
.pend{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:10px}
.pend div{background:#161b22;border:1px solid #232b36;border-radius:8px;
padding:12px;font-size:12.5px;line-height:1.55}
footer{margin-top:28px;padding-top:14px;border-top:1px solid #232b36;
color:#5c6773;font-size:11px;line-height:1.7}
</style>
</head>
<body>
<div class="wrap">
  <header>
    <h1>ALPHA <b>B3</b> - Painel de Contexto de Mercado</h1>
    <div class="sub">Prototipo Fase 1 &middot; dados publicos BCB e FRED &middot; carga gravada em __AGORA__ (horario de Brasilia)</div>
  </header>

  <h2>Indicadores de contexto</h2>
  <div class="kpis">__KPIS__</div>

  <h2>Sinalizacoes de contexto (regras objetivas, em observacao)</h2>
  <table>
    <thead><tr><th>Indicador</th><th>Leitura</th><th>Regra aplicada</th></tr></thead>
    <tbody>__SINAIS__</tbody>
  </table>

  <h2>Series</h2>
  <div class="grid">__GRAFICOS__</div>

  <h2>Qualidade e disponibilidade dos dados</h2>
  <table>
    <thead><tr><th>Serie</th><th>Fonte</th><th>Registros</th>
    <th>Ultima data</th><th>Status</th></tr></thead>
    <tbody>__FONTES__</tbody>
  </table>

  <h2>O que este painel nao faz</h2>
  <div class="nota">
    As leituras acima sao regras objetivas de contexto, nao recomendacao de operacao
    nem probabilidade calibrada. Nao existe setup validado, backtest nem sinal de
    entrada ou saida: isso e a Fase 3 do documento (meses 6 a 8). O painel tambem nao
    envia ordem a corretora. WIN e WDO em tempo real entram pela Sprint 1, via webhook
    do TradingView.
  </div>

  <h2>Como este painel e atualizado</h2>
  <div class="nota">
    A carga e refeita automaticamente tres vezes por dia util (08h, 13h e 18h, horario
    de Brasilia) por um servico do GitHub, que roda o script e republica esta pagina
    no mesmo endereco. Para antecipar uma atualizacao: aba Actions do repositorio,
    workflow "Atualizar painel ALPHA B3", botao Run workflow.
  </div>

  <h2>Pendencias para a proxima sprint</h2>
  <div class="pend">
    <div><b>WIN e WDO (cotacao intradiaria)</b><br>
    Sprint 1, via webhook do TradingView. Sem fonte gratuita confiavel de livro de ofertas.</div>
    <div><b>Biblioteca de setups</b><br>
    Fase 3 (meses 6 a 8). Sem setup validado nao existe sinal operacional.</div>
    <div><b>Backtest e metricas</b><br>
    Fase 3, com os criterios da secao 14 do documento.</div>
    <div><b>Paper trading</b><br>
    Fase 4 (meses 9 a 12).</div>
    <div><b>Limites de risco</b><br>
    Modulo 7.7. Parametros a definir antes de qualquer operacao real.</div>
  </div>

  <footer>__RODAPE__</footer>
</div>
</body>
</html>
"""


def main():
    print("ALPHA B3 - coletando dados (BCB e FRED)...")
    d = coletar()

    html = TEMPLATE
    html = html.replace("__AGORA__", AGORA)
    html = html.replace("__KPIS__", montar_kpis(d))
    html = html.replace("__SINAIS__", montar_sinais(d))
    html = html.replace("__GRAFICOS__", montar_graficos(d))
    html = html.replace("__FONTES__", montar_fontes(d))

    total = sum(len(v) for v in d.values())
    rodape = ("Carga em %s (horario de Brasilia) &middot; %d registros coletados. "
              "Fontes: Banco Central do Brasil (SGS) e Federal Reserve Economic Data (FRED)."
              % (AGORA, total))
    if ERROS:
        rodape += "<br>Falhas nesta carga: " + " | ".join(ERROS)
    html = html.replace("__RODAPE__", rodape)

    with open(ARQ, "w", encoding="utf-8") as f:
        f.write(html)

    print("Arquivo gerado: %s (%d registros)" % (ARQ, total))
    if ERROS:
        print("Falhas:")
        for e in ERROS:
            print("  - " + e)
    print("Pronto.")


if __name__ == "__main__":
    main()
