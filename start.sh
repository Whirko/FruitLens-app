#!/bin/sh
set -eu

cd -P -- "$(dirname -- "$0")"
if [ ! -x ./.venv-app/bin/python ]; then
    echo 'Установите FruitLens: python3.12 -m scripts.app install' >&2
    exit 1
fi
exec ./.venv-app/bin/python -m scripts.app start "$@"
