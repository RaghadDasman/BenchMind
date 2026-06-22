import asyncio, os, sys
from dotenv import load_dotenv
from pathlib import Path
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
load_dotenv(Path(__file__).parent.parent / ".env")

RUN_ID = "ad439767-078a-4705-8533-71429fa1ef20"

async def main():
    import asyncpg
    conn = await asyncpg.connect(
        os.getenv("DATABASE_URL","").replace("postgresql+asyncpg","postgresql")
    )

    # Check is_error and error_message
    errs = await conn.fetch(
        "SELECT is_error, error_message, output, latency_ms "
        "FROM evaluation_results WHERE run_id=$1 LIMIT 5",
        RUN_ID
    )
    print("Sample results:")
    for r in errs:
        print(f"  is_error={r['is_error']}  latency={r['latency_ms']}ms"
              f"  output={repr((r['output'] or '')[:50])}"
              f"  err={r['error_message']}")

    # Check rouge evaluator directly
    print()
    print("Testing rouge evaluator on empty string:")
    sys.path.insert(0, str(Path(__file__).parent.parent))
    from app.evaluators.registry import _REGISTRY
    rouge1 = _REGISTRY["rouge1"]()
    import asyncio as aio
    score, _, _ = aio.get_event_loop().run_until_complete(
        rouge1.evaluate("", "Google hired 4chan creator", {})
    )
    print(f"  rouge1('', reference) = {score}")

    await conn.close()

asyncio.run(main())
