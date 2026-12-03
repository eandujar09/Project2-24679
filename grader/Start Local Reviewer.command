#!/bin/zsh
set -eu
cd -- "$(dirname -- "$0")/.."
if ! command -v uv >/dev/null; then
  print 'Install uv first. See grader/README.md for the setup steps.'
  exit 1
fi
print 'When Studio is ready, open http://127.0.0.1:7861/ in your browser.'
exec uv run --no-project --python 3.12 --with-requirements requirements-reviewer.txt -m grader
