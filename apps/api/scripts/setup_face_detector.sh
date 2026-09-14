#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
repository_root="$(cd "${script_dir}/../../.." && pwd)"
model_dir="${repository_root}/services/face-recognition/models"
mkdir -p "${model_dir}"

download_model() {
  local name="$1"
  local url="$2"
  local expected_sha256="$3"
  local destination="${model_dir}/${name}"
  if [[ -f "${destination}" ]] && [[ "$(shasum -a 256 "${destination}" | awk '{print $1}')" == "${expected_sha256}" ]]; then
    echo "Model already verified: ${destination}"
    return
  fi
  curl --fail --location --output "${destination}" "${url}"
  local actual_sha256
  actual_sha256="$(shasum -a 256 "${destination}" | awk '{print $1}')"
  if [[ "${actual_sha256}" != "${expected_sha256}" ]]; then
    echo "Model checksum mismatch: ${name}" >&2
    exit 1
  fi
  echo "Model installed: ${destination}"
}

download_model \
  "face_detection_yunet_2023mar.onnx" \
  "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx" \
  "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4"

download_model \
  "face_recognition_sface_2021dec.onnx" \
  "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/face_recognition_sface/face_recognition_sface_2021dec.onnx" \
  "0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79"
