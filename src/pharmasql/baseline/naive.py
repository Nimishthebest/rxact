# src/pharmasql/baseline/naive.py
"""Naive text-to-SQL baseline: database schema + question -> LLM -> SQL. No semantic layer."""

import re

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
    reply = chain.invoke({"schema": schema, "question": question})
    return strip_fences(_text(reply))


def strip_fences(text: str) -> str:
    """Models often wrap SQL in ```sql ... ``` despite being told not to. Keep only the SQL."""
    match = re.search(r"```(?:sql)?\s*(.*?)```", text, flags=re.DOTALL | re.IGNORECASE)
    if match:
        sql = match.group(1)
    else:  # an unmatched fence at either end, e.g. SQL followed by a stray closing ```
        sql = re.sub(r"^\s*```(?:sql)?", "", text, flags=re.IGNORECASE)
        sql = re.sub(r"```\s*$", "", sql)
    return sql.strip().rstrip(";").strip()


def _text(reply) -> str:
    """AIMessage.content is a string, or a list of content blocks; return just the text."""
    content = reply.content
    if isinstance(content, str):
        return content
    return "".join(b.get("text", "") if isinstance(b, dict) else str(b) for b in content)