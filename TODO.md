---
this_file: TODO.md
---

# TODO

## Local verification

From this checkout, use the host source until twat 3 is published.

```bash
export PYTHONPATH="$PWD/../../../src:$PWD/src"
uvx hatch test
```

If Hatch cannot create its environment, use an existing test environment with
the plugin installed. The sandbox blocks the local socket used by pytest-rerunfailures.

```bash
python -m pytest -p no:rerunfailures
```
