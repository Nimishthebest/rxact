# src/pharmasql/baseline/naive.py
"""Naive text-to-SQL baseline: database schema + question -> LLM -> SQL. No semantic layer."""

from langchain_core.prompts import ChatPromptTemplate

SYSTEM = """You are an expert analyst writing DuckDB SQL.
Return ONLY the SQL query, no explanation.
Database schema:
{schema}"""


def describe_schema(con) -> str:
    # 1. Ask DuckDB for every column of every table
    rows = con.execute(
        "SELECT table_name, column_name, data_type "
        "FROM information_schema.columns "
        "ORDER BY table_name, ordinal_position"
    ).fetchall()

    # 2. Group the columns by table:  {"rx_weekly": ["trx BIGINT", ...], "hcp_master": [...]}
    tables = {}
    for table, column, dtype in rows:
        if table not in tables:
            tables[table] = []
        tables[table].append(f"{column} {dtype}")

    # 3. One line per table, joined with newlines
    return "\n".join(f"{table}({', '.join(cols)})" for table, cols in tables.items())


def generate_sql(question: str, schema: str, model) -> str:
    prompt = ChatPromptTemplate.from_messages([
        ("system", SYSTEM),
        ("human", "{question}"),
    ])
    chain = prompt | model
    # TODO: invoke the chain with schema and question, take .content
    # TODO: strip ```sql ... ``` fences if present, then return the SQL
    ...