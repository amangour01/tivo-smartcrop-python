#!/bin/bash

echo "Remove existing virtual environment..."
rm -rf .venv

echo "Create new virtual environment using uv..."
uv venv .venv && source .venv/bin/activate

echo "Install project with Windows extras..."
uv pip install ".[linux]"

echo "Development environment setup complete!"
