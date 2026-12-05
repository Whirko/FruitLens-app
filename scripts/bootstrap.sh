#!/bin/bash
# Called under the launcher's exclusive lock, from the application root.
set -euo pipefail
export PYTHONNOUSERSITE=1
export PIP_CACHE_DIR="${PIP_CACHE_DIR:-$PWD/.cache/pip}"
export npm_config_cache="${npm_config_cache:-$PWD/.cache/npm}"
base="$PWD/.local/runtimes"
py="$PWD/.venv-app/bin/python"
mkdir -p "$base"
work=$(mktemp -d "$base/.install-XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
printf '\nПодготовка FruitLens %s\n' "$(date -Is)"

fetch_runtime() {
    local name=$1 url=$2 sha=$3 target="$base/$1"
    if [[ $(uname -s)-$(uname -m) != Linux-x86_64 ]]; then
        echo 'Автоматическая загрузка рантаймов поддерживается в Linux x86-64.' >&2
        exit 1
    fi
    echo "Загрузка $name"
    curl --fail --location --silent --show-error --retry 3 --connect-timeout 20 \
        --proto '=https' --proto-redir '=https' "$url" -o "$work/archive"
    printf '%s  %s\n' "$sha" "$work/archive" | sha256sum --check --status || {
        echo "Контрольная сумма SHA-256 для $name отличается." >&2; exit 1;
    }
    mkdir "$work/$name"
    tar -xf "$work/archive" --strip-components=1 -C "$work/$name"
    mv -T -- "$work/$name" "$target"
}

if [[ ! -x "$py" ]] || ! "$py" -I -c 'import sys, pip; sys.exit(sys.version_info[:2] != (3, 12) or sys.prefix == sys.base_prefix)'; then
    python_name=cpython-3.12.16-20261201
    python="$base/$python_name/bin/python3.12"
    if [[ ! -x "$python" ]]; then
        fetch_runtime "$python_name" \
            'https://github.com/astral-sh/python-build-standalone/releases/download/20261201/cpython-3.12.16%2B20261201-x86_64-unknown-linux-gnu-install_only_stripped.tar.gz' \
            '9c494efad4224aa6f6ed2e0083ff26abd2a743c6698451fd99758974b453a617'
    fi
    if [[ -e .venv-app || -L .venv-app ]]; then
        backup=$(mktemp -d .local/previous-env-XXXXXXXX)
        mv -- .venv-app "$backup/"
        echo "Предыдущее несовместимое окружение сохранено в $backup."
    fi
    "$python" -m venv .venv-app
fi

node_name=node-v22.23.5-linux-x64
if [[ -x "$base/$node_name/bin/node" ]]; then
    export PATH="$base/$node_name/bin:$PATH"
elif [[ $(node --version 2>/dev/null || true) != v22.23.5 || $(npm --version 2>/dev/null || true) != 10.9.9 ]]; then
    fetch_runtime "$node_name" "https://nodejs.org/dist/v22.23.5/$node_name.tar.xz" \
        'cdeb8670a0c81f51b4dc4ac61919f9b1ad917b304bf8221eb939570663d240f8'
    export PATH="$base/$node_name/bin:$PATH"
fi
"$py" -m scripts.app _install_environment
