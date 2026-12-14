"""Sviluppa una cartella di foto raw in JPEG uniformi, pronti per COLMAP e gsplat.

Formati: DNG (telefono), NEF/NRW (Nikon) e gli altri raw letti da LibRaw
(CR2, CR3, ARW, RAF, ORF, RW2, PEF). Una cartella = una sola fotocamera:
se lo script trova foto di modelli diversi si ferma.

COLMAP e gsplat non lavorano sui file raw: vanno prima "sviluppati".
Tutte le foto vengono sviluppate con le STESSE impostazioni (bilanciamento del
bianco e luminosita' fissi, niente regolazioni automatiche per singola foto),
cosi' i colori restano coerenti tra uno scatto e l'altro. La luminosita' viene
stimata una volta su alcune foto e poi applicata uguale a tutte.
Nei JPEG vengono copiati marca, modello e focale dell'EXIF, da cui COLMAP
ricava la focale iniziale della camera.

Orientamento: di default tutte le foto escono VERTICALI (con --orizzontale
escono tutte orizzontali). A tutte viene applicata la stessa rotazione
rispetto al sensore, quella delle foto gia' nell'orientamento scelto: cosi'
le immagini hanno tutte la stessa risoluzione e condividono davvero gli stessi
parametri della camera (single_camera 1 in COLMAP). Le foto nell'altro
orientamento risultano girate di 90 gradi, e quelle scattate con la fotocamera
capovolta risultano sottosopra: a COLMAP e gsplat non importa.

Installazione (una volta, nell'ambiente gsplat):
    pip install -U rawpy exifread pillow

Uso:
    python sviluppa_raw.py "C:\\...\\progetto\\raw"
        -> scrive i JPEG in "C:\\...\\progetto\\images"
    python sviluppa_raw.py "C:\\...\\raw" "C:\\...\\images" --luminosita 2.5 --orizzontale
"""

import argparse
import sys
from collections import Counter
from pathlib import Path

import exifread
import numpy as np
import rawpy
from PIL import Image, TiffImagePlugin

ESTENSIONI_RAW = {".dng", ".nef", ".nrw", ".cr2", ".cr3", ".arw", ".raf", ".orf", ".rw2", ".pef"}


def leggi_exif(path: Path) -> dict:
    """Legge dal file raw i campi che servono a COLMAP."""
    with open(path, "rb") as f:
        tags = exifread.process_file(f, details=False)

    def valore(nome):
        # Alcuni DNG (es. quelli scritti da Android) tengono la focale nell'IFD
        # principale invece che nel blocco EXIF: cerco in entrambi.
        tag = tags.get(f"EXIF {nome}") or tags.get(f"Image {nome}")
        if tag is None or not tag.values:
            return None
        v = tag.values[0] if isinstance(tag.values, list) else tag.values
        return float(v.num) / float(v.den) if hasattr(v, "num") else v

    return {
        "make": str(tags["Image Make"]).strip() if "Image Make" in tags else None,
        "model": str(tags["Image Model"]).strip() if "Image Model" in tags else None,
        "focal_mm": valore("FocalLength"),
        "focal_35mm": valore("FocalLengthIn35mmFilm"),
    }


def crea_exif(info: dict) -> Image.Exif:
    """EXIF minimo per il JPEG: marca, modello, focale. Niente Orientation:
    i pixel escono gia' ruotati da rawpy."""
    exif = Image.Exif()
    if info["make"]:
        exif[0x010F] = info["make"]
    if info["model"]:
        exif[0x0110] = info["model"]
    exif_ifd = exif.get_ifd(0x8769)
    if info["focal_mm"]:
        exif_ifd[0x920A] = TiffImagePlugin.IFDRational(round(info["focal_mm"] * 1000), 1000)
    if info["focal_35mm"]:
        exif_ifd[0xA405] = int(round(info["focal_35mm"]))
    return exif


def apri_raw(path: Path):
    try:
        return rawpy.imread(str(path))
    except rawpy.LibRawFileUnsupportedError:
        sys.exit(
            f"Formato non supportato: {path.name}.\n"
            "Se e' un NEF di una Nikon recente salvato come 'RAW alta efficienza' (HE/HE*),"
            " imposta sulla fotocamera il RAW 'compressione senza perdita' e rifai gli scatti."
            " Altrimenti prova ad aggiornare rawpy: pip install -U rawpy"
        )


def stima_luminosita(files: list, wb) -> float:
    """Un solo fattore di luminosita' per tutte le foto. Fa come l'esposizione
    automatica di LibRaw (l'1% dei pixel piu' chiari arriva al bianco), ma la
    calcola su qualche foto campione e poi la applica uguale a tutte."""
    passo = max(1, len(files) // 5)
    fattori = []
    for path in files[::passo][:5]:
        with apri_raw(path) as raw:
            lineare = raw.postprocess(
                user_wb=wb,
                use_camera_wb=False,
                use_auto_wb=False,
                no_auto_bright=True,
                gamma=(1, 1),
                output_bps=16,
                half_size=True,  # basta per le statistiche, ed e' molto piu' veloce
                output_color=rawpy.ColorSpace.sRGB,
            )
        p99 = float(np.percentile(lineare.max(axis=2), 99))
        fattori.append(65535.0 / max(p99, 1.0))
    return float(np.clip(np.median(fattori), 1.0, 16.0))


def scegli_rotazione(files: list, orizzontale: bool) -> tuple:
    """Sceglie UNA rotazione sensore -> immagine, uguale per tutte le foto, che
    dia l'orientamento richiesto. Codici LibRaw: 0 nessuna, 3 = 180 gradi,
    5 = 90 gradi antiorario, 6 = 90 gradi orario.

    Restituisce (rotazione scelta, rotazioni che danno l'orientamento richiesto,
    rotazione registrata in ciascun file)."""
    flips = []
    sensore_verticale = False
    for path in files:
        with apri_raw(path) as raw:
            flips.append(raw.sizes.flip)
            sensore_verticale = raw.sizes.height > raw.sizes.width
    stesso_verso = (0, 3)  # immagine orientata come il sensore
    ruotata = (6, 5)  # immagine girata di 90 gradi rispetto al sensore
    vuole_verticale = not orizzontale
    adatte = stesso_verso if sensore_verticale == vuole_verticale else ruotata
    # Uso quella delle foto gia' nell'orientamento giusto (la piu' frequente),
    # cosi' quelle restano dritte.
    conteggio = Counter(f for f in flips if f in adatte)
    scelta = conteggio.most_common(1)[0][0] if conteggio else adatte[0]
    return scelta, adatte, flips


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("cartella_raw", type=Path, help="cartella con i file raw (.dng, .nef, ...)")
    parser.add_argument("cartella_jpg", type=Path, nargs="?", help="destinazione (default: 'images' accanto alla cartella dei raw)")
    parser.add_argument("--orizzontale", action="store_true", help="tutte le foto orizzontali invece che verticali")
    parser.add_argument(
        "--luminosita",
        default="auto",
        help="moltiplicatore di luminosita', uguale per tutte le foto. 'auto' (default) lo stima da alcune foto;"
        " un numero (es. 2.5) lo fissa, utile per avere sessioni diverse identiche",
    )
    parser.add_argument("--focale35", type=float, help="focale equivalente 35 mm, se il file raw non la contiene (la trovi nelle specifiche della fotocamera)")
    parser.add_argument("--qualita", type=int, default=95, help="qualita' JPEG (default 95)")
    args = parser.parse_args()

    src = args.cartella_raw.resolve()
    dst = (args.cartella_jpg or src.parent / "images").resolve()
    files = sorted(p for p in src.iterdir() if p.suffix.lower() in ESTENSIONI_RAW)
    if not files:
        sys.exit(f"Nessun file raw ({', '.join(sorted(ESTENSIONI_RAW))}) in {src}")
    if dst == src:
        sys.exit("La cartella di destinazione deve essere diversa da quella dei raw.")

    def exif_con_override(path: Path) -> dict:
        info = leggi_exif(path)
        if args.focale35:
            info["focal_35mm"] = args.focale35
        return info

    # Una cartella = una fotocamera: intrinseci e colori devono essere gli stessi.
    infos = [exif_con_override(p) for p in files]
    camere = Counter(f"{i['make'] or '?'} {i['model'] or '?'}" for i in infos)
    if len(camere) > 1:
        elenco = "\n".join(f"  {nome}: {n} foto" for nome, n in camere.most_common())
        sys.exit(
            f"Nella cartella ci sono foto di fotocamere diverse:\n{elenco}\n"
            "Mettile in cartelle separate e sviluppa ciascuna a parte."
        )
    print(f"Fotocamera: {next(iter(camere))} ({len(files)} foto)")

    dst.mkdir(parents=True, exist_ok=True)

    # Bilanciamento del bianco: quello registrato nel primo scatto, applicato a tutti.
    with apri_raw(files[0]) as raw:
        wb = list(raw.camera_whitebalance)
    if wb[3] == 0:  # secondo verde non indicato: uguale al primo
        wb[3] = wb[1]
    if not any(wb):
        wb = None
        print("Attenzione: il file raw non contiene il bilanciamento del bianco, uso quello di default.")
    else:
        print(f"Bilanciamento del bianco fisso (dal primo scatto): {[round(x / wb[1], 3) for x in wb]}")

    if args.luminosita == "auto":
        luminosita = stima_luminosita(files, wb)
        print(f"Luminosita' fissa stimata: {luminosita:.2f} (per riusarla identica: --luminosita {luminosita:.2f})")
    else:
        luminosita = float(args.luminosita)
        print(f"Luminosita' fissa: {luminosita:.2f}")

    rotazione, adatte, flips = scegli_rotazione(files, args.orizzontale)
    nome_orient = "orizzontali" if args.orizzontale else "verticali"
    altro_orient = "verticali" if args.orizzontale else "orizzontali"
    n_ruotate = sum(1 for f in flips if f not in adatte)
    n_capovolte = sum(1 for f in flips if f in adatte and f != rotazione)

    sizes = set()
    for i, (path, info) in enumerate(zip(files, infos), 1):
        with apri_raw(path) as raw:
            rgb = raw.postprocess(
                user_wb=wb,
                use_camera_wb=False,
                use_auto_wb=False,
                no_auto_bright=True,  # niente esposizione automatica per singola foto
                bright=luminosita,
                output_color=rawpy.ColorSpace.sRGB,
                output_bps=8,
                user_flip=rotazione,  # stessa rotazione per tutte
            )
        img = Image.fromarray(rgb)
        sizes.add(img.size)
        out = dst / (path.stem + ".jpg")
        img.save(out, quality=args.qualita, exif=crea_exif(info))
        nota = f" (era tra le {altro_orient})" if flips[i - 1] not in adatte else ""
        print(f"[{i}/{len(files)}] {path.name} -> {out.name} ({img.width}x{img.height}){nota}")

    print(f"\nFatto: {len(files)} JPEG {nome_orient} in {dst}")
    if n_ruotate:
        print(f"Foto {altro_orient} girate di 90 gradi: {n_ruotate}")
    if n_capovolte:
        print(f"Foto scattate con la fotocamera capovolta, ora sottosopra (per COLMAP e gsplat va bene): {n_capovolte}")
    if len(sizes) > 1:
        print(
            f"Attenzione: risoluzioni diverse {sorted(sizes)}. Con single_camera 1 servono foto "
            "tutte uguali: controlla se la fotocamera ha salvato alcune foto con un formato o un ritaglio diverso."
        )

    # Focale in pixel, calcolata come fa COLMAP dall'EXIF.
    info0 = infos[0]
    w, h = next(iter(sizes))
    if info0["focal_35mm"]:
        f_px = info0["focal_35mm"] / 43.27 * (w * w + h * h) ** 0.5
        print(
            f"\nFocale dall'EXIF: {info0['focal_mm'] or '?'} mm, equivalente 35 mm {info0['focal_35mm']:.0f} mm"
            f" -> circa {f_px:.0f} px. COLMAP la leggera' dai JPEG da solo."
        )
        print("Se preferisci fissarla a mano nello script COLMAP:")
        print(f'set "CAMERA_PARAMS=--ImageReader.camera_params "{f_px:.0f},{f_px:.0f},{w / 2:.0f},{h / 2:.0f},0,0,0,0""')
    else:
        print(
            "\nNel file raw non c'e' la focale equivalente 35 mm, quindi COLMAP potrebbe non avere una focale iniziale."
            " Cerca la focale equivalente nelle specifiche della fotocamera e rilancia con --focale35 (es. --focale35 25)."
        )


if __name__ == "__main__":
    main()
