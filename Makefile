# OrtesisLab: comandos para instalar, ejecutar y verificar el repositorio.
# Funciona en Windows (make de Chocolatey/MinGW) y en Linux/macOS.
#
#   make install     crea .venv, instala el paquete con dependencias de desarrollo y las de la web
#   make run         compila la web si falta y arranca el servidor (abre el navegador)
#   make test        pruebas de Python
#   make check       pruebas + reglas de importacion + tipos de la web

PYTHON ?= python
PORT   ?= 8765
OUT    ?= salida

ifeq ($(OS),Windows_NT)
VENV_PY := .venv/Scripts/python.exe
else
VENV_PY := .venv/bin/python
endif

PY_STAMP  := .venv/.ortesislab-installed
WEB_STAMP := web/node_modules/.ortesislab-installed
WEB_DIST  := web/dist/index.html
WEB_SRC  := $(wildcard web/src/*.ts web/src/*.tsx web/src/*.css web/src/*/*.ts web/src/*/*.tsx) web/index.html web/package.json web/vite.config.ts

.DEFAULT_GOAL := help
.PHONY: help install install-py install-web web run run-dev batch test lint types check clean

help:
	@echo Comandos disponibles:
	@echo   make install    - crea .venv e instala dependencias de Python y de la web
	@echo   make web        - compila la interfaz (web/dist)
	@echo   make run        - compila la web si hace falta y arranca el servidor [PORT=$(PORT)]
	@echo   make run-dev    - igual que run, sin abrir el navegador
	@echo   make batch      - procesa un lote: make batch LOTE=lote.json [OUT=salida]
	@echo   make test       - pruebas de Python (pytest)
	@echo   make lint       - reglas de importacion entre paquetes (import-linter)
	@echo   make types      - comprobacion de tipos de la web (tsc)
	@echo   make check      - test + lint + types
	@echo   make clean      - borra cachés y la compilacion de la web

# --------------------------------------------------------------- instalacion
install: install-py install-web

install-py: $(PY_STAMP)

# El sello evita reinstalar mientras pyproject.toml no cambie.
$(PY_STAMP): pyproject.toml
	$(PYTHON) -m venv .venv
	$(VENV_PY) -m pip install --upgrade pip
	$(VENV_PY) -m pip install -e ".[dev]"
	$(VENV_PY) -c "import pathlib; pathlib.Path('$(PY_STAMP)').touch()"

install-web: $(WEB_STAMP)

$(WEB_STAMP): web/package.json
	npm --prefix web install
	$(PYTHON) -c "import pathlib; pathlib.Path('$(WEB_STAMP)').touch()"

# ----------------------------------------------------------------- ejecucion
web: $(WEB_DIST)

$(WEB_DIST): $(WEB_STAMP) $(WEB_SRC)
	npm --prefix web run build

run: $(PY_STAMP) $(WEB_DIST)
	$(VENV_PY) -m server.startup --port $(PORT)

run-dev: $(PY_STAMP) $(WEB_DIST)
	$(VENV_PY) -m server.startup --port $(PORT) --no-browser

batch: $(PY_STAMP)
ifndef LOTE
	$(error Indica el lote: make batch LOTE=lote.json)
endif
	$(VENV_PY) -m cli.batch "$(LOTE)" --out-dir "$(OUT)"

# -------------------------------------------------------------- verificacion
test: $(PY_STAMP)
	$(VENV_PY) -m pytest -q

lint: $(PY_STAMP)
	$(VENV_PY) -c "from importlinter.cli import lint_imports_command; lint_imports_command()"

types: $(WEB_STAMP)
	npm --prefix web run typecheck

check: test lint types

# ------------------------------------------------------------------ limpieza
clean:
	$(PYTHON) -c "import shutil, pathlib; [shutil.rmtree(p, ignore_errors=True) for p in ['web/dist', '.pytest_cache', '.import_linter_cache', '.ruff_cache']]; [shutil.rmtree(p, ignore_errors=True) for p in pathlib.Path('.').rglob('__pycache__') if '.venv' not in p.parts and 'node_modules' not in p.parts]"
