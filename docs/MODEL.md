# YOLOv8 model: data, training and results

Images, labels, weights and results stay under `C:\smart-factory-data\vision` and are
not committed. This file records how the deployed model was made and how to check it.

The deployed weights are published as the GitHub release
[`model-threejs-adaptation-v1`](https://github.com/smart-factory-study/smart-factory-vision-inspection/releases/tag/model-threejs-adaptation-v1):
`vision-model-threejs-adaptation-v1.zip` holds `best.pt` and `best_int8_openvino_model/`
(sha256 `00f8c98e2b076ea090470f87b9e15344a847fe7170dfc933b2fa5b931d3d4fd5`).
Training images and experiment records are not released.

## Deployed model

- Checkpoint: `threejs-adaptation-v1\train\weights\best.pt` (YOLOv8n, imgsz 416,
  classes scratch, dent, contamination)
- Detector: OpenVINO INT8 export in `threejs-adaptation-v1\export-int8\best_int8_openvino_model`
- Decision: top-confidence box at conf 0.25; a defect counts as matched when the class
  is right and IoU with the ground-truth box is at least 0.5

## Training chain

Each step fine-tunes the previous best checkpoint. Every training split mixes a sample
of the Gazebo varied-v1 set so the model keeps the Gazebo classes.

1. `yolov8-varied-v1`: Gazebo varied scenes (simulator `gazebo/capture.py`, profile `varied`).
2. `bright-chip-adaptation-v1`: Gazebo `bright-chip` normal/scratch pairs.
3. `threejs-adaptation-v1`: Three.js demo captures (seeds 880001 and 880101), 10 epochs,
   AdamW lr0 0.00035, mosaic off.

`threejs-adaptation-v2` repeated step 3 with clean captures (below). It was not
deployed because it did not beat v1 on every class.

## Three.js captures

`tools/threejs_capture/collect.sh` runs an isolated simulator and MQTT stack, keeps the
demo page open in headless Chrome and writes images and ground truth to
`threejs-train/<name>/captured`. `check.py` reports late and neighbor frames.

The capture camera moves the product to the inspection point but renders the whole
scene. Two conditions put other chips into the frame:

- spawn period below the demo default of 2.0 s (at 0.75 s the chips nearly touch), and
- a browser slower than the line clock, so later chips reach the inspection point
  before the capture.

Captures made at 0.75 s (`threejs-train/train-v1`, `val-v1`, `demo/threejs-fresh-v1`,
`demo/threejs-dev-v1`, `demo/scratch-domain-study-v1`) show neighbor chips in every frame,
and some labeled-normal frames show another chip's defect. Do not use them for
evaluation. Use 2.0 s, one browser at a time, and drop rows with a spawn-to-capture
time above 15.5 s.

## Evaluation sets

| Set | Source | Use |
|---|---|---|
| Gazebo final test | `yolov8-varied-v1` test split, 1200 images | mAP and FPS gates |
| fresh200 | `threejs-train/fresh-v2`, seed 777101, 201 clean captures | Three.js accuracy |
| live74 | demo E2E captures from a real browser | Three.js accuracy |

None of these is used for training or checkpoint selection.

## Results

Gazebo final test (`yolov8-varied-v1/evaluate.py`; FPS averaged over 100 CPU images,
including decoding and preprocessing):

| Model | mAP@0.5 | FPS |
|---|---:|---:|
| threejs-adaptation-v1, PyTorch | 0.9999 | 11.2 |
| threejs-adaptation-v1, OpenVINO INT8 | 0.9998 | 33.9 |
| threejs-adaptation-v2, OpenVINO INT8 | 0.9997 | 36.4 |

Three.js, matched over total (v1 PyTorch, v2 INT8):

| Set | Model | Scratch | Dent | Contamination | Normal |
|---|---|---:|---:|---:|---:|
| fresh200 | v1 | 54/55 | 34/38 | 25/25 | 83/83 |
| fresh200 | v2 | 53/55 | 36/38 | 25/25 | 83/83 |
| live74 | v1 INT8 | 3/3 | - | 6/6 | 65/65 |

## Reproduce

Training scripts live next to the data (`threejs-adaptation-v2\train.py`, `post.py`,
`run.sh`, `decide.py`). `run.sh` trains, evaluates the PyTorch checkpoint on the Gazebo
test, exports INT8, evaluates it, and runs the Three.js triage. `train.py` stops before
training if any capture shows a neighbor chip.
