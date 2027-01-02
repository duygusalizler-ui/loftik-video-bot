"""YouTube izni (bir kez): Unfrozen kanalinin hesabiyla giris yapip izin verirsin, refresh token .env'e kendiliginden yazilir.
Kullanim: sunucuda  ./venv/bin/python get_token.py   (once .env'e YT_CLIENT_ID ve YT_CLIENT_SECRET yaz)"""
import json, os, sys, urllib.error, urllib.parse, urllib.request
if len(sys.argv) > 1:
    os.environ["CHANNEL"] = sys.argv[1]  # kanal basina izin: python get_token.py unfrozen
from common import CH, E, ROOT
KEY = (sys.argv[1].upper() + "_YT_REFRESH_TOKEN") if len(sys.argv) > 1 else "YT_REFRESH_TOKEN"

cid, sec = E("YT_CLIENT_ID"), E("YT_CLIENT_SECRET")
if not (cid and sec):
    raise SystemExit(".env icine once YT_CLIENT_ID ve YT_CLIENT_SECRET yaz")
redirect = "http://localhost:8080/"
url = "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode({
    "client_id": cid, "redirect_uri": redirect, "response_type": "code", "access_type": "offline", "prompt": "consent",
    "scope": "https://www.googleapis.com/auth/youtube.upload https://www.googleapis.com/auth/youtube.force-ssl https://www.googleapis.com/auth/yt-analytics.readonly"})
print(f"\n1) Bu linki BILGISAYARINDAKI tarayicida ac, {CH.get('name', 'Unfrozen History')} kanalinin hesabini/kanalini sec, izin ver:\n")
print(url)
print("\n2) Sonunda 'bu siteye ulasilamiyor' sayfasi acilacak (normal). Adres cubugundaki TUM adresi kopyala ve buraya yapistir:")
back = input("> ").strip()
code = urllib.parse.parse_qs(urllib.parse.urlparse(back).query).get("code", [back])[0]
data = urllib.parse.urlencode({"code": code, "client_id": cid, "client_secret": sec, "redirect_uri": redirect, "grant_type": "authorization_code"}).encode()
try:
    tok = json.load(urllib.request.urlopen("https://oauth2.googleapis.com/token", data))
except urllib.error.HTTPError as e:
    err = json.loads(e.read() or b"{}")
    print("\nGOOGLE HATASI:", err.get("error"), "-", err.get("error_description", ""))
    hints = {"redirect_uri_mismatch": "Google Cloud > Credentials > istemci > Authorized redirect URIs'e tam olarak http://localhost:8080/ ekle (sondaki / dahil), kaydet, 5 dk bekle, tekrar dene.",
             "invalid_grant": "Kod eskidi ya da bir kez kullanildi. Komutu bastan calistir, yeni linki ac ve adresi HEMEN yapistir (adresin tamami, code= kismi dahil).",
             "invalid_client": "YT_CLIENT_ID veya YT_CLIENT_SECRET yanlis/eksik. .env'de bosluk/tirnak olmadan tekrar yaz.",
             "unauthorized_client": "Bu istemci turu bu akisa izin vermiyor; Credentials'ta 'Desktop app' turunde yeni bir istemci olustur."}
    print("COZUM:", hints.get(err.get("error"), "Hata metnini Claude'a gonder."))
    raise SystemExit(1)
rt = tok.get("refresh_token")
if not rt:
    raise SystemExit("refresh token gelmedi: " + json.dumps(tok)[:300])
p = os.path.join(ROOT, ".env")
lines = [l for l in open(p, encoding="utf-8").read().splitlines() if not l.startswith(KEY + "=")]
open(p, "w", encoding="utf-8").write("\n".join(lines + [f"{KEY}={rt}"]) + "\n")
print("\nTAMAM: YouTube izni .env dosyasina kaydedildi.")
