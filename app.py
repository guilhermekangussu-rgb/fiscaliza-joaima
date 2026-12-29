import os
import pandas as pd
import psycopg2
import streamlit as st
from datetime import datetime

# ==============================================================================
# CONFIGURAÇÃO DA PÁGINA
# ==============================================================================
st.set_page_config(
    page_title="Fiscaliza Joaíma - Transparência Pública",
    page_icon="🏛️",
    layout="wide",
)

def formatar_brl(valor: float) -> str:
    """Formata número float para moeda brasileira (R$)."""
    if pd.isna(valor):
        return "R$ 0,00"
    return f"R$ {valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


# ==============================================================================
# CONEXÃO E CONSULTAS AO POSTGRESQL (COM CACHE DE 10 MINUTOS)
# ==============================================================================
def get_database_url() -> str:
    # Lê de st.secrets (Streamlit Cloud) ou de variável de ambiente local
    if "DATABASE_URL" in st.secrets:
        return st.secrets["DATABASE_URL"]
    return os.getenv("DATABASE_URL", "")


@st.cache_data(ttl=600)
def carregar_dados(query: str, params: tuple = ()) -> pd.DataFrame:
    db_url = get_database_url()
    if not db_url:
        st.error("Variável `DATABASE_URL` não configurada.")
        return pd.DataFrame()

    with psycopg2.connect(db_url) as conn:
        return pd.read_sql_query(query, conn, params=params)


# ==============================================================================
# BARRA LATERAL (FILTROS)
# ==============================================================================
st.sidebar.title("🏛️ Fiscaliza Joaíma")
st.sidebar.caption("Painel de controle social — Joaíma/MG")

ano_atual = datetime.now().year
ano_selecionado = st.sidebar.selectbox(
    "Exercício (Ano)",
    options=[ano_atual, ano_atual - 1, ano_atual - 2],
    index=0,
)

if st.sidebar.button("🔄 Atualizar dados agora"):
    st.cache_data.clear()
    st.rerun()

st.sidebar.markdown("---")
st.sidebar.markdown(
    "**Fontes:** Portal da Transparência Federal, TCE-MG e portais oficiais de Joaíma."
)

# ==============================================================================
# CABEÇALHO E INDICADORES PRINCIPAIS (KPIs)
# ==============================================================================
st.title(f"📊 Transparência e Gastos — Joaíma/MG ({ano_selecionado})")

df_kpi_rec = carregar_dados(
    "SELECT COALESCE(SUM(valor_arrecadado), 0) AS total FROM receitas WHERE ano = %s;",
    (ano_selecionado,),
)
df_kpi_emp = carregar_dados(
    """
    SELECT
        COALESCE(SUM(valor_empenhado), 0) AS empenhado,
        COALESCE(SUM(valor_liquidado), 0) AS liquidado,
        COALESCE(SUM(valor_pago), 0) AS pago
    FROM empenhos
    WHERE ano = %s;
    """,
    (ano_selecionado,),
)
df_kpi_alertas = carregar_dados(
    "SELECT COUNT(*) AS total FROM alertas WHERE severidade IN ('ALTA', 'MEDIA');"
)

total_receitas = float(df_kpi_rec["total"].iloc[0]) if not df_kpi_rec.empty else 0.0
total_empenhado = float(df_kpi_emp["empenhado"].iloc[0]) if not df_kpi_emp.empty else 0.0
total_pago = float(df_kpi_emp["pago"].iloc[0]) if not df_kpi_emp.empty else 0.0
qtd_alertas = int(df_kpi_alertas["total"].iloc[0]) if not df_kpi_alertas.empty else 0

col1, col2, col3, col4 = st.columns(4)
col1.metric("Receitas / Transferências", formatar_brl(total_receitas))
col2.metric("Despesas Empenhadas", formatar_brl(total_empenhado))
col3.metric("Despesas Pagas", formatar_brl(total_pago))
col4.metric("Alertas (Alta/Média)", f"{qtd_alertas}")

st.markdown("---")

# ==============================================================================
# ABAS DO APLICATIVO
# ==============================================================================
aba_receitas, aba_despesas, aba_fornecedores, aba_alertas = st.tabs([
    "💰 Receitas",
    "📉 Despesas por Área",
    "🏢 Ranking de Fornecedores",
    "🚨 Alertas de Anomalias",
])

# --- ABA 1: RECEITAS ---
with aba_receitas:
    st.subheader("Receitas e Transferências Federais por Programa")
    df_rec = carregar_dados(
        """
        SELECT
            mes,
            COALESCE(orgao_repassador, 'Não informado') AS orgao,
            COALESCE(programa, 'Outros') AS programa,
            SUM(valor_arrecadado) AS total
        FROM receitas
        WHERE ano = %s
        GROUP BY mes, orgao, programa
        ORDER BY total DESC;
        """,
        (ano_selecionado,),
    )

    if df_rec.empty:
        st.info(f"Nenhuma receita registrada para {ano_selecionado} até o momento.")
    else:
        por_mes = df_rec.groupby("mes")["total"].sum().reset_index()
        st.bar_chart(por_mes, x="mes", y="total")

        df_rec_exib = df_rec.copy()
        df_rec_exib["total"] = df_rec_exib["total"].apply(formatar_brl)
        st.dataframe(df_rec_exib, use_container_width=True, hide_index=True)

# --- ABA 2: DESPESAS POR ÁREA ---
with aba_despesas:
    st.subheader("Para onde foi o dinheiro (por função)")
    df_desp = carregar_dados(
        """
        SELECT
            COALESCE(funcao, 'Não classificada') AS area,
            SUM(valor_empenhado) AS empenhado,
            SUM(valor_liquidado) AS liquidado,
            SUM(valor_pago) AS pago
        FROM empenhos
        WHERE ano = %s
        GROUP BY area
        ORDER BY pago DESC;
        """,
        (ano_selecionado,),
    )

    if df_desp.empty:
        st.info(f"Nenhuma despesa registrada para {ano_selecionado} até o momento.")
    else:
        st.bar_chart(df_desp, x="area", y="pago")

        df_desp_exib = df_desp.copy()
        for col in ["empenhado", "liquidado", "pago"]:
            df_desp_exib[col] = df_desp_exib[col].apply(formatar_brl)
        st.dataframe(df_desp_exib, use_container_width=True, hide_index=True)

# --- ABA 3: RANKING DE FORNECEDORES ---
with aba_fornecedores:
    st.subheader("Top 20 Fornecedores que mais receberam")
    busca = st.text_input("Buscar fornecedor por nome ou CNPJ/CPF:")

    df_forn = carregar_dados(
        """
        SELECT
            f.razao_social AS fornecedor,
            f.documento,
            COUNT(e.id) AS qtd_empenhos,
            SUM(e.valor_pago) AS total_pago
        FROM empenhos e
        JOIN fornecedores f ON f.id = e.fornecedor_id
        WHERE e.ano = %s
        GROUP BY f.id, f.razao_social, f.documento
        ORDER BY total_pago DESC
        LIMIT 100;
        """,
        (ano_selecionado,),
    )

    if df_forn.empty:
        st.info("Nenhum pagamento a fornecedores registrado para este ano.")
    else:
        if busca:
            filtro = (
                df_forn["fornecedor"].str.contains(busca, case=False, na=False)
                | df_forn["documento"].str.contains(busca, case=False, na=False)
            )
            df_forn = df_forn[filtro]

        df_forn_exib = df_forn.head(20).copy()
        df_forn_exib["total_pago"] = df_forn_exib["total_pago"].apply(formatar_brl)
        st.dataframe(df_forn_exib, use_container_width=True, hide_index=True)

# --- ABA 4: ALERTAS DE ANOMALIAS ---
with aba_alertas:
    st.subheader("Alertas Automáticos de Fiscalização")
    filtro_sev = st.multiselect(
        "Filtrar por severidade",
        options=["ALTA", "MEDIA", "BAIXA"],
        default=["ALTA", "MEDIA"],
    )

    df_alertas = carregar_dados(
        """
        SELECT
            severidade,
            tipo_alerta,
            titulo,
            descricao,
            detectado_em
        FROM alertas
        ORDER BY detectado_em DESC
        LIMIT 50;
        """
    )

    if df_alertas.empty:
        st.success("Nenhum alerta detectado até o momento.")
    else:
        df_alertas = df_alertas[df_alertas["severidade"].isin(filtro_sev)]
        for _, row in df_alertas.iterrows():
            icone = "🔴" if row["severidade"] == "ALTA" else ("🟠" if row["severidade"] == "MEDIA" else "🟡")
            with st.expander(f"{icone} [{row['severidade']}] {row['titulo']}"):
                st.write(row["descricao"])
                st.caption(f"Tipo: `{row['tipo_alerta']}` | Detectado em: {row['detectado_em']}")
