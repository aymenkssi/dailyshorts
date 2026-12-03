"""Fixe l'image d'ouverture des vidéos d'actualité (Shorts d'actu et récap du dimanche).
  python set_intro.py 2026-12-03          # reprend la 1re image du Short de ce jour
  python set_intro.py chemin/image.jpg    # ou un fichier de ton choix
  python set_intro.py --clear             # revient aux images générées
"""
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).parent
DST = ROOT / "state" / "news_intro.jpg"


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    arg = sys.argv[1]
    if arg == "--clear":
        DST.unlink(missing_ok=True)
        return print("image d'ouverture supprimée")
    src = Path(arg)
    if not src.exists():
        src = ROOT / "output" / arg / "short" / "images" / "scene_000.jpg"
    if not src.exists():
        sys.exit(f"introuvable : {arg}")
    DST.parent.mkdir(exist_ok=True)
    shutil.copy(src, DST)
    print(f"OK : {src} -> {DST}")


if __name__ == "__main__":
    main()
