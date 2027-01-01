# Backend: data, research and local demo

Nothing in this folder is served. `.assetsignore` and the Pages workflow leave it out.
The SC kit stays beside the repository. Its data files are never copied in here.

```bash
backend/tests/run.sh /path/to/SC          # every test, about 50 seconds
backend/demo/demo.sh /path/to/SC          # http://127.0.0.1:8787, password demo-password
cd backend && python3 -m sc.jobs list     # sources, and what each one needs
python3 -m sc.jobs run all --dry-run      # reads public sources, writes nothing
```

Needs Python 3.10+, numpy, Node 18+, Postgres 15+ server binaries, and Playwright for the browser tests.

| Folder | What is in it |
|---|---|
| `migrations/` | 001 to 004. Additive. Not applied to any real project. |
| `sql/` | Compatibility check, disable and enable scripts, local fixture |
| `proposed/` | Closes direct reads of paid columns. Not a migration yet. |
| `sc/` | Source adapters, jobs, biotech rules, audit, research |
| `demo/` | Local database, seed data, web server with test sign-in and checkout |
| `seed/` | Overrides taken out of the pages, waiting for evidence |
| `legacy/` | Old patch scripts. Do not run them. |
| `tests/` | Worker, database, contract and browser tests |

Start with [HANDOFF.md](docs/HANDOFF.md), then [DELIVERY.md](docs/DELIVERY.md) for results and the file list.
