"""
Instagram'a otomatik paylasim (Instagram Graph API, resmi yol).

Telegram'a giden kaydirmali gonderi AYNI ANDA Instagram'a da atilir.

Instagram API dosya yuklemeyi kabul etmez, gorseli herkese acik bir URL'den
kendisi indirir. Bu yuzden kareler once bu reponun `ig-media` dalina yuklenir
(GitHub Contents API, repo herkese acik), raw.githubusercontent.com adresi
Instagram'a verilir; paylasimdan sonra dosyalar silinir.

Gerekenler (GitHub Secrets):
  IG_USER_ID       Instagram profesyonel hesap ID'si
  IG_ACCESS_TOKEN  uzun omurlu erisim anahtari (60 gun gecerli)
Workflow'un kendi GITHUB_TOKEN'i gorsel barindirma icin kullanilir.
"""
import base64
import os
import time
from pathlib import Path

import requests
from PIL import Image

IG_USER_ID = (os.environ.get("IG_USER_ID") or "").strip()
IG_ACCESS_TOKEN = (os.environ.get("IG_ACCESS_TOKEN") or "").strip()
# "kapali" yazilirsa Instagram'a atmaz, sadece Telegram'a yollar.
INSTAGRAM_AUTO_POST = (os.environ.get("INSTAGRAM_AUTO_POST") or "acik").strip().lower()
GRAPH_VERSION = os.environ.get("IG_GRAPH_VERSION") or "v21.0"

GITHUB_TOKEN = os.environ.get("GITHUB_TOKEN")
GITHUB_REPOSITORY = os.environ.get("GITHUB_REPOSITORY") or "duygusalizler-ui/loftik-video-bot"
MEDIA_BRANCH = os.environ.get("IG_MEDIA_BRANCH") or "ig-media"

MAX_CAROUSEL = 10
MAX_CAPTION = 2200


def enabled() -> bool:
    return bool(IG_USER_ID and IG_ACCESS_TOKEN) and INSTAGRAM_AUTO_POST not in ("kapali", "off", "0", "false")


def _graph_base() -> str:
    # "Instagram ile giris" anahtarlari IG... ile baslar ve graph.instagram.com'da calisir;
    # Facebook sayfasi uzerinden alinan anahtarlar (EAA...) graph.facebook.com'da.
    host = "graph.instagram.com" if IG_ACCESS_TOKEN.startswith("IG") else "graph.facebook.com"
    return f"https://{host}/{GRAPH_VERSION}"


def _graph(method: str, path: str, **params) -> dict:
    params["access_token"] = IG_ACCESS_TOKEN
    url = f"{_graph_base()}/{path}"
    if method == "GET":
        resp = requests.get(url, params=params, timeout=60)
    else:
        resp = requests.post(url, data=params, timeout=120)
    data = resp.json() if resp.content else {}
    if resp.status_code >= 400 or "error" in data:
        err = data.get("error", {})
        raise RuntimeError(f"Instagram API hatası ({resp.status_code}): {err.get('message') or resp.text[:300]}")
    return data


# ---------------------------------------------------------------------------
# Gorsel barindirma (GitHub, ig-media dali)
# ---------------------------------------------------------------------------
def _gh(method: str, path: str, **kwargs) -> requests.Response:
    if not GITHUB_TOKEN:
        raise RuntimeError("GITHUB_TOKEN yok (workflow env'ine eklenmeli).")
    headers = {"Authorization": f"Bearer {GITHUB_TOKEN}", "Accept": "application/vnd.github+json"}
    return requests.request(method, f"https://api.github.com/repos/{GITHUB_REPOSITORY}/{path}",
                            headers=headers, timeout=60, **kwargs)


def _ensure_branch() -> None:
    if _gh("GET", f"git/ref/heads/{MEDIA_BRANCH}").status_code == 200:
        return
    main = _gh("GET", "git/ref/heads/main")
    main.raise_for_status()
    resp = _gh("POST", "git/refs", json={"ref": f"refs/heads/{MEDIA_BRANCH}",
                                         "sha": main.json()["object"]["sha"]})
    if resp.status_code not in (201, 422):  # 422 = ayni anda olusturulmus
        resp.raise_for_status()


def _to_instagram_jpeg(path: str, out_dir: str, i: int) -> str:
    """Instagram sadece JPEG kabul eder; en-boy 4:5 ile 1.91:1 arasinda olmali."""
    img = Image.open(path).convert("RGB")
    w, h = img.size
    ratio = w / h
    if ratio < 0.8:  # 4:5'ten daha dikey -> ustten/alttan kirp
        new_h = int(w / 0.8)
        top = (h - new_h) // 2
        img = img.crop((0, top, w, top + new_h))
    elif ratio > 1.91:
        new_w = int(h * 1.91)
        left = (w - new_w) // 2
        img = img.crop((left, 0, left + new_w, h))
    if img.width > 1440:
        img = img.resize((1440, int(img.height * 1440 / img.width)), Image.LANCZOS)
    out = str(Path(out_dir) / f"ig_{i}.jpg")
    img.save(out, "JPEG", quality=92)
    return out


def _upload(local_path: str, remote_path: str) -> tuple[str, str]:
    content = base64.b64encode(Path(local_path).read_bytes()).decode()
    resp = _gh("PUT", f"contents/{remote_path}", json={
        "message": "chore: instagram gorseli [skip ci]", "content": content, "branch": MEDIA_BRANCH,
    })
    resp.raise_for_status()
    sha = resp.json()["content"]["sha"]
    return f"https://raw.githubusercontent.com/{GITHUB_REPOSITORY}/{MEDIA_BRANCH}/{remote_path}", sha


def _delete(remote_path: str, sha: str) -> None:
    try:
        _gh("DELETE", f"contents/{remote_path}", json={
            "message": "chore: instagram gorseli silindi [skip ci]", "sha": sha, "branch": MEDIA_BRANCH,
        })
    except Exception as exc:  # noqa: BLE001
        print(f"UYARI: geçici görsel silinemedi ({remote_path}): {exc}")


# ---------------------------------------------------------------------------
# Paylasim
# ---------------------------------------------------------------------------
def _wait_ready(container_id: str, timeout: int = 180) -> None:
    deadline = time.time() + timeout
    while True:
        status = _graph("GET", container_id, fields="status_code").get("status_code")
        if status == "FINISHED":
            return
        if status in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Instagram medyayı işleyemedi (durum: {status}).")
        if time.time() > deadline:
            raise RuntimeError("Instagram medyayı zamanında hazırlamadı.")
        time.sleep(5)


def _create_item(url: str, **extra) -> str:
    # Raw dosya yeni yuklendiyse Instagram ilk denemede indiremeyebilir; birkac kez dene.
    for attempt in range(3):
        try:
            return _graph("POST", f"{IG_USER_ID}/media", image_url=url, **extra)["id"]
        except RuntimeError:
            if attempt == 2:
                raise
            time.sleep(10)
    raise AssertionError("unreachable")


def publish(image_paths: list, caption: str, work_dir: str) -> str:
    """Gorselleri (2+ ise kaydirmali) Instagram'a atar, gonderi linkini dondurur."""
    if not enabled():
        raise RuntimeError("IG_USER_ID / IG_ACCESS_TOKEN tanımlı değil.")
    paths = image_paths[:MAX_CAROUSEL]
    caption = caption[:MAX_CAPTION]
    Path(work_dir).mkdir(parents=True, exist_ok=True)
    _ensure_branch()

    stamp = time.strftime("%Y%m%d-%H%M%S")
    uploaded = []
    try:
        for i, p in enumerate(paths):
            jpg = _to_instagram_jpeg(p, work_dir, i)
            remote = f"ig/{stamp}/{i}.jpg"
            url, sha = _upload(jpg, remote)
            uploaded.append((remote, sha, url))
        time.sleep(5)  # raw.githubusercontent'in dosyayi sunmaya baslamasi icin

        if len(uploaded) == 1:
            creation_id = _create_item(uploaded[0][2], caption=caption)
        else:
            children = [_create_item(url, is_carousel_item="true") for _, _, url in uploaded]
            for child in children:
                _wait_ready(child)
            creation_id = _graph("POST", f"{IG_USER_ID}/media", media_type="CAROUSEL",
                                 children=",".join(children), caption=caption)["id"]
        _wait_ready(creation_id)
        media_id = _graph("POST", f"{IG_USER_ID}/media_publish", creation_id=creation_id)["id"]
        try:
            return _graph("GET", media_id, fields="permalink").get("permalink") or media_id
        except RuntimeError:
            return media_id
    finally:
        for remote, sha, _ in uploaded:
            _delete(remote, sha)
