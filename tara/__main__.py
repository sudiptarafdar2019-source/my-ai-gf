import asyncio, logging, sys
from .config import Settings

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
for noisy in ("httpx", "telethon", "aiohttp"):
    logging.getLogger(noisy).setLevel(logging.WARNING)
cmd = sys.argv[1] if len(sys.argv) > 1 else "help"
if cmd == "run":
    from .app import run
    asyncio.run(run())
elif cmd == "setup":
    from .setup import MAIN, ask
    ask(MAIN, only_missing="--missing" in sys.argv)
elif cmd == "telegram":
    from .setup import TELEGRAM, ask
    ask(TELEGRAM, only_missing="--missing" in sys.argv)
elif cmd == "telegram-login":
    from .telegram import login
    asyncio.run(login())
elif cmd == "check":
    from .check import check
    asyncio.run(check())
elif cmd == "practice":
    from .simulate import main
    asyncio.run(main())
elif cmd in ("migrate", "backup"):
    from .store import Store
    Settings.data.mkdir(parents=True, exist_ok=True)
    store = Store(Settings.data / "tara.db")      # opening it runs the migrations
    if cmd == "migrate":
        store.seed()
        print(f"Database is at version {store.version()}.")
    else:
        print(store.backup(sys.argv[2] if len(sys.argv) > 2 else None))
else:
    print("Commands: run, setup, telegram, telegram-login, check, practice, migrate, backup")
