#!/bin/sh
# Capture labeled Three.js demo images with an isolated simulator + MQTT stack.
# usage: collect.sh <name> <seed> <port> <count> [weights] [limit_s]
#   DATA_ROOT  output root (default C:/smart-factory-data/vision/threejs-train); writes <name>/captured
#   SIM_IMAGE  factory-simulator image (default: the pinned integration revision)
#   SIM_REPO   simulator checkout, for docker/mosquitto.conf
#   PYTHON     Python with playwright installed
# Run one capture at a time. Two headless browsers in parallel fell behind the line clock,
# and late captures showed neighbor chips over the product (see check.py).
set -e
name=$1; seed=$2; port=$3; count=$4
weights=${5:-"{scratch: 1.0, dent: 1.0, contamination: 1.0}"}; limit=${6:-3600}
DATA_ROOT=${DATA_ROOT:-C:/smart-factory-data/vision/threejs-train}
SIM_IMAGE=${SIM_IMAGE:-factory-simulator:ee5654d6e2901572d47314d7f75a91e3a326c0b1}
SIM_REPO=${SIM_REPO:-C:/smart-factory/smart-factory-simulator}
PYTHON=${PYTHON:-python}
here=$(cd "$(dirname "$0")" && pwd)
D=$DATA_ROOT/$name
mkdir -p "$D/captured"
# spawn_period_s 2.0 is the demo default: one chip in the 0.16 m camera field.
cat > "$D/capture.yaml" <<YAML
seed: $seed
line:
  spawn_period_s: 2.0
defects:
  p_min: 0.6
  p_max: 0.6
  type_weights: $weights
YAML
docker network create sf-$name >/dev/null
MSYS_NO_PATHCONV=1 docker run -d --name sf-$name-mqtt --network sf-$name --network-alias mosquitto \
  -v "$SIM_REPO/docker/mosquitto.conf:/mosquitto/config/mosquitto.conf:ro" eclipse-mosquitto:2.1.2-alpine >/dev/null
MSYS_NO_PATHCONV=1 docker run -d --name sf-$name-sim --network sf-$name -p 127.0.0.1:$port:8000 \
  -e MQTT_URL=mqtt://mosquitto:1883 -e IMAGE_ROOT=/data -e FSIM_CONFIG=/cfg/capture.yaml \
  -v "$D/captured:/data" -v "$D/capture.yaml:/cfg/capture.yaml:ro" "$SIM_IMAGE" >/dev/null
trap 'docker rm -f sf-$name-sim sf-$name-mqtt >/dev/null; docker network rm sf-$name >/dev/null' EXIT
until curl -sf localhost:$port/healthz >/dev/null; do sleep 2; done
"$PYTHON" "$here/drive_page.py" http://localhost:$port "$D/captured/ground_truth/products.jsonl" "$count" "$limit" | tail -1
"$PYTHON" "$here/check.py" "$D/captured"
