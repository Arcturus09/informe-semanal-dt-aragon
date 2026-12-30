# Informe semanal de noticias · DT Comercio e ICEX Aragón

Bot que cada día revisa los boletines oficiales y la prensa, guarda lo que encaja con las palabras clave y cada **lunes** publica el informe de la semana anterior en una página web y lo envía por correo.

- **Web del informe:** https://arcturus09.github.io/informe-semanal-dt-aragon/
- **Puntos y palabras de Posibles Intel:** [`config/posibles_intel.yml`](config/posibles_intel.yml)
- **Resto de apartados y medios:** [`config/palabras_clave.yml`](config/palabras_clave.yml)
- **Manual de uso:** [MANUAL.md](MANUAL.md)

Funciona entero en GitHub Actions: no hay que instalar nada en ningún ordenador.

## Fuentes

| Fuente | Cómo se lee |
|---|---|
| BOE y BOA | Datos abiertos oficiales |
| Heraldo de Aragón, Aragón Hoy, Go Aragón, Aragón Digital | RSS propio y, para lo que ya no está en él, Google Noticias |
| elEconomista | Solo titulares, por Google Noticias (su web no admite el acceso automático) |
| Agencia EFE | Google Noticias (sus canales RSS no funcionan) |

## Código

- `bot/recoger.py`: lee las fuentes y completa enlaces y entradillas.
- `bot/analisis.py`: palabras, puntos, apartados y agrupación por asuntos.
- `bot/informe.py`: página web y correo.

## Seguro del buzón oficial

El bot **no puede enviar nada al buzón oficial** mientras la variable `ENVIO_OFICIAL` no valga exactamente `ACTIVADO`. Con el valor `DIRECCION` se añade una única dirección personal de la oficina, nunca el buzón. Sin la variable, solo envía a la dirección de pruebas y bloquea cualquier dirección `mineco.es`, `.gob.es` o `icex.es`. Detalles en el manual.
