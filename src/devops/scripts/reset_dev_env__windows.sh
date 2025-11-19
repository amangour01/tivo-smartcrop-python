#!/bin/bash

echo "Remove existing virtual environment..."
rm -rf .venv

echo "Create new virtual environment using uv..."
uv venv .venv && source ".venv/Scripts/activate"

echo "Install project with Windows extras..."
uv pip install ".[windows]"

echo "Development environment setup complete!"