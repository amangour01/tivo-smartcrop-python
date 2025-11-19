#!/bin/bash

# Script to run formatting and linting tools from project root

echo "Running Prettier for JavaScript/TypeScript/CSS/YAML/Markdown files..."
npx prettier@3.2 --write "**/*.{js,mjs,ts,jsx,tsx,vue,css,scss,sass,yml,yaml,md}"

echo "Running Black Python formatter..."
uv pip install black
black . --skip-string-normalization --line-length=99

echo "Running Ruff Python linter and saving report..."
uv pip install ruff
ruff check . > ruff-report.txt
echo "Report saved here: <<ruff-report.txt>>"

echo "Running bandit check..."
uv pip install bandit
bandit -r src/ -f txt -o bandit-report.txt
echo "Report saved here: <<bandit-report.txt>>"

echo "Running Python utility script for docstring check..."
python -m src.utils.utils
echo "Report saved here: <<docstring_check.txt>>"

echo "All tasks completed!"
echo "Review reports, and then take the required action!"