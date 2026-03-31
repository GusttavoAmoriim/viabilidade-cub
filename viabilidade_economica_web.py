import math
import io
import streamlit as st

try:
    from reportlab.lib.pagesizes import A4
    from reportlab.lib import colors
    from reportlab.lib.units import mm
    from reportlab.pdfgen import canvas as pdf_canvas
    PDF_OK = True
except Exception:
    PDF_OK = False

# ── Constantes ────────────────────────────────────────────────────────────────

PERCENTUAL_COST_FIELDS = [
    ("adm_central",  "Despesas com administração central"),
    ("adm_local",    "Despesas com administração local"),
    ("mobilizacao",  "Mobilização e desmobilização"),
    ("financeiras",  "Despesas financeiras"),
    ("riscos",       "Riscos e eventuais"),
    ("terra",        "Movimentação de terra"),
    ("projetos",     "Projetos"),
    ("elevadores",   "Elevadores"),
]

TAX_FIELDS = [
    ("pis",   "PIS"),
    ("cofins","COFINS"),
    ("iss",   "ISS"),
    ("irpj",  "IRPJ"),
    ("csll",  "CSLL"),
]

PAVIMENTO_OPTIONS = [
    ("Reservatório",     0.50),
    ("Casa de máquinas", 0.50),
    ("Pavimento tipo",   1.00),
    ("Garagem",          0.70),
    ("Sub solo 1",       0.70),
    ("Sub solo 2",       0.80),
    ("Sub solo 3",       1.20),
]
PAVIMENTO_NAMES  = [n for n, _ in PAVIMENTO_OPTIONS]
PAVIMENTO_FACTORS = {n: f for n, f in PAVIMENTO_OPTIONS}

CUB_OPTIONS = {
    "R-1":  2223.84,
    "PP-4": 2096.27,
    "R-8":  1866.08,
    "R-16": 1802.73,
}

LIMITE_VIABILIDADE = 8000.00

CHART_COLORS = [
    "#0E7490","#F97316","#166534","#0EA5E9",
    "#A21CAF","#65A30D","#1D4ED8","#B45309",
]

# ── Formatação ────────────────────────────────────────────────────────────────

def moeda(v):
    return f"R$ {v:,.2f}".replace(",","X").replace(".",",").replace("X",".")

def fmt_num(v):
    return f"{v:,.2f}".replace(",","X").replace(".",",").replace("X",".")

def fmt_pct(v):
    return f"{v:.2f}%".replace(".",",")

# ── Lógica de cálculo ─────────────────────────────────────────────────────────

def calcular(dados):
    pavimentos = dados["pavimentos"]
    area_edificacao_total  = sum(p["area_total"] for p in pavimentos)
    area_equivalente_total = sum(p["area_equiv"] for p in pavimentos)

    if area_equivalente_total <= 0:
        raise ValueError("A área equivalente total deve ser maior que zero.")

    cub_valor    = CUB_OPTIONS[dados["cub_tipo"]]
    custo_direto = area_equivalente_total * cub_valor

    indiretos = {}
    total_indiretos = 0.0
    for key, label in PERCENTUAL_COST_FIELDS:
        pct   = dados["indiretos_pct"][key]
        valor = custo_direto * (pct / 100.0)
        indiretos[label] = {"percentual": pct, "valor": valor}
        total_indiretos += valor

    total_indiretos += dados["terreno_valor"]
    custo_total = custo_direto + total_indiretos

    impostos = {}
    total_impostos_pct = 0.0
    for key, label in TAX_FIELDS:
        pct = dados["impostos_pct"][key]
        impostos[label] = pct
        total_impostos_pct += pct

    comissao_pct = dados["comissao_pct"]
    lucro_pct    = dados["lucro_pct"]
    total_deducoes = (total_impostos_pct + comissao_pct + lucro_pct) / 100.0

    if total_deducoes >= 1.0:
        raise ValueError("A soma de impostos + comissão + lucro não pode atingir ou ultrapassar 100%.")

    preco_final = custo_total / (1.0 - total_deducoes)
    num_apts    = dados["num_apts"]
    area_apto   = dados["area_apto"]
    preco_apto  = preco_final / num_apts
    preco_m2    = preco_apto  / area_apto
    situacao    = "Viável" if preco_m2 <= LIMITE_VIABILIDADE else "Inviável"

    return {
        **dados,
        "area_edificacao_total":  area_edificacao_total,
        "area_equivalente_total": area_equivalente_total,
        "cub_valor":     cub_valor,
        "custo_direto":  custo_direto,
        "indiretos":     indiretos,
        "total_indiretos": total_indiretos,
        "custo_total":   custo_total,
        "impostos":      impostos,
        "total_deducoes_pct": total_deducoes * 100,
        "preco_final":   preco_final,
        "preco_apto":    preco_apto,
        "preco_m2":      preco_m2,
        "situacao":      situacao,
    }

# ── Geração de PDF ────────────────────────────────────────────────────────────

def _linha(c, texto, x, y, fonte="Helvetica", tam=10, cor=None):
    if cor is None:
        cor = colors.black
    c.setFont(fonte, tam)
    c.setFillColor(cor)
    c.drawString(x, y, texto)
    return y - 14

def _pizza_pdf(c, pavimentos, cx, cy, raio):
    dados = [(p["nome"], p["area_equiv"]) for p in pavimentos if p["area_equiv"] > 0]
    if not dados:
        return
    total = sum(v for _, v in dados)
    ang = 90.0
    for idx, (nome, valor) in enumerate(dados):
        cor  = colors.HexColor(CHART_COLORS[idx % len(CHART_COLORS)])
        ext  = (valor / total) * 360.0
        c.setFillColor(cor)
        c.setStrokeColor(colors.white)
        c.setLineWidth(1.5)
        path = c.beginPath()
        path.moveTo(cx, cy)
        steps = max(2, int(ext / 2))
        for s in range(steps + 1):
            a = math.radians(ang + ext * s / steps)
            path.lineTo(cx + raio * math.cos(a), cy + raio * math.sin(a))
        path.close()
        c.drawPath(path, fill=1, stroke=1)
        pct = (valor / total) * 100.0
        if pct >= 5:
            a_meio = math.radians(ang + ext / 2)
            tx = cx + math.cos(a_meio) * raio * 0.65
            ty = cy + math.sin(a_meio) * raio * 0.65
            c.setFillColor(colors.white)
            c.setFont("Helvetica-Bold", 8)
            c.drawCentredString(tx, ty - 3, f"{pct:.1f}%")
        ang += ext
    leg_x = cx + raio + 14
    leg_y = cy + raio - 6
    for idx, (nome, valor) in enumerate(dados):
        cor = colors.HexColor(CHART_COLORS[idx % len(CHART_COLORS)])
        ey  = leg_y - idx * 16
        c.setFillColor(cor)
        c.rect(leg_x, ey, 10, 10, fill=1, stroke=0)
        c.setFillColor(colors.black)
        c.setFont("Helvetica", 8)
        pct = (valor / total) * 100.0
        c.drawString(leg_x + 14, ey + 1, f"{nome}: {fmt_num(valor)} m² ({pct:.1f}%)")

def gerar_pdf(r):
    buf = io.BytesIO()
    c   = pdf_canvas.Canvas(buf, pagesize=A4)
    larg, alt = A4
    mg = 18 * mm
    y  = alt - mg
    TIT  = colors.HexColor("#17324D")
    SUB  = colors.HexColor("#486581")
    LIN  = colors.HexColor("#D7DEE8")
    OK   = colors.HexColor("#166534")
    NOK  = colors.HexColor("#B91C1C")
    HDR  = colors.HexColor("#EAF0F6")

    c.setTitle("Relatório de Viabilidade CUB")
    c.setFillColor(TIT); c.setFont("Helvetica-Bold", 18)
    c.drawString(mg, y, "Relatório de Viabilidade - CUB"); y -= 20
    c.setFillColor(SUB); c.setFont("Helvetica", 10)
    c.drawString(mg, y, f"Cliente: {r['cliente']}   |   Obra: {r['obra']}   |   Local: {r['local']}"); y -= 24
    c.setStrokeColor(LIN); c.line(mg, y, larg - mg, y); y -= 18

    y = _linha(c, "1) Áreas por pavimento", mg, y, "Helvetica-Bold", 12, TIT)
    col1, col2, rh = 80*mm, 45*mm, 9*mm
    c.setFillColor(HDR)
    c.rect(mg, y-rh+3, col1, rh, fill=1, stroke=1)
    c.rect(mg+col1, y-rh+3, col2, rh, fill=1, stroke=1)
    c.setFillColor(colors.black); c.setFont("Helvetica-Bold", 10)
    c.drawCentredString(mg+col1/2, y-14, "Pavimento")
    c.drawCentredString(mg+col1+col2/2, y-14, "Área equivalente (m²)")
    y -= rh
    c.setFont("Helvetica", 10)
    for p in r["pavimentos"]:
        if y < 90: c.showPage(); y = alt - mg
        c.rect(mg, y-rh+3, col1, rh, fill=0, stroke=1)
        c.rect(mg+col1, y-rh+3, col2, rh, fill=0, stroke=1)
        c.drawString(mg+6, y-14, p["nome"])
        c.drawCentredString(mg+col1+col2/2, y-14, fmt_num(p["area_equiv"]))
        y -= rh
    y -= 8
    y = _linha(c, f"Área da edificação: {fmt_num(r['area_edificacao_total'])} m²", mg, y, "Helvetica-Bold", 10)
    y = _linha(c, f"Área equivalente total: {fmt_num(r['area_equivalente_total'])} m²", mg, y, "Helvetica-Bold", 10)
    y -= 12

    RAIO = 58
    if y - RAIO*2 - 40 < 70: c.showPage(); y = alt - mg
    y = _linha(c, "Áreas equivalentes", mg, y, "Helvetica-Bold", 11, TIT); y -= 4
    cx_p = mg + RAIO + 4; cy_p = y - RAIO - 4
    _pizza_pdf(c, r["pavimentos"], cx_p, cy_p, RAIO)
    y = cy_p - RAIO - 14; y -= 6

    y = _linha(c, "2) Custos", mg, y, "Helvetica-Bold", 12, TIT)
    y = _linha(c, f"CUB selecionado: {r['cub_tipo']} ({moeda(r['cub_valor'])}/m²)", mg, y)
    y = _linha(c, f"Custo direto: {moeda(r['custo_direto'])}", mg, y, "Helvetica-Bold")
    for label, d in r["indiretos"].items():
        if y < 70: c.showPage(); y = alt - mg
        y = _linha(c, f"{label} ({fmt_pct(d['percentual'])}): {moeda(d['valor'])}", mg+10, y)
    y = _linha(c, f"Custo do terreno: {moeda(r['terreno_valor'])}", mg+10, y)
    y -= 4
    y = _linha(c, f"Custos indiretos: {moeda(r['total_indiretos'])}", mg, y, "Helvetica-Bold", 10)
    y = _linha(c, f"Custo total: {moeda(r['custo_total'])}", mg, y, "Helvetica-Bold", 10)
    y -= 6

    y = _linha(c, "3) Impostos, comissão e lucro", mg, y, "Helvetica-Bold", 12, TIT)
    for label, pct in r["impostos"].items():
        if y < 70: c.showPage(); y = alt - mg
        y = _linha(c, f"{label}: {fmt_pct(pct)}", mg+10, y)
    y = _linha(c, f"Comissão média: {fmt_pct(r['comissao_pct'])}", mg+10, y)
    y = _linha(c, f"Lucro: {fmt_pct(r['lucro_pct'])}", mg+10, y)
    y -= 6

    y = _linha(c, "4) Venda e viabilidade", mg, y, "Helvetica-Bold", 12, TIT)
    y = _linha(c, f"Preço final de venda: {moeda(r['preco_final'])}", mg, y)
    y = _linha(c, f"Preço por apartamento: {moeda(r['preco_apto'])}", mg, y)
    y = _linha(c, f"Preço por m² do apartamento: {moeda(r['preco_m2'])}", mg, y)
    cor_sit = OK if r["situacao"] == "Viável" else NOK
    _linha(c, f"Situação: {r['situacao']}", mg, y, "Helvetica-Bold", 11, cor_sit)

    c.save()
    buf.seek(0)
    return buf

# ── Interface Streamlit ───────────────────────────────────────────────────────

st.set_page_config(
    page_title="Viabilidade CUB",
    page_icon="🏗️",
    layout="wide",
)

st.title("🏗️ Sistema de Viabilidade CUB")
st.caption("Preencha os dados da obra, calcule os custos e visualize a distribuição das áreas equivalentes.")

# ── Dados básicos ─────────────────────────────────────────────────────────────
with st.expander("📋 Dados básicos", expanded=True):
    c1, c2, c3 = st.columns(3)
    cliente = c1.text_input("Cliente")
    obra    = c2.text_input("Obra")
    local   = c3.text_input("Local")

# ── Pavimentos ────────────────────────────────────────────────────────────────
with st.expander("🏢 1ª etapa — Áreas por pavimento", expanded=True):
    if "pavimentos" not in st.session_state:
        st.session_state.pavimentos = [
            {"nome": "Pavimento tipo", "qtd": 1, "area_unit": 0.0}
        ]

    def adicionar_pavimento():
        st.session_state.pavimentos.append(
            {"nome": "Pavimento tipo", "qtd": 1, "area_unit": 0.0}
        )

    def remover_pavimento(i):
        st.session_state.pavimentos.pop(i)

    for i, pav in enumerate(st.session_state.pavimentos):
        cols = st.columns([3, 1, 2, 1])
        pav["nome"]      = cols[0].selectbox("Pavimento", PAVIMENTO_NAMES,
                               index=PAVIMENTO_NAMES.index(pav["nome"]),
                               key=f"pnome_{i}", label_visibility="collapsed")
        pav["qtd"]       = cols[1].number_input("Qtd", min_value=0, value=pav["qtd"],
                               key=f"pqtd_{i}", label_visibility="collapsed")
        pav["area_unit"] = cols[2].number_input("Área unitária (m²)", min_value=0.0,
                               value=float(pav["area_unit"]), step=1.0,
                               key=f"parea_{i}", label_visibility="collapsed")
        if cols[3].button("🗑️", key=f"prem_{i}"):
            remover_pavimento(i)
            st.rerun()

    st.button("➕ Adicionar pavimento", on_click=adicionar_pavimento)

    # Calcula totais ao vivo
    area_edif = area_equiv = 0.0
    for pav in st.session_state.pavimentos:
        fator = PAVIMENTO_FACTORS.get(pav["nome"], 1.0)
        at = pav["qtd"] * pav["area_unit"]
        ae = at * fator
        area_edif  += at
        area_equiv += ae

    st.info(f"**Área da edificação:** {fmt_num(area_edif)} m²   |   **Área equivalente total:** {fmt_num(area_equiv)} m²")

    c1, c2 = st.columns(2)
    num_apts  = c1.number_input("Nº de apartamentos", min_value=1, value=28)
    area_apto = c2.number_input("Área de cada apartamento (m²)", min_value=1.0, value=150.0, step=1.0)

# ── Custos indiretos ──────────────────────────────────────────────────────────
with st.expander("💰 2ª etapa — Custos indiretos (%)", expanded=True):
    defaults_ind = {
        "adm_central": 2.0, "adm_local": 3.5, "mobilizacao": 1.5,
        "financeiras": 1.5, "riscos": 1.5, "terra": 0.5,
        "projetos": 4.0, "elevadores": 2.0,
    }
    indiretos_pct = {}
    cols_ind = st.columns(2)
    for idx, (key, label) in enumerate(PERCENTUAL_COST_FIELDS):
        col = cols_ind[idx % 2]
        indiretos_pct[key] = col.number_input(
            f"{label} (%)", min_value=0.0, value=defaults_ind.get(key, 0.0),
            step=0.1, key=f"ind_{key}"
        )
    terreno_valor = st.number_input("Custo do terreno (R$)", min_value=0.0, value=0.0, step=1000.0)

# ── Impostos / Comissão / Lucro ───────────────────────────────────────────────
with st.expander("📊 3ª etapa — Impostos, corretagem e lucro (%)", expanded=True):
    defaults_tax = {"pis": 0.65, "cofins": 3.0, "iss": 5.0, "irpj": 1.2, "csll": 1.08}
    impostos_pct = {}
    cols_tax = st.columns(2)
    for idx, (key, label) in enumerate(TAX_FIELDS):
        col = cols_tax[idx % 2]
        impostos_pct[key] = col.number_input(
            f"{label} (%)", min_value=0.0, value=defaults_tax.get(key, 0.0),
            step=0.01, key=f"tax_{key}"
        )
    c1, c2, c3 = st.columns(3)
    cub_tipo     = c1.selectbox("Tipo de CUB", list(CUB_OPTIONS.keys()), index=2)
    comissao_pct = c2.number_input("Comissão média (%)", min_value=0.0, value=5.0, step=0.1)
    lucro_pct    = c3.number_input("Lucro (%)", min_value=0.0, value=10.0, step=0.1)

    cub_valor = CUB_OPTIONS[cub_tipo]
    st.caption(f"CUB {cub_tipo} = {moeda(cub_valor)}/m²")

# ── Botão Calcular ────────────────────────────────────────────────────────────
st.divider()
if st.button("⚡ Calcular viabilidade", type="primary", use_container_width=True):
    if not cliente or not obra or not local:
        st.error("Preencha cliente, obra e local.")
    elif not st.session_state.pavimentos:
        st.error("Adicione pelo menos um pavimento.")
    else:
        pavimentos_calc = []
        for pav in st.session_state.pavimentos:
            fator = PAVIMENTO_FACTORS.get(pav["nome"], 1.0)
            at = pav["qtd"] * pav["area_unit"]
            ae = at * fator
            pavimentos_calc.append({
                "nome": pav["nome"], "qtd": pav["qtd"],
                "area_unit": pav["area_unit"], "fator": fator,
                "area_total": at, "area_equiv": ae,
            })

        dados = {
            "cliente": cliente, "obra": obra, "local": local,
            "pavimentos": pavimentos_calc,
            "cub_tipo": cub_tipo,
            "num_apts": num_apts, "area_apto": area_apto,
            "indiretos_pct": indiretos_pct,
            "terreno_valor": terreno_valor,
            "impostos_pct": impostos_pct,
            "comissao_pct": comissao_pct,
            "lucro_pct": lucro_pct,
        }
        try:
            r = calcular(dados)
            st.session_state.resultado = r
        except ValueError as e:
            st.error(str(e))

# ── Resultado ─────────────────────────────────────────────────────────────────
if "resultado" in st.session_state:
    r = st.session_state.resultado
    st.divider()
    st.subheader("📈 Resultado")

    viavel = r["situacao"] == "Viável"
    cor_badge = "green" if viavel else "red"
    icone = "✅" if viavel else "❌"

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Custo direto",        moeda(r["custo_direto"]))
    m2.metric("Custo total",         moeda(r["custo_total"]))
    m3.metric("Preço final de venda",moeda(r["preco_final"]))
    m4.metric("Preço/m² do apto",    moeda(r["preco_m2"]),
              delta=f"Limite: {moeda(LIMITE_VIABILIDADE)}/m²",
              delta_color="normal" if viavel else "inverse")

    if viavel:
        st.success(f"{icone} **Empreendimento VIÁVEL** — preço/m² de {moeda(r['preco_m2'])} está abaixo do limite de {moeda(LIMITE_VIABILIDADE)}/m²")
    else:
        st.error(f"{icone} **Empreendimento INVIÁVEL** — preço/m² de {moeda(r['preco_m2'])} supera o limite de {moeda(LIMITE_VIABILIDADE)}/m²")

    # ── Gráfico de pizza ─────────────────────────────────────────────────────
    st.subheader("🥧 Distribuição das áreas equivalentes")
    dados_pizza = [(p["nome"], p["area_equiv"]) for p in r["pavimentos"] if p["area_equiv"] > 0]
    if dados_pizza:
        try:
            import plotly.graph_objects as go
            nomes  = [d[0] for d in dados_pizza]
            values = [d[1] for d in dados_pizza]
            fig = go.Figure(go.Pie(
                labels=nomes, values=values,
                marker_colors=CHART_COLORS[:len(nomes)],
                textinfo="label+percent",
                hovertemplate="%{label}<br>%{value:.2f} m²<br>%{percent}<extra></extra>",
            ))
            fig.update_layout(margin=dict(t=10, b=10, l=10, r=10), height=360)
            st.plotly_chart(fig, use_container_width=True)
        except ImportError:
            # Fallback: tabela se plotly não estiver disponível
            import pandas as pd
            total_ae = sum(v for _, v in dados_pizza)
            rows = [{"Pavimento": n, "Área equivalente (m²)": fmt_num(v),
                     "%": fmt_pct(v/total_ae*100)} for n, v in dados_pizza]
            st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

    # ── Tabela de áreas ──────────────────────────────────────────────────────
    with st.expander("📐 Tabela de áreas por pavimento"):
        import pandas as pd
        rows = []
        for p in r["pavimentos"]:
            rows.append({
                "Pavimento":        p["nome"],
                "Qtd":              p["qtd"],
                "Área unitária":    fmt_num(p["area_unit"]) + " m²",
                "Fator":            p["fator"],
                "Área total":       fmt_num(p["area_total"]) + " m²",
                "Área equivalente": fmt_num(p["area_equiv"]) + " m²",
            })
        st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

    # ── Custos detalhados ────────────────────────────────────────────────────
    with st.expander("💸 Custos detalhados"):
        st.write(f"**Custo direto:** {moeda(r['custo_direto'])}")
        for label, d in r["indiretos"].items():
            st.write(f"- {label} ({fmt_pct(d['percentual'])}): {moeda(d['valor'])}")
        st.write(f"- Custo do terreno: {moeda(r['terreno_valor'])}")
        st.write(f"**Total indiretos:** {moeda(r['total_indiretos'])}")
        st.write(f"**Custo total:** {moeda(r['custo_total'])}")
        st.divider()
        for label, pct in r["impostos"].items():
            st.write(f"- {label}: {fmt_pct(pct)}")
        st.write(f"- Comissão média: {fmt_pct(r['comissao_pct'])}")
        st.write(f"- Lucro: {fmt_pct(r['lucro_pct'])}")
        st.write(f"**Total deduções:** {fmt_pct(r['total_deducoes_pct'])}")
        st.divider()
        st.write(f"**Preço final de venda:** {moeda(r['preco_final'])}")
        st.write(f"**Preço por apartamento:** {moeda(r['preco_apto'])}")
        st.write(f"**Preço/m² do apartamento:** {moeda(r['preco_m2'])}")

    # ── Botão PDF ────────────────────────────────────────────────────────────
    st.divider()
    if PDF_OK:
        pdf_bytes = gerar_pdf(r)
        st.download_button(
            label="📄 Baixar relatório em PDF",
            data=pdf_bytes,
            file_name="relatorio_viabilidade_cub.pdf",
            mime="application/pdf",
            use_container_width=True,
        )
    else:
        st.warning("Instale reportlab para habilitar o PDF: `pip install reportlab`")
