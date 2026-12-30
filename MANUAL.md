# Manual de uso

Todo se hace desde la web de GitHub, sin instalar nada ni tocar código.

---

## 1. Cambiar las palabras clave y los puntos

Hay dos archivos, y los dos se editan igual:

| Quiero cambiar... | Archivo |
|---|---|
| Qué entra en **Posibles Intel**: palabras, puntos, mínimo, empresas extranjeras, exclusiones | [`config/posibles_intel.yml`](config/posibles_intel.yml) |
| Los **demás apartados**, los medios y los filtros del BOA y el BOE | [`config/palabras_clave.yml`](config/palabras_clave.yml) |

1. Abre el archivo y pulsa el **lápiz** (arriba a la derecha).
2. Para **añadir** una palabra, copia una línea de la lista y cámbiale el texto. Respeta los espacios del principio y las comillas simples: `- 'litio'`.
3. Pulsa **Commit changes** (botón verde).
4. A los 10-15 minutos hay una **vista previa** con los últimos 7 días, sin enviar ningún correo: https://arcturus09.github.io/informe-semanal-dt-aragon/borrador.html

**Cómo se leen las palabras:** completas, en singular y plural, sin distinguir mayúsculas ni tildes. Con un asterisco al final vale cualquier terminación: `'inaugur*'` sirve para inaugura, inaugurará e inauguración. Las listas `boletines` son distintas: ahí basta el principio de la palabra.

### Cambios habituales en Posibles Intel

- **Empresa que quieres vigilar:** añádela a `empresas_aragonesas` (suma 3 puntos si se compra, se vende o se fusiona) o a `otras_empresas`. El bot la buscará sola.
- **Proyectos de energía:** solo puntúan desde 10 MW o 5 millones de euros. Se cambia en `energia_minimo_...`. Si un proyecto grande no lo dice en sus noticias, apúntalo en `energia_proyectos_grandes`.
- **Noticias judiciales, cursos o premios:** las palabras que restan están en `policial_o_judicial` y `actos_y_formacion`.
- **Entran demasiadas o muy pocas:** cambia `minimo_para_entrar` (ahora 5).
- **Una empresa extranjera no puntúa:** añádela a la lista `"Empresa extranjera"`.
- **Un mismo hecho sale repetido:** añádelo a `asuntos`, con sus `palabras` y lo que tiene que aparecer además (`y_ademas`).
- **Ver también las noticias nacionales en «Otras noticias económicas»:** en `palabras_clave.yml`, pon `resto_economia_solo_aragon: false`.
- **Quitar «Otras noticias económicas»:** en `palabras_clave.yml`, deja `apartado_resto_economia: ""`.
- **Se cuela algo que no interesa:** añade la palabra a `deportes_sucesos_ocio`. Dejará de salir en los demás apartados y restará 3 puntos en Posibles Intel.
- **Una empresa se llama como una palabra corriente** (Avanza): añádela también a `distinguir_mayusculas`. Solo contará con mayúscula y si no abre la frase.
- **Contratos públicos:** solo interesan si los gana una empresa extranjera o si una aragonesa gana uno en el exterior. Se cambia en `contratos_publicos` y `fuera_de_espana`.
- **Judicial, huelgas, obras y actos solidarios:** se quitan de Empresas y Federaciones con la lista `ruido` de `palabras_clave.yml`. Lo judicial, las huelgas y las obras se mantienen si afectan a un tema estratégico, a la logística o a una empresa de las listas. Si falta una empresa grande, añádela.
- **Aranceles y treguas sin relación con Aragón:** máximo 3 por semana (`maximo_nacionales_limitados`).
- **Fecha:** manda la de publicación original. Lo publicado antes de la semana no entra, aunque el medio lo vuelva a mover.
- **Empresas de servicios** (Avanza): solo salen por contratos, inversiones o compraventas. Se añaden en `empresas_de_servicios`.
- **Averías y ciberataques:** no salen, salvo que afecten a una infraestructura crítica o a otra empresa seguida (`incidencias`, `infraestructura_critica`).
- **Inversión extranjera en Aragón** y **aragonesas que ganan un contrato o abren sede fuera:** suman 3 puntos. Los países están en `fuera_de_espana`.
- **BOE que entra siempre** (SOIVRE, Secretaría de Estado de Comercio, ferias comerciales): `boletines_siempre`, en `palabras_clave.yml`.
- Las palabras nuevas de temas y empresas **se buscan solas** en Heraldo, elEconomista y EFE.

> Si algo sale mal (por ejemplo, se borró un espacio), la pestaña **Actions** mostrará la ejecución en rojo. Basta con deshacer el cambio desde el historial del archivo (**History**).

---

## 2. Activar la página web (una sola vez)

1. **Settings** → **Pages**.
2. En *Build and deployment* → *Source*: **Deploy from a branch**.
3. *Branch*: **main** y carpeta **/docs** → **Save**.

A los pocos minutos la web estará en https://arcturus09.github.io/informe-semanal-dt-aragon/

---

## 3. Configurar el correo

### 3.1 Cuenta de Gmail que envía
1. Crea una cuenta de Gmail dedicada (por ejemplo, `informe.dt.aragon@gmail.com`).
2. Activa la **verificación en dos pasos** (Cuenta de Google → Seguridad).
3. Crea una **contraseña de aplicación**: https://myaccount.google.com/apppasswords (ponle de nombre «Informe semanal»). Te dará 16 letras.

### 3.2 Guardar los datos en GitHub (nunca en el código)
**Settings** → **Secrets and variables** → **Actions** → pestaña **Secrets** → **New repository secret**:

| Nombre | Valor |
|---|---|
| `GMAIL_USUARIO` | la dirección de Gmail que envía |
| `GMAIL_CONTRASENA_APP` | las 16 letras de la contraseña de aplicación |
| `CORREO_PRUEBAS` | la dirección donde llegan las pruebas |
| `CORREO_DIRECCION` | una sola dirección personal de la oficina, para el paso intermedio |
| `DESTINATARIOS` | el buzón oficial (se puede poner ya; el seguro impide usarlo) |

Los secretos no los ve nadie, ni siquiera quien tenga acceso al repositorio.

### 3.3 Probar el correo
**Actions** → **Informe semanal** → **Run workflow** → elige **vista-previa-y-correo** → **Run workflow**. Llegará un correo marcado **[PRUEBA]** a la dirección de pruebas.

---

## 4. El seguro del buzón oficial

Mientras no se active, el bot **solo** envía a `CORREO_PRUEBAS` y bloquea cualquier dirección oficial (`mineco.es`, `.gob.es`, `icex.es`), aunque esté escrita en `DESTINATARIOS`.

Se cambia de fase con una sola variable:
**Settings** → **Secrets and variables** → **Actions** → pestaña **Variables** → **New repository variable**, con el nombre `ENVIO_OFICIAL`:

| Valor | Quién recibe el informe |
|---|---|
| (no existe) | solo `CORREO_PRUEBAS` |
| `DIRECCION` | `CORREO_PRUEBAS` y `CORREO_DIRECCION`; el buzón oficial sigue bloqueado |
| `ACTIVADO` | `DESTINATARIOS` (el buzón oficial). Solo cuando se decida |

**Para desactivarlo**, borra la variable: vuelve a enviarse solo a pruebas.

---

## 5. Ejecutar a mano

**Actions** → **Informe semanal** → **Run workflow**:
- **vista-previa**: recoge los últimos días y genera `borrador.html`. No envía nada.
- **vista-previa-y-correo**: igual, y manda un correo de prueba.
- **informe-del-lunes**: fuerza el informe oficial de la semana anterior (y lo envía según el seguro).

---

## 6. Si algo falla

- Si una fuente no responde, **el informe sale igual** y lo avisa al final, en «Avisos sobre las fuentes».
- **Actions** muestra cada ejecución. En rojo = error; al pulsar se ve el motivo.
- `data/diagnostico.json` indica, para cada fuente, su estado, cuántos titulares se leyeron y los errores.
- GitHub retrasa las tareas programadas, a veces varias horas. Por eso las del lunes se piden desde la noche del domingo, y hay varias por si alguna no llega. Solo la primera envía el informe.

## 7. Repetir una semana pasada

Necesita Python: `python -m bot.recoger --desde 2026-12-14 --hasta 2026-12-20` y después `python -m bot.informe --semana 2026-12-21` (el lunes de publicación). No envía correos.
