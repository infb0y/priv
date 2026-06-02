"""Converte assets/logo.png para assets/icon.ico — rode uma vez."""
from pathlib import Path
from PIL import Image

src = Path(__file__).parent / "assets" / "logo.png"
dst = Path(__file__).parent / "assets" / "icon.ico"

if not src.exists():
    print(f"[ERRO] Arquivo nao encontrado: {src}")
    print("Salve a logo como 'assets/logo.png' e rode novamente.")
else:
    img = Image.open(src).convert("RGBA")
    sizes = [(16,16),(24,24),(32,32),(48,48),(64,64),(128,128),(256,256)]
    img.save(dst, format="ICO", sizes=sizes)
    print(f"Icone gerado: {dst}")
