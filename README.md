# Informe semanal de noticias · DT Comercio e ICEX Aragón

Bot que cada día revisa el **BOE**, el **BOA**, **Heraldo de Aragón** y la **Agencia EFE**, guarda las noticias que encajan con las palabras clave y cada **lunes a primera hora** publica el informe de la semana anterior (con enlaces) en una página web y, si está configurado, lo envía por correo.

- **Web del informe:** https://arcturus09.github.io/informe-semanal-dt-aragon/
- **Cambiar palabras clave:** [`config/palabras_clave.yml`](config/palabras_clave.yml)
- **Manual de uso:** [MANUAL.md](MANUAL.md)

Funciona entero en GitHub Actions: no hay que instalar nada en ningún ordenador.

## Cómo funciona

| Cuándo | Qué hace |
|---|---|
| Cada día (≈5:20 h) | Lee el sumario del BOE (API de datos abiertos), el BOA (datos abiertos JSON) y busca en Heraldo y EFE vía Google Noticias. Guarda lo que encaja en `data/noticias.json`. |
| Cada lunes | Además, monta el informe de lunes a domingo anteriores en `docs/informes/AAAA-MM-DD.html`, actualiza el archivo y envía el correo. |
| Al cambiar las palabras clave | Genera una vista previa de los últimos 7 días en `docs/borrador.html`, sin enviar nada. |

`data/diagnostico.json` resume la última ejecución: cuántas consultas se hicieron a cada fuente, cuántas coincidencias hubo y si alguna falló.

## Seguro del buzón oficial

El bot **no puede enviar nada al buzón oficial** mientras la variable `ENVIO_OFICIAL` no valga exactamente `ACTIVADO`. Hasta entonces solo envía a la dirección de pruebas y bloquea cualquier dirección `mineco.es`, `.gob.es` o `icex.es`. Detalles en el manual.
