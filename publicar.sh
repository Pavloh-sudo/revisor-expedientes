#!/bin/sh
# En el servidor: respalda, actualiza y comprueba. Si algo falla, regresa a la versión anterior.
# Uso: ./publicar.sh [commit]
set -eu
cd "$(dirname "$0")"
dc="docker compose -f compose.prod.yaml"
antes=$(git rev-parse HEAD)

if [ -n "$($dc ps -q db)" ]; then
  mkdir -p respaldos
  $dc exec -T db pg_dump -U revisor -Fc revisor > "respaldos/$(date +%Y%m%d-%H%M%S).dump"
  ls -1t respaldos/*.dump | tail -n +8 | xargs -r rm --
fi

git fetch --quiet origin main
git checkout --quiet --detach "${1:-origin/main}"
if $dc up -d --build --wait --remove-orphans; then
  docker image prune -f > /dev/null
  echo "Publicado: $(git log -1 --format='%h %s')"
else
  $dc logs --tail 40 migrar web || true
  echo "Falló. Regresa a $antes" >&2
  git checkout --quiet --detach "$antes"
  $dc up -d --build --wait
  exit 1
fi
