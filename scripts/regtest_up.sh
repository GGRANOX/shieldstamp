#!/usr/bin/env bash
# Start a private Zcash regtest network with three separate zcashd nodes:
#   miner     produces blocks, acts as faucet          RPC 127.0.0.1:18362
#   lab       the researcher's wallet (makes stamps)    RPC 127.0.0.1:18332
#   verifier  an independent node with txindex, no keys RPC 127.0.0.1:18342
# All network upgrades up to NU6.1 are active from block 1, so Orchard works.
# The RPC credentials below are for this throwaway local chain only.
set -euo pipefail
IMAGE=${ZCASHD_IMAGE:-electriccoinco/zcashd:v6.20.0}
ROOT=${SS_REGTEST_DIR:-$HOME/.shieldstamp-regtest}
NET=shieldstamp-net
NODES="miner lab verifier"

docker network inspect $NET >/dev/null 2>&1 || docker network create $NET >/dev/null

start_node() {
  local name=$1 port=$2
  docker rm -f "ss-$name" >/dev/null 2>&1 || true
  rm -rf "$ROOT/$name" && mkdir -p "$ROOT/$name"
  cat > "$ROOT/$name/zcash.conf" <<CONF
regtest=1
server=1
txindex=1
rpcuser=stamp
rpcpassword=regtest-only
rpcallowip=0.0.0.0/0
rpcbind=0.0.0.0
rpcport=18232
listen=1
experimentalfeatures=1
i-am-aware-zcashd-will-be-replaced-by-zebrad-and-zallet-in-2025=1
nuparams=5ba81b19:1
nuparams=76b809bb:1
nuparams=2bb40e60:1
nuparams=f5b9230b:1
nuparams=e9ff75a6:1
nuparams=c2d6d0b4:1
nuparams=c8e71055:1
nuparams=4dec4df0:1
CONF
  for peer in $NODES; do
    [ "$peer" != "$name" ] && echo "addnode=ss-$peer:18344" >> "$ROOT/$name/zcash.conf"
  done
  chown -R 2001:2001 "$ROOT/$name" 2>/dev/null || chmod -R a+rwX "$ROOT/$name"
  docker run -d --restart unless-stopped --name "ss-$name" --network $NET -p "127.0.0.1:$port:18232" \
    -v "$ROOT/$name:/srv/zcashd/.zcash" --entrypoint zcashd "$IMAGE" -printtoconsole >/dev/null
}

start_node lab 18332
start_node verifier 18342
start_node miner 18362

for n in $NODES; do
  until docker exec "ss-$n" zcash-cli getblockcount >/dev/null 2>&1; do sleep 1; done
done
echo "nodes up"
python3 "$(dirname "$0")/bootstrap.py"
