import asyncio
from ollama import AsyncClient
from fastmcp import Client
from fastmcp.client.transports import StdioTransport

from agent.agent import (
    BASE_DIR,
    SERVEUR_MCP,
    executer_sql_avec_correction
)


async def main():
    question = "Combien de logements ont une classe DPE C ?"

    client_ollama = AsyncClient()

    transport = StdioTransport(
        command="python",
        args=[str(SERVEUR_MCP)],
        cwd=str(BASE_DIR)
    )

    async with Client(transport) as client_mcp:

        resultat = await executer_sql_avec_correction(
            client_ollama,
            client_mcp,
            question,
            requete_initiale="""
                SELECT COUNT(*) AS nombre_logements
                FROM logements
                WHERE classe_dpe = 'C'
            """
        )

        print("\n========== RÉSULTAT FINAL ==========")
        print(resultat)


asyncio.run(main())