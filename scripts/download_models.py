"""
Download AegisOne's trained model weights from the GitHub Release and put each file where the server expects it.

    python scripts/download_models.py            # current models (message EN, message Roman Urdu, URL, page)
    python scripts/download_models.py --legacy   # also the older URL models v8 and v9
    python scripts/download_models.py --videos   # also the demo videos into presentation/

The weights are too large for normal git (GitHub refuses files over 100 MB), so they are attached to the release
below instead. Every file is checked against its SHA-256 after download. The Docker images on Docker Hub
(ahmedraza2006/aegisone-backend) already contain the models; this script is for running from source.
"""
import argparse
import hashlib
import pathlib
import sys
import urllib.request

REPO = "AhmedRaza-2/AegisOne"
MODELS_TAG = "models-2026-11-30"
ROOT = pathlib.Path(__file__).resolve().parent.parent

# release asset -> (path in the repo, sha256)
MODELS = {
    "message_m1__en.safetensors": ("AIML/message/m1/message_m1.safetensors",
                                   "7144af41b69a0179097de063533cd231cc212cb298ca66c937336c8a97f7d3ca"),
    "message_m1_ru__roman_urdu.safetensors": ("AIML/message/m1_ru/message_m1.safetensors",
                                              "fd80fc7dd28a1999d38b2321013f4ed7b1c0e181658f30f192ca87e55bea69c6"),
    "urlnet_v10__url.safetensors": ("AIML/url/v10/urlnet_v10.safetensors",
                                    "93cc6202e509698f321d5de7a516fc0b1e104516081ffbe0688bc36d5eaf3832"),
    "urlnet_v10__page_p1.safetensors": ("AIML/url/page_p1/urlnet_v10.safetensors",
                                        "590ba199a4326b975a6b30d203a539a3dd0fff49639bf63eb453a95a5b4ef04f"),
}
LEGACY = {
    "url_v9__legacy.safetensors": ("AIML/url/v9/model.safetensors",
                                   "0a023af24c04bd406659949fdd2008a4f006891271c09c6f2165af578f297277"),
    "url_v8__legacy.safetensors": ("AIML/url/v8/model.safetensors",
                                   "ec53a19e9896d3df4e2f04999569912f622cb03710de2c877765ef6fe78117a4"),
}
VIDEOS = {
    "AegisOne.mp4": ("presentation/AegisOne.mp4", "af79754ab106f87f514ff716619b495520fdff8a35185dc30002e5f4907cb32b"),
    "AegisOne_Demo.mp4": ("presentation/AegisOne_Demo.mp4", "5cbaeb6618866d830d7dc1c48e10a5cb80cdea6da6d84309628821435ae3918c"),
    "AegisOne_Product_Demo.mp4": ("presentation/AegisOne_Product_Demo.mp4",
                                  "94766da95d1d96e32177d04f4be5cc25eb4845ff6580f913091926c516d780bb"),
    "AegisOne_Demo_v3_sound.mp4": ("presentation/demo-video/remotion/out/AegisOne_Demo_v3_sound.mp4",
                                   "c6044b867ad4730829f4abba0ac46a6f492a3ef4432115db7c9287092975a81c"),
    "AegisOne_demo_slide.mp4": ("presentation/zindigi-deck/AegisOne_demo_slide.mp4",
                                "c9cc534f082daa1f6ce68ed8f1559d3b1ab22b5a5fb632afa3f1ecf46678b967"),
}


def sha256(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def fetch(asset: str, rel: str, digest: str) -> bool:
    dest = ROOT / rel
    if dest.exists() and sha256(dest) == digest:
        print(f"ok (already there)  {rel}")
        return True
    dest.parent.mkdir(parents=True, exist_ok=True)
    url = f"https://github.com/{REPO}/releases/download/{MODELS_TAG}/{asset}"
    tmp = dest.with_suffix(dest.suffix + ".part")
    print(f"downloading {asset} ...", flush=True)
    urllib.request.urlretrieve(url, tmp)
    if sha256(tmp) != digest:
        tmp.unlink()
        print(f"CHECKSUM MISMATCH   {asset} (file removed)")
        return False
    tmp.replace(dest)
    print(f"ok                  {rel}")
    return True


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--legacy", action="store_true", help="also download the old URL models v8 and v9")
    ap.add_argument("--videos", action="store_true", help="also download the demo videos")
    a = ap.parse_args()
    todo = dict(MODELS)
    if a.legacy:
        todo.update(LEGACY)
    if a.videos:
        todo.update(VIDEOS)
    good = all([fetch(asset, rel, digest) for asset, (rel, digest) in todo.items()])
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())
