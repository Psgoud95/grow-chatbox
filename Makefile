# Groww MF Answers — developer shortcuts (Windows / PowerShell friendly).
#
# Python and Node are not on PATH on the build machine; override with:
#   make PY="C:/Users/you/AppData/Local/Programs/Python/Python312/python.exe" test
PY ?= python
NPM ?= npm

.PHONY: help install ingest chunk index build-index api web dev eval test test-cov lint demo smoke clean

help:
	@echo "install     install Python + web dependencies"
	@echo "ingest      download (if needed) and extract the five allow-listed pages"
	@echo "chunk       rebuild chunks + chunk QA"
	@echo "index       embed chunks into Chroma (idempotent)"
	@echo "api         serve FastAPI on 127.0.0.1:8000"
	@echo "web         build the React UI into web/dist"
	@echo "dev         run Vite dev server (proxies /api to :8000)"
	@echo "eval        run the golden-set evaluation"
	@echo "test        run pytest"
	@echo "lint        syntax-check Python sources"
	@echo "demo        scripted API demo (server must be running)"
	@echo "smoke       retrieval + end-to-end smoke scripts"
	@echo "clean       remove caches and build output (keeps Data/raw)"

install:
	$(PY) -m pip install -r requirements.txt
	cd web && $(NPM) install

ingest:
	$(PY) -m app.ingest.loader --offline
	$(PY) -m app.ingest.chunker
	$(PY) -m app.ingest.chunk_qa

chunk: ingest

index:
	$(PY) -m app.ingest.indexer

build-index: ingest index

api:
	$(PY) -m uvicorn app.main:app --host 127.0.0.1 --port 8000

web:
	cd web && $(NPM) run build

dev:
	cd web && $(NPM) run dev

eval: build-index
	$(PY) scripts/build_golden_set.py
	$(PY) -m app.eval.run_eval

test:
	$(PY) -m pytest -q

test-cov:
	$(PY) -m pytest -q --cov=app --cov-report=term-missing

lint:
	$(PY) -m compileall -q app scripts tests

demo:
	$(PY) scripts/demo.py

smoke:
	$(PY) scripts/retrieval_smoke.py
	$(PY) scripts/ask_smoke.py

clean:
	$(PY) -c "import shutil,pathlib; [shutil.rmtree(p, ignore_errors=True) for p in ('web/dist','.pytest_cache','.coverage','htmlcov')]; [shutil.rmtree(p, ignore_errors=True) for p in pathlib.Path('app').rglob('__pycache__')]"
