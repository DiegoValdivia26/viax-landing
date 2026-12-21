# Publicación automática de Viaxi en Instagram y Facebook

- Cada carpeta en `piezas/` es una publicación: `AAAA-MM-DD_<ID>`, con `pieza.json`, `copy.txt` y la imagen (`01.jpg`; varias = carrusel) o `reel.mp4`.
- La hora de `pieza.json` es de CDMX. GitHub puede tardar un rato después de esa hora.
- **El merge es la aprobación.** Lo nuevo llega en un pull request; al hacer merge a `main` queda programado. Lo que no se mergea no sale.
- Para detener una pieza ya mergeada: `"pausa": true` en su `pieza.json`.
- `publicado.json` registra lo que ya salió; nada se repite.
- Necesita el secret `META_PAGE_TOKEN` (página Viaxi.app, con permisos de publicación en IG y FB).
- Prueba: Actions, Publicar en redes, Run workflow con "prueba" marcado.
- Los colaboradores reciben una invitación en Instagram y la tienen que aceptar.
