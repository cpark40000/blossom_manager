#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
repository_root="$(cd "${script_dir}/../../.." && pwd)"
model_dir="${repository_root}/services/face-recognition/models"
model_path="${model_dir}/face_detection_yunet_2023mar.onnx"
model_url="https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx"
model_sha256="8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4"

mkdir -p "${model_dir}"
curl --fail --location --output "${model_path}" "${model_url}"
actual_sha256="$(shasum -a 256 "${model_path}" | awk '{print $1}')"
if [[ "${actual_sha256}" != "${model_sha256}" ]]; then
  echo "YuNet detector checksum mismatch" >&2
  exit 1
fi
echo "YuNet detector installed at ${model_path}"
