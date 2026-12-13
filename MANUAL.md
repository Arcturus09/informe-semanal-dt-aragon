# Manual de uso

Todo se hace desde la web de GitHub, sin instalar nada ni tocar código.

---

## 1. Cambiar las palabras clave

1. Abre [`config/palabras_clave.yml`](config/palabras_clave.yml) y pulsa el **lápiz** (arriba a la derecha).
2. Cada apartado del informe tiene:
   - **`prensa`**: búsquedas en Heraldo y EFE. Se escriben como en Google: `"frase exacta"`, `palabra1 palabra2` (las dos), `A OR B` (una u otra).
   - **`boletines`**: palabras que se buscan en los **títulos** del BOA y del BOE. Basta con que aparezca una. Da igual mayúsculas o tildes.
3. Para **añadir** una búsqueda, copia una línea de la lista y cámbiale el texto, respetando los espacios del principio y las comillas simples `'...'`.
4. Pulsa **Commit changes** (botón verde).
5. En un par de minutos se genera una **vista previa** con los últimos 7 días: https://arcturus09.github.io/informe-semanal-dt-aragon/borrador.html

> Si algo sale mal (por ejemplo, se borró un espacio), la pestaña **Actions** mostrará la ejecución en rojo. Basta con deshacer el cambio desde el historial del archivo (**History**).

Para **quitar ruido** (noticias que se cuelan), añade palabras a `descartar_si_contiene` al final del archivo.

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
| `DESTINATARIOS` | el buzón oficial (se puede poner ya; el seguro impide usarlo) |

Los secretos no los ve nadie, ni siquiera quien tenga acceso al repositorio.

### 3.3 Probar el correo
**Actions** → **Informe semanal** → **Run workflow** → elige **vista-previa-y-correo** → **Run workflow**. Llegará un correo marcado **[PRUEBA]** a la dirección de pruebas.

---

## 4. El seguro del buzón oficial

Mientras no se active, el bot **solo** envía a `CORREO_PRUEBAS` y bloquea cualquier dirección oficial (`mineco.es`, `.gob.es`, `icex.es`), aunque esté escrita en `DESTINATARIOS`.

**Para activar el envío oficial** (solo cuando se decida):
**Settings** → **Secrets and variables** → **Actions** → pestaña **Variables** → **New repository variable**:
- Nombre: `ENVIO_OFICIAL`
- Valor: `ACTIVADO`

**Para desactivarlo**, borra la variable o cambia su valor.

---

## 5. Ejecutar a mano

**Actions** → **Informe semanal** → **Run workflow**:
- **vista-previa**: recoge los últimos días y genera `borrador.html`. No envía nada.
- **vista-previa-y-correo**: igual, y manda un correo de prueba.
- **informe-del-lunes**: fuerza el informe oficial de la semana anterior (y lo envía según el seguro).

---

## 6. Si algo falla

- **Actions** muestra cada ejecución. En rojo = error; al pulsar se ve el motivo.
- `data/diagnostico.json` indica, para cada fuente, cuántas consultas se hicieron, cuántas coincidencias hubo y los errores.
- Si una web oficial cambia su formato (BOE o BOA), puede dejar de leerse esa fuente; las demás siguen funcionando.
- GitHub Actions a veces retrasa las ejecuciones programadas unos minutos (raramente, más de una hora).
