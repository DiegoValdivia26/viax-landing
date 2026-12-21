#!/usr/bin/env python3
"""Publica en Instagram y Facebook de Viaxi las piezas aprobadas que ya tocan (hora de CDMX).

redes/piezas/AAAA-MM-DD_<ID>/  pieza.json, copy.txt y 01.jpg, 02.jpg... (varias = carrusel) o reel.mp4 (+ portada.jpg)
Lo que está en main está aprobado (el merge es la aprobación). "pausa": true detiene una pieza. redes/publicado.json evita repetir.
Entorno: META_PAGE_TOKEN, FB_PAGE_ID, IMAGE_BASE_URL, VIDEO_BASE_URL (opcional), IG_USER_ID (opcional)
"""
import argparse, json, os, sys, time, urllib.error, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone

V = os.environ.get("GRAPH_VERSION", "v27.0")
GRAPH = f"https://graph.facebook.com/{V}"
CDMX = timezone(timedelta(hours=-6))
HERE = os.path.dirname(os.path.abspath(__file__))
PIEZAS = os.path.join(HERE, "piezas")
STATE = os.path.join(HERE, "publicado.json")
ATRASO = timedelta(hours=36)  # si GitHub se salta una corrida, la pieza sale en la siguiente
TOKEN = os.environ.get("META_PAGE_TOKEN", "")


def call(req, timeout=300):
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"{e.code} {e.read().decode(errors='replace')}") from None


def api(method, path, **p):
    p["access_token"] = TOKEN
    data = urllib.parse.urlencode(p).encode()
    if method == "GET":
        return call(urllib.request.Request(f"{GRAPH}/{path}?{data.decode()}"))
    return call(urllib.request.Request(f"{GRAPH}/{path}", data=data, method="POST"))


def vencimiento():
    d = api("GET", "debug_token", input_token=TOKEN).get("data", {})
    e = d.get("expires_at")
    if e is None:
        return "no se pudo leer"
    return "nunca" if e == 0 else datetime.fromtimestamp(e, CDMX).strftime("%Y-%m-%d")


def token_de_pagina(page):
    """El secret es el token del usuario del sistema; para publicar se cambia por el de la página."""
    global TOKEN
    t = api("GET", page, fields="access_token").get("access_token")
    if not t:
        raise RuntimeError("el token no tiene acceso de contenido a la página")
    if os.environ.get("GITHUB_ACTIONS"):
        print(f"::add-mask::{t}")
    TOKEN = t


def wait_ready(cid, tries=120):
    for _ in range(tries):
        st = api("GET", cid, fields="status_code").get("status_code")
        if st == "FINISHED":
            return
        if st in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"contenedor {cid}: {st}")
        time.sleep(5)
    raise RuntimeError(f"contenedor {cid} no quedó listo")


def ig(ig_id, p):
    extra = {"caption": p["copy"]}
    if p["colaboradores"]:
        extra["collaborators"] = json.dumps(p["colaboradores"])
    if p["video"]:
        if p["portada"]:
            extra["cover_url"] = p["portada"]
        c = api("POST", f"{ig_id}/media", media_type="REELS", video_url=p["video"], share_to_feed="true", **extra)["id"]
    elif len(p["imgs"]) == 1:
        if p["alt"]:
            extra["alt_text"] = p["alt"]
        c = api("POST", f"{ig_id}/media", image_url=p["imgs"][0], **extra)["id"]
    else:
        kids = [api("POST", f"{ig_id}/media", image_url=u, is_carousel_item="true")["id"] for u in p["imgs"]]
        for k in kids:
            wait_ready(k)
        c = api("POST", f"{ig_id}/media", media_type="CAROUSEL", children=",".join(kids), **extra)["id"]
    wait_ready(c)
    return api("POST", f"{ig_id}/media_publish", creation_id=c)["id"]


def fb(page, p):
    if p["video"]:
        vid = api("POST", f"{page}/video_reels", upload_phase="start")["video_id"]
        call(urllib.request.Request(f"https://rupload.facebook.com/video-upload/{V}/{vid}", method="POST",
                                    headers={"Authorization": "OAuth " + TOKEN, "file_url": p["video"]}))
        api("POST", f"{page}/video_reels", upload_phase="finish", video_id=vid, video_state="PUBLISHED",
            description=p["copy"])
        return vid
    if len(p["imgs"]) == 1:
        r = api("POST", f"{page}/photos", url=p["imgs"][0], message=p["copy"])
        return r.get("post_id") or r["id"]
    ids = [api("POST", f"{page}/photos", url=u, published="false")["id"] for u in p["imgs"]]
    return api("POST", f"{page}/feed", message=p["copy"],
               **{f"attached_media[{i}]": json.dumps({"media_fbid": x}) for i, x in enumerate(ids)})["id"]


def cargar():
    base = os.environ.get("IMAGE_BASE_URL", "").rstrip("/")
    vbase = os.environ.get("VIDEO_BASE_URL", "https://viaxi.app").rstrip("/")
    out = []
    for n in sorted(os.listdir(PIEZAS)):
        d = os.path.join(PIEZAS, n)
        if not os.path.isfile(os.path.join(d, "pieza.json")):
            continue
        m = json.load(open(os.path.join(d, "pieza.json"), encoding="utf-8"))
        fs = sorted(os.listdir(d))
        rel = f"redes/piezas/{urllib.parse.quote(n)}"
        imgs = [f"{base}/{rel}/{f}" for f in fs if f.endswith(".jpg") and f != "portada.jpg"]
        video = f"{vbase}/{rel}/reel.mp4" if "reel.mp4" in fs else None
        if not imgs and not video:
            raise SystemExit(f"{n}: no tiene imagen ni video")
        out.append({"n": n, "cuando": datetime.strptime(f"{n[:10]} {m['hora']}", "%Y-%m-%d %H:%M").replace(tzinfo=CDMX),
                    "aprobado": not m.get("pausa"), "redes": m.get("redes", ["ig"]),
                    "colaboradores": m.get("colaboradores", []), "alt": m.get("alt", ""), "imgs": imgs, "video": video,
                    "portada": f"{base}/{rel}/portada.jpg" if "portada.jpg" in fs else None,
                    "copy": open(os.path.join(d, "copy.txt"), encoding="utf-8").read().strip()})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--prueba", action="store_true", help="muestra el calendario y revisa el token, no publica")
    a = ap.parse_args()
    state = json.load(open(STATE)) if os.path.exists(STATE) else {}
    page, now, piezas = os.environ.get("FB_PAGE_ID", ""), datetime.now(CDMX), cargar()
    if a.prueba:
        for p in piezas:
            hecho = all(f"{p['n']}/{r}" in state for r in p["redes"])
            print(f"{p['cuando']:%Y-%m-%d %H:%M}  {'publicada' if hecho else 'aprobada' if p['aprobado'] else 'EN PAUSA'}  {p['n']}")
        if not TOKEN:
            print("Falta el secret META_PAGE_TOKEN")
            return 0
        try:
            print("El token vence:", vencimiento())
        except Exception as e:
            print("No se pudo leer el vencimiento del token:", str(e).replace(TOKEN, "***"))
        token_de_pagina(page)
        pg = api("GET", page, fields="name,instagram_business_account{username}")
        print(f"Token OK: {pg.get('name')}, IG @{pg.get('instagram_business_account', {}).get('username', 'SIN VINCULAR')}")
        return 0
    tocan = [p for p in piezas if p["aprobado"] and now - ATRASO <= p["cuando"] <= now
             and any(f"{p['n']}/{r}" not in state for r in p["redes"])]
    if not tocan:
        print("Nada aprobado para este momento")
        return 0
    if not TOKEN:
        print("ERROR: hay piezas aprobadas y falta el secret META_PAGE_TOKEN")
        return 1
    token_de_pagina(page)
    errores, ig_id = [], os.environ.get("IG_USER_ID", "")
    for p in tocan:
        for r in p["redes"]:
            key = f"{p['n']}/{r}"
            if key in state:
                continue
            try:
                if r == "ig" and not ig_id:
                    ig_id = api("GET", page, fields="instagram_business_account")["instagram_business_account"]["id"]
                pid = ig(ig_id, p) if r == "ig" else fb(page, p)
                state[key] = {"id": pid, "at": datetime.now(CDMX).isoformat(timespec="seconds")}
                json.dump(state, open(STATE, "w"), indent=1, ensure_ascii=False)
                print("publicado:", key, pid)
            except Exception as e:
                print("ERROR:", key, e)
                errores.append(key)
    return 1 if errores else 0


if __name__ == "__main__":
    sys.exit(main())
