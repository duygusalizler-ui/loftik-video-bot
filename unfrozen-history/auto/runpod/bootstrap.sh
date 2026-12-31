#!/bin/bash
# Runpod GPU makinesinin acilis betigi: ComfyUI + Wan 2.2 I2V 14B (fp8) + LightX2V 4 adim LoRA.
# Her sey kalici diskte (/workspace) durur: ilk acilista ~38 GB indirilir, sonraki acilislar hizlidir.
# ComfyUI once baslatilir (8188); fabrika modellerin inip inmedigini ComfyUI uzerinden kontrol eder.
set -u
mkdir -p /workspace && cd /workspace
echo "basladi $(date)" > /workspace/boot.log
# teshis: kurulum ve ComfyUI kayitlari 8889 portundan okunur (https://<pod>-8889.proxy.runpod.net/boot.log)
cp /boot.out /workspace/boot.out 2>/dev/null; nohup $(command -v python3 || command -v python) -m http.server 8889 --directory /workspace >/dev/null 2>&1 &
apt-get update -qq >/dev/null 2>&1; apt-get install -y -qq git wget ffmpeg libgl1 libglib2.0-0 >/dev/null 2>&1
[ -d ComfyUI ] || git clone --depth 1 https://github.com/comfyanonymous/ComfyUI.git >> /workspace/boot.log 2>&1
PY=$(command -v python3 || command -v python)
[ -d venv ] || $PY -m venv --system-site-packages venv
. venv/bin/activate
echo "pip basladi $(date)" >> /workspace/boot.log
# yeni kartlar (RTX 5090 vb., compute 12.x) eski PyTorch ile calismaz: o zaman CUDA 12.8 surumu kurulur
CC=$(nvidia-smi --query-gpu=compute_cap --format=csv,noheader 2>/dev/null | head -1)
echo "kart: $(nvidia-smi --query-gpu=name --format=csv,noheader 2>/dev/null | head -1) compute $CC" >> /workspace/boot.log
TCU=$(python -c "import torch;print(torch.version.cuda)" 2>/dev/null)
echo "torch cuda: $TCU" >> /workspace/boot.log
case "$CC:$TCU" in 1[2-9]*:12.[0-7]*|1[2-9]*:) pip install -q --upgrade torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cu128 >> /workspace/boot.log 2>&1 && echo "torch cu128 kuruldu" >> /workspace/boot.log;; esac
# imajdaki PyTorch/Triton kartin surucusuyle uyumlu: ComfyUI paketleri kurulurken bunlar DEGISMESIN
# (aksi halde pip yeni bir torch indirip CUDA'yi bozuyordu: "0 active drivers")
pip freeze 2>/dev/null | grep -iE '^(torch|torchvision|torchaudio|triton|nvidia-[a-z0-9-]+)==' > /workspace/pins.txt
echo "sabitlenen: $(wc -l < /workspace/pins.txt) paket" >> /workspace/boot.log
pip install -q -r ComfyUI/requirements.txt -c /workspace/pins.txt >> /workspace/boot.log 2>&1 || echo "PIP HATA" >> /workspace/boot.log
python -c "import torch;print('torch', torch.__version__, 'cuda', torch.version.cuda, 'gpu', torch.cuda.is_available())" >> /workspace/boot.log 2>&1
echo "pip bitti $(date)" >> /workspace/boot.log
M=/workspace/ComfyUI/models
mkdir -p $M/diffusion_models $M/loras $M/text_encoders $M/vae $M/../input
cd /workspace/ComfyUI
# 24 GB kartlarda (4090) 14B model bellege sigmiyor: modeller parca parca yuklenir (--lowvram, biraz yavas ama calisir)
VRAM=$(nvidia-smi --query-gpu=memory.total --format=csv,noheader,nounits 2>/dev/null | head -1)
EXTRA=""; [ "${VRAM:-0}" -lt 30000 ] && EXTRA="--lowvram"
echo "vram ${VRAM} MiB, comfy ayari: ${EXTRA:-normal}" >> /workspace/boot.log
( while true; do python main.py $EXTRA --listen 0.0.0.0 --port 8188 >> /workspace/comfy.log 2>&1; echo "comfy kapandi $(date), 20 sn sonra tekrar" >> /workspace/boot.log; sleep 20; done ) &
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
