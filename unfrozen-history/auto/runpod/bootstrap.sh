#!/bin/bash
# Runpod GPU makinesinin acilis betigi: ComfyUI + Wan 2.2 I2V 14B (fp8) + LightX2V 4 adim LoRA.
# Her sey kalici diskte (/workspace) durur: ilk acilista ~38 GB indirilir, sonraki acilislar hizlidir.
# ComfyUI once baslatilir (8188); fabrika modellerin inip inmedigini ComfyUI uzerinden kontrol eder.
set -u
mkdir -p /workspace && cd /workspace
echo "basladi $(date)" > /workspace/boot.log
apt-get update -qq >/dev/null 2>&1; apt-get install -y -qq git wget ffmpeg libgl1 libglib2.0-0 >/dev/null 2>&1
[ -d ComfyUI ] || git clone --depth 1 https://github.com/comfyanonymous/ComfyUI.git >> /workspace/boot.log 2>&1
[ -d venv ] || python -m venv --system-site-packages venv
. venv/bin/activate
pip install -q -r ComfyUI/requirements.txt >> /workspace/boot.log 2>&1
M=/workspace/ComfyUI/models
mkdir -p $M/diffusion_models $M/loras $M/text_encoders $M/vae $M/../input
cd /workspace/ComfyUI
nohup python main.py --listen 0.0.0.0 --port 8188 >> /workspace/comfy.log 2>&1 &
HF=https://huggingface.co/Comfy-Org/Wan_2.2_ComfyUI_Repackaged/resolve/main/split_files
get() {  # $1 klasor, $2 dosya (yarim kalan .part dosyasindan devam eder; ComfyUI .part dosyalarini gormez)
  f="$M/$1/$(basename "$2")"
  [ -s "$f" ] && return 0
  wget -q -c -O "$f.part" "$HF/$2" && mv "$f.part" "$f" && echo "indi: $2" >> /workspace/boot.log
}
get vae vae/wan_2.1_vae.safetensors
get text_encoders text_encoders/umt5_xxl_fp8_e4m3fn_scaled.safetensors
get loras loras/wan2.2_i2v_lightx2v_4steps_lora_v1_high_noise.safetensors
get loras loras/wan2.2_i2v_lightx2v_4steps_lora_v1_low_noise.safetensors
get diffusion_models diffusion_models/wan2.2_i2v_high_noise_14B_fp8_scaled.safetensors
get diffusion_models diffusion_models/wan2.2_i2v_low_noise_14B_fp8_scaled.safetensors
echo "modeller hazir $(date)" >> /workspace/boot.log
wait
