import asyncio
from ollama import AsyncClient

async def main():
    client = AsyncClient(host="http://localhost:11434")
    succes = 0

    for i in range(1, 11):
        try:
            resultat = await client.generate(
                model="qwen2.5-coder:3b",
                prompt="Réponds uniquement par OK.",
                stream=False,
                keep_alive="10m"
            )
            print(f"Test {i}/10 : OK")
            succes += 1

        except Exception as e:
            print(f"Test {i}/10 : ERREUR - {e}")

    print(f"\nBILAN : {succes}/10 appels réussis")

asyncio.run(main())
