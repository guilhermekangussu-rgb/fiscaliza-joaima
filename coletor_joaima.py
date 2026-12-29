import os
import time
import hashlib
import logging
from datetime import datetime
import requests
import psycopg2
from psycopg2.extras import execute_values

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)

# ==============================================================================
# CONFIGURAÇÕES VIA VARIÁVEIS DE AMBIENTE (GitHub Secrets)
# ==============================================================================
CODIGO_IBGE_JOAIMA = "3136009"
ANO = datetime.now().year
TRANSPARENCIA_API_KEY = os.getenv("TRANSPARENCIA_API_KEY", "")
DATABASE_URL = os.getenv("DATABASE_URL", "")


def gerar_hash(*campos) -> str:
    """Gera um hash SHA-256 único para impedir registros duplicados."""
    texto = "|".join("" if c is None else str(c).strip() for c in campos)
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()


def conectar_banco():
    if not DATABASE_URL:
        raise ValueError("Variável DATABASE_URL não configurada.")
    return psycopg2.connect(DATABASE_URL)


# ==============================================================================
# 1. COLETA: PORTAL DA TRANSPARÊNCIA FEDERAL (Transferências para Joaíma)
# ==============================================================================
def coletar_transferencias_federais(mes_ano_inicio: str, mes_ano_fim: str) -> list[dict]:
    if not TRANSPARENCIA_API_KEY:
        logging.warning("TRANSPARENCIA_API_KEY não definida. Pulando Portal Federal.")
        return []

    url = "https://api.portaldatransparencia.gov.br/api-de-dados/despesas/recursos-recebidos"
    headers = {
        "chave-api-dados": TRANSPARENCIA_API_KEY,
        "Accept": "application/json",
    }

    registros = []
    pagina = 1

    while True:
        params = {
            "codigoIBGE": CODIGO_IBGE_JOAIMA,
            "mesAnoInicio": mes_ano_inicio,
            "mesAnoFim": mes_ano_fim,
            "pagina": pagina,
        }
        try:
            resp = requests.get(url, headers=headers, params=params, timeout=30)
            resp.raise_for_status()
            dados = resp.json()
        except requests.RequestException as e:
            logging.error(f"Erro na página {pagina} (Portal Federal): {e}")
            break

        if not dados:
            break

        registros.extend(dados)
        if len(dados) < 15:
            break

        pagina += 1
        time.sleep(0.4)

    logging.info(f"Portal Federal: {len(registros)} registros coletados.")
    return registros


def salvar_receitas_postgres(conn, registros: list[dict]) -> None:
    if not registros:
        return

    valores = []
    for r in registros:
        ano_mes = str(r.get("anoMes", f"{ANO}01"))
        ano = int(ano_mes[:4]) if len(ano_mes) >= 4 else ANO
        mes = int(ano_mes[4:6]) if len(ano_mes) >= 6 else 1
        orgao = r.get("nomeOrgao") or ""
        programa = r.get("nomePrograma") or ""
        valor = float(r.get("valor") or 0.0)
        descricao = r.get("nomePessoa") or programa

        h = gerar_hash("PORTAL_FEDERAL", ano, mes, orgao, programa, valor, descricao)

        valores.append((
            "PORTAL_FEDERAL",
            ano,
            mes,
            orgao,
            programa,
            "Transferências Federais",
            descricao,
            0.0,
            valor,
            f"{ano}-{mes:02d}-01",
            h,
        ))

    sql = """
        INSERT INTO receitas (
            fonte_dados, ano, mes, orgao_repassador, programa,
            categoria_economica, descricao, valor_previsto,
            valor_arrecadado, data_registro, hash_origem
        )
        VALUES %s
        ON CONFLICT (hash_origem) DO NOTHING;
    """
    with conn.cursor() as cur:
        execute_values(cur, sql, valores, page_size=200)
    conn.commit()
    logging.info(f"Receitas processadas no PostgreSQL: {len(valores)} linhas.")


# ==============================================================================
# 2. EXECUÇÃO DOS ALERTAS AUTOMÁTICOS
# ==============================================================================
def executar_sql_alertas(conn, caminho_sql: str = "gerar_alertas.sql") -> None:
    if not os.path.exists(caminho_sql):
        logging.warning(f"Arquivo {caminho_sql} não encontrado.")
        return

    with open(caminho_sql, "r", encoding="utf-8") as f:
        script_sql = f.read()

    with conn.cursor() as cur:
        cur.execute(script_sql)
    conn.commit()
    logging.info("Regras de alerta executadas com sucesso.")


def main():
    logging.info(f"=== Iniciando pipeline automático para Joaíma/MG ({ANO}) ===")

    registros_fed = coletar_transferencias_federais(f"01/{ANO}", f"12/{ANO}")

    with conectar_banco() as conn:
        salvar_receitas_postgres(conn, registros_fed)
        executar_sql_alertas(conn, "gerar_alertas.sql")

    logging.info("=== Pipeline finalizado ===")


if __name__ == "__main__":
    main()
