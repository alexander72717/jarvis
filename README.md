# J.A.R.V.I.S. — tu asistente local que nunca se queda sin tokens

Un JARVIS que corre en tu PC, habla, escucha, ve tu pantalla, controla Windows, vigila tu servidor CasaOS
y te responde en el teléfono. **Todo es gratis**: en vez de depender de una sola IA, rota entre **13 proveedores
de IA con capa gratuita**. Cuando uno se agota, salta al siguiente sin que lo notes.

```
            ┌──────────── tú ────────────┐
       voz / texto / Telegram / imagen
                     │
              ┌──────▼──────┐   memoria (SQLite) · recordatorios · protocolos
              │   AGENTE    │── 31 herramientas: web, clima, noticias, PC, pantalla, servidor…
              └──────┬──────┘
              ┌──────▼──────┐   elige la mejor ranura libre (proveedor × modelo × llave)
              │   ROUTER    │   429 → enfría lo que pide el proveedor → siguiente
              └──────┬──────┘
   Gemini · Groq · Cerebras · Mistral · GitHub · OpenRouter · NVIDIA · SambaNova
   Cohere · Cloudflare · HuggingFace · Ollama (offline) · Pollinations (sin registro)
```

## Arranque en 1 clic

Doble clic en **JARVIS** en el escritorio (o en `JARVIS.bat`). Se abre como app.
La primera vez instala todo solo. Funciona **sin ninguna llave** con el proveedor de emergencia
(Pollinations), pero es lento: pon al menos Groq y Gemini (2 minutos, sin tarjeta) y responde en ~1 s.

### Poner las llaves (todas gratis)
En la interfaz: **⚙ Ajustes → Llaves de IA gratis** → pega y "Guardar y conectar". O edita `.env`.

| Proveedor | Dónde | Por qué vale la pena |
|---|---|---|
| Groq | console.groq.com/keys | Rapidísimo. Kimi K2, GPT-OSS 120B, Llama. **También da Whisper (voz → texto)** |
| Google Gemini | aistudio.google.com/apikey | Cuota **por modelo** (6 bolsas), con visión: "mira mi pantalla" |
| Cerebras | cloud.cerebras.ai | Miles de tokens/seg, GPT-OSS 120B, Qwen 235B |
| Mistral | console.mistral.ai | Plan Experiment: muchísimos tokens al mes |
| GitHub Models | github.com/settings/personal-access-tokens | GPT-4.1 y GPT-4o gratis (permiso *Models: read*) |
| OpenRouter | openrouter.ai/settings/keys | Descubre solo **todos** los modelos `:free` del momento |
| NVIDIA NIM | build.nvidia.com | DeepSeek, Kimi, Qwen… |
| SambaNova, Cohere, Cloudflare, Hugging Face | ver `.env.example` | Más reservas |
| Ollama | ollama.com | 100% offline, en el PC o **en tu CasaOS** |

> Puedes poner varias llaves del mismo proveedor separadas por coma; cada una suma su propia cuota.

## Por qué es mejor que Jarvis

- **Nunca se queda sin cerebro.** La unidad de rotación es *proveedor × modelo × llave*: con 6 proveedores
  configurados tienes ~35 bolsas de cuota independientes. Lee los `retry-after` reales de cada API
  ("try again in 1m30s", `retryDelay`, cuotas diarias) y enfría exactamente lo necesario. Si una cuenta
  agota su cuota diaria, se enfrían todos sus modelos de una vez. Si un proveedor se cae **a mitad de
  respuesta**, la reinicia con otro. Los catálogos se auto-descubren al arrancar: si un modelo gratis
  desaparece o sale uno nuevo, se adapta solo.
- **Tres estrategias**: *Equilibrio* (reparte la carga para que ninguna cuota se agote antes de tiempo),
  *Calidad* (siempre el mejor libre) y *Velocidad* (el de menor latencia medida).
- **Modelos sin herramientas también sirven**: si un modelo no soporta *function calling*, JARVIS le
  enseña un protocolo de texto y sigue usando herramientas igual.
- **Ahorra el cerebro grande**: tareas de fondo (aprender datos tuyos) van a modelos rápidos.
- **Matriz neuronal en vivo**: el reactor muestra cada IA como un nodo; verás el rayo cuando rota.
- **Aprende de ti**: cada pocos mensajes extrae datos duraderos y los recuerda (los ves/borras en Ajustes).
- **Te ve**: botón 👁 o "Jarvis, mira mi pantalla" → captura + IA con visión. También puedes pegar imágenes.
- **En tu bolsillo**: bot de Telegram con notas de voz (te responde con voz) y confirmaciones con botones.
- **Protocolos**: "Jarvis, protocolo trabajo" abre tus apps. Pídele que cree protocolos nuevos por voz.
- **Pide permiso** antes de comandos, archivos, apagar el PC o tocar el servidor (modal o "sí"/"no" por voz).

## Voz

- **Palabra clave**: activa el interruptor «JARVIS» y di *"Jarvis, ¿qué clima hace?"*. Si solo dices
  "Jarvis", te responde con un tono y espera la orden. Decir "Jarvis" mientras habla lo interrumpe.
- **Ctrl + Espacio** o el micrófono: hablar una vez. **Esc**: callarlo.
- Voces neuronales gratis de Microsoft (edge-tts). Cambia la voz y velocidad en Ajustes.
- Reconocimiento: el del navegador (Edge/Chrome). En otros navegadores usa Whisper de Groq.

## Herramientas (31)

Web y conocimiento: `buscar_web`, `leer_web`, `noticias`, `wikipedia`, `clima`, `calcular`, `fecha_hora`.
Memoria: `recordar`, `buscar_memoria`, `olvidar`, recordatorios (`crear/listar/cancelar`).
PC: `abrir` (cualquier app del menú Inicio/escritorio por nombre aproximado), `multimedia` (volumen, pausa,
siguiente), `ver_pantalla`, `portapapeles`, `estado_sistema`, archivos, `ejecutar_comando`⚠, `energia`⚠.
Servidor: `servidor_estado`, `servidor_comando`⚠, `servidor_encender` (Wake-on-LAN).
Otros: protocolos, `estado_ia` ("¿cuántos tokens me quedan?"), `enviar_al_telefono`.  ⚠ = pide confirmación.

## Telegram (JARVIS desde cualquier lugar, gratis)

1. En Telegram habla con **@BotFather** → `/newbot` → copia el token a `TELEGRAM_TOKEN`.
2. Reinicia JARVIS y escríbele a tu bot: te responde con tu ID. Ponlo en `TELEGRAM_USUARIOS`.
3. Los recordatorios también te llegan al teléfono. No abre puertos (usa long polling).

## Servidor CasaOS (24/7)

Con el PC apagado, JARVIS puede vivir en tu servidor (sin las herramientas de escritorio):

```powershell
powershell -ExecutionPolicy Bypass -File scripts\desplegar_casaos.ps1 -Servidor 192.168.1.50 -Usuario casaos
```

O en CasaOS: *App Store → + → Instalar app personalizada → importar* `docker-compose.yml`.
Abre `http://IP-del-servidor:8765`; la primera vez pide la clave que aparece en los logs
(o pon la tuya en `JARVIS_CLAVE`). Instala **Ollama** desde la App Store de CasaOS y tendrás IA offline
como último respaldo para todos tus dispositivos. Para que el PC consulte el servidor, llena
`SERVIDOR_HOST`/`SERVIDOR_USUARIO` y configura una llave SSH (`ssh-keygen` + `ssh-copy-id`).

## IA local en el servidor (ilimitada)

`scripts/ollama_servidor.sh` instala Ollama en el CasaOS con límites (máx. 4 hilos con prioridad baja,
5 GB de RAM, un modelo, se descarga tras 10 min sin uso) y usa la GPU NVIDIA si existe.
Modo por defecto `IA_LOCAL_MODO=auto`: la conversación va a la nube (1–3 s) y la IA local hace el
trabajo de fondo (aprender de ti) cuando nadie está hablando; si las cuotas gratis bajan del 30 %,
JARVIS pasa solo a «local primero». Otros modos: `siempre`, `fondo`, `no` (también en Ajustes).
En modo local, lo difícil (programar, explicar, analizar, pantalla, Notion…) sigue yendo a una IA
potente, y si la local intenta «fingir» una acción sin usar la herramienta, se descarta y escala.

## Un solo JARVIS en el PC y en el celular

```
 📱 celular ──(Tailscale, HTTPS)──► 🧠 cerebro en el servidor (Docker): memoria, historial, recordatorios, IAs
 💻 PC ───────── «nodo» ──────────┘   el PC le presta: abrir apps, Spotify, volumen, pantalla, Notion…
```

1. En el servidor: `docker compose up -d --build` con su propio `.env` (`JARVIS_HOST=0.0.0.0`,
   una `JARVIS_CLAVE` larga, tus llaves y `OLLAMA_URL=http://host.docker.internal:11434/v1`).
2. HTTPS solo dentro de Tailscale (para el micrófono del celular):
   `sudo tailscale serve --bg --https=8443 http://127.0.0.1:8765`
3. En el `.env` del PC: `JARVIS_HUB=http://<ip-tailscale>:8765`, `JARVIS_HUB_CLAVE=<la misma clave>`,
   `JARVIS_CELULAR_URL=https://<servidor>.<tailnet>.ts.net:8443`.
4. En el PC: ⚙ → **📱 Conectar el celular** muestra un QR de un solo uso (15 min). Con Tailscale
   encendido en el celular, escanéalo y queda conectado.

**Archivos entre dispositivos** (pasan por tu servidor, dentro de Tailscale, y se borran a los 7 días):
- PC → celular: «mándame al celular la factura que tengo en el escritorio» → JARVIS la busca en el PC
  y aparece una tarjeta para descargarla en todas tus pantallas.
- Celular → PC: en Android, **Compartir → JARVIS** (app instalada) o el 📎 de la app; luego
  «guárdalo en el escritorio del PC». Nunca sobrescribe y nunca envía archivos con llaves (.env, SSH, .pem).
- Por seguridad del navegador, la app no puede explorar sola los archivos del celular: tú eliges qué compartir.

Lo que dices en un dispositivo aparece en vivo en el otro. Desde el celular puedes pedir cosas al PC
(«baja el volumen de mi PC», «abre Spotify») si está encendido; si el servidor cae, el PC sigue solo.

## Panel lateral y lienzo visual

- **Panel lateral** (`JARVIS-lateral.bat`): una pestañita de luz en el borde de la pantalla; al tocarla, JARVIS se
  desliza desde ese lado (orbe y respuesta) y se vuelve a guardar cuando sigues con otra cosa. Clic derecho: fijarlo
  abierto, cambiar de lado o abrir la ventana grande. Usa su propio perfil de Edge, aparte de tu navegador.
- **Lienzo visual**: cuando ver ayuda más que oír («muéstrame cómo está el PC», «explícame a fondo…») JARVIS dibuja
  junto al chat un panel tipo HUD con medidores, diagramas animados, pasos o comparaciones. Va en un marco aislado,
  sin acceso a la página ni a internet.
- **Voz**: en Edge habla con la voz integrada del navegador (empieza en ~0,1 s); el núcleo queda de respaldo. En
  Ajustes también salen las voces «Multilingual» (las más naturales) y `VOZ_TONO` en `.env` cambia el tono.
- JARVIS responde de memoria lo que ya sabe y busca en internet solo lo reciente; si una acción tarda, te dice
  «en ello» mientras trabaja. Nuevas herramientas: `cerrar` (como darle a la X) y `crear_carpeta`.

Ideas tomadas de [Maicol](https://github.com/streamlinxcompany-creator/Maicol), una versión modificada de JARVIS;
sin sus cambios de permisos: todo lo delicado sigue pidiendo confirmación.

## Claude Code: el experto para lo difícil

Para lo que supera a las IAs gratis (programar, revisar un proyecto, encontrar un error difícil, investigar a
fondo), JARVIS le pasa la tarea a **Claude Code con tu propia cuenta de Claude** (no usa la API ni llaves; el plan
Pro comparte su límite con el chat). Instálalo una vez en PowerShell:

```powershell
irm https://claude.ai/install.ps1 | iex
```

Abre una terminal nueva, escribe `claude` e inicia sesión con tu cuenta. Después:
- «Jarvis, pregúntale a Claude por qué falla el robot de carritos» → solo lee y responde, no cambia nada.
- «Encárgale a Claude que agregue X al proyecto JARVIS» → trabaja de verdad (edita archivos de esa carpeta);
  JARVIS te pide confirmación antes.
- Corre en segundo plano: sigues hablando con JARVIS y te avisa en tus pantallas cuando Claude termina.
- «Dile a Claude que también…» sigue la misma conversación; «¿qué te respondió Claude?» muestra todo.

## Modos

«Jarvis, modo juego» → pone música para jugar y abre Steam, o el juego que pidas («modo juego, quiero jugar
Battlefield»: lo busca en tu biblioteca de Steam). «Modo trabajo» → pone música para concentrarte y pregunta
**en qué vas a trabajar**: una PCB (KiCad), código (VS Code + GitHub Desktop), diseño 3D (Fusion + Bambu Studio),
el robot VEX (VEXcode IQ) o Arduino, y abre lo que corresponde. Mientras un modo está activo JARVIS cambia su
estilo (en juego responde en una frase; en trabajo, directo y técnico). «Sal del modo» deja el volumen como estaba.

El **modo noche** se activa solo al atardecer (la hora real de tu ciudad) si no hay otro modo, baja el volumen y
pone a JARVIS tranquilo; se apaga a las 6:00. Si lo apagas a mano, esa noche no vuelve. Crea o cambia modos por voz:
«crea un modo estudio con lofi y Notion», «en modo trabajo, para web abre VS Code». Todo vive en `data/modos.json`.

## Impresión 3D con Bambu Lab

«Jarvis, abre el soporte de la cámara» → busca el STL/3MF/OBJ/STEP en el PC y abre un **visor 3D** en tus
pantallas (PC y celular): lo giras y acercas, y ves **todas las piezas** como el árbol de Fusion (componentes del
3MF o cuerpos sueltos del STL). Marca solo lo que quieres imprimir (tocándolo en el visor o en la lista) y cuántas
copias de cada pieza o de todo.

- **Ajustes**: perfil *Básico* (0,20 mm, 2 paredes, 15 %) para lo normal, o *Resistente*, *Rápido*, *Detalle*;
  y si hace falta, paredes, relleno y patrón, soportes (árbol, normal, solo desde la cama), altura de capa,
  borde y material.
- **Platos**: Bambu Studio orienta cada pieza y las acomoda en la cama; si no caben, salen varios platos.
- **Impresoras**: revisa todas las de tu cuenta (en casa o no: va por la nube), descarta las ocupadas, lee los
  colores de cada AMS y reparte **un plato por impresora libre** con el color pedido, laminado para su modelo
  (A1, X1 Carbon…). Los platos que no alcanzan quedan en espera: «imprime los pendientes».
- «Planear» muestra platos, tiempos y gramos sin enviar nada; «Imprimir» pregunta antes de enviar.
  Por voz: «imprime 3 copias del cuerpo 4 en negro con soportes y 4 paredes».

**Vigilancia**: cada 3 minutos JARVIS revisa las impresoras a las que mandó algo y te avisa en todas tus
pantallas (y en Telegram) si una se detiene por un error —con su código, p. ej. «Introduzca el filamento…
[07FF-8006]»—, si lleva 15 min sin avanzar o cuando termina. Los platos en espera se mandan solos cuando se
libera una impresora con el color. Por voz: «¿cómo van las impresiones?», «pausa / reanuda / cancela la de la
Taller». Para esto activa en Bambu Studio *Preferencias → Administración de varios dispositivos* (y elige
ahí hasta 6 impresoras): JARVIS lee esa tabla con el OCR de Windows. Todo trabaja en segundo plano en su propia ventana, «JARVIS-trabajo»: se abre detrás de tus ventanas, no mueve
tu ratón y, si al enviar o confirmar tiene que traer Bambu Studio al frente un instante, te devuelve el foco.
Déjala abierta, sin minimizar. Para trabajar tú en un archivo: «abre el soporte de la cámara en Bambu».

Requisitos: **Bambu Studio** instalado con tu cuenta iniciada. No hace falta el «Modo desarrollador»: conservas
la nube y Bambu Handy, porque JARVIS lamina con la línea de comandos de Bambu Studio y envía cada plato desde su
ventana «Enviar trabajo de impresión». Placa por defecto: PEI texturizada.
Un solo color por plato; las casillas vacías o con un material incompatible se ignoran.

## Analíticas, avisos, proactivo, habilidades y control remoto

Ideas del fork Maicol, adaptadas al cerebro en el servidor y sin sus permisos flojos.

- **«Saca analíticas»:** un tablero de tarjetas conectadas para pensar una idea en voz alta. JARVIS pregunta, anota y se ve en vivo en el panel de todas las pantallas. Se guarda en `data/tableros/` del cerebro.
- **Avisos al celular:** ⚙ → «🔔 Avisos en este celular» activa notificaciones push aunque JARVIS esté cerrado. Requiere abrir el celular por HTTPS.
- **«Avísame cuando…»:** vigila en el PC que un programa se cierre o se abra, que termine una descarga, que el PC se desocupe o que aparezca un archivo.
- **Proactivo:** comenta lo que de verdad importa (disco lleno, app colgada, batería) y ofrece lo que sueles abrir a esa hora. Un comentario cada 25 min como mucho, nunca en modo juego o noche. `PROACTIVO=0` en el `.env` del PC lo apaga.
- **Habilidades:** lo que Claude Code resuelve una vez queda como script en `data/habilidades/`. Cada ejecución pide confirmación.
- **Control remoto:** pantalla del PC en vivo con ratón y teclado desde un celular emparejado. **Apagado por defecto:** se prende con ⚙ → «Prender el control remoto» o diciendo «prende el control remoto» (pide confirmación). Queda guardado como `CONTROL_REMOTO` en el `.env` del PC, y las pantallas del PC avisan cuando alguien lo toma. La IA solo puede abrir el panel, no mover nada.

## Para usarlo de verdad cada día

JARVIS arranca solo con Windows: `scripts/instalar_inicio.ps1` lo deja en la pestaña del borde, sin ventanas (con `-Quitar` se deshace). La primera vez que te sientas al PC por la mañana, el panel sale y te cuenta lo del día, una sola vez y nunca en modo juego o enfoque.

## Tareas programadas y resumen de la mañana

«Todos los días a las 7 dame mi resumen», «los lunes a las 9 revisa cómo van las impresoras». El cerebro las hace solo y te avisa en las pantallas y en el celular.

Corren sin nadie presente: lo que pediría confirmación se deniega, y una tarea no puede crear otras. En el servidor, define `TZ` en su `.env` (por ejemplo `TZ=America/Bogota`) o las horas saldrán corridas.

## La isla

En el PC, JARVIS es solo una isla gris arriba al centro de la pantalla, con el aspecto de Windows 11 (esquinas y sombra del sistema, tu tema claro u oscuro). Muestra lo que vale la pena ver de un vistazo: la canción que suena con su portada, un aviso, cuando JARVIS habla o lo que viene en menos de una hora; sin nada de eso queda en reposo como una cápsula pequeña. Al pasar el ratón crece con los controles de música y lo próximo de tu día. Un clic (o la tecla rombo) despliega la conversación debajo de ella, y se vuelve a guardar cuando sigues con otra cosa; clic derecho para dejarla abierta o salir. Se aparta en juegos o presentaciones a pantalla completa. Toda la interfaz, también la del celular, va en grises: el estado de JARVIS se lee en el brillo y el pulso del orbe. La dibuja `scripts/jarvis_lateral.pyw` con `scripts/jarvis_isla.py`.

## Mejora nocturna

Cada noche a las 11 (o al encender el PC, si estaba apagado) JARVIS junta lo que le falló en el día: errores del registro, herramientas que fallaron y las veces que lo corregiste («eso no es», «no funcionó»). Si hay algo, Claude Code lo arregla en una copia aparte (rama `mejora/AAAA-MM-DD`); lo que parezca una llave se tapa antes de enviárselo. Por la mañana el saludo te cuenta qué arregló. Nada se ejecuta ni se aplica hasta que dices «aplica las mejoras»: entonces corre todas las pruebas sin tu `.env` y, si pasan, lo mezcla, lo sube al servidor (necesita `SERVIDOR_USUARIO` en el `.env`) y reinicia. También puedes pedir «revisa ya cómo funcionaste hoy» o «descarta los arreglos». Usa el cupo de tu cuenta de Claude.

## Calendario

Lo que tienes que hacer tú: «anota para el viernes el examen», «todos los días repasar inglés», «¿qué tengo el jueves?», «ya terminé el informe» o «muéstrame la semana». El botón del calendario abre la semana completa, donde también puedes agregar, marcar y quitar. El saludo de la mañana incluye lo del día. Vive en el cerebro, así que es el mismo en el PC y en el celular.

## Memoria por proyecto y cierre del día

«¿En qué quedamos con el cohete?» devuelve decisiones, pendientes y notas de ese proyecto, desde cualquier pantalla. JARVIS las anota solo cuando se decide algo. «Programa mi cierre del día a las 9» te cuenta cada noche qué se hizo y qué sigue.

## Atajos del PC

- **Win+Shift+J:** selecciona un texto o un error en cualquier programa y JARVIS te lo traduce o explica en español, en pocos segundos.
- **Win+Shift+K:** dicta, y lo que digas se escribe donde esté el cursor. Otra pulsación termina.
- «¿Qué copié sobre el sensor?» busca en lo que copiaste. El historial vive solo en la RAM y no guarda lo que parece una contraseña.
- «Modo enfoque 50 minutos» calla a JARVIS y las notificaciones de Windows, y te avisa al terminar.

## Copias de seguridad y registro

Cada noche se guarda una copia de la memoria, los tableros, los modos, las tareas y las habilidades en `data/respaldos/` (las últimas 7, sin claves). El PC enlazado se trae también la del cerebro, así un disco dañado en el servidor no se lleva todo. Para restaurar, detén JARVIS y descomprime el `.zip` dentro de `data/`.

Pregunta «¿qué has hecho hoy?» para ver cada acción, desde dónde se pidió y si se autorizó.

## Cámara de las impresoras y piezas desde una idea

«¿Cómo va la impresora?» mira por la cámara con la IA. Mientras JARVIS vigila una impresión, revisa cada 15 minutos y, si ve un fallo dos veces seguidas, avisa. Nunca cancela solo. Con la luz de la impresora apagada no puede ver nada, y lo dice.

«Diseña un soporte de 40 mm para este sensor» escribe el modelo, genera el STL con [OpenSCAD](https://openscad.org) (`winget install OpenSCAD.OpenSCAD`) y lo abre en el visor 3D. Imprimirlo sigue pidiendo confirmación.

## JARVIS para tus amigos

Versión autónoma: no usa tus llaves ni se conecta a tu PC. Cada amigo puede poner sus llaves gratis
(se guardan solo en su equipo); sin llaves funciona con Pollinations (1 respuesta cada 30 s).

- **PC:** `python movil/empaquetar_pc.py` genera `dist/JARVIS-para-amigos.html`, un solo archivo de
  ~90 KB. Se comparte por WhatsApp/Drive y se abre con doble clic en Chrome o Edge (en Edge suena mejor:
  trae voces neuronales). Incluye clima, búsqueda, Wikipedia, noticias (GDELT), cálculo exacto,
  temporizadores y memoria.
- **Android:** el proyecto está en `movil/` (WebView + puente nativo para voz, linterna y vibración).
  Falta compilar la APK, para lo cual se necesita JDK 17 y el SDK de Android.

## Seguridad

- Una web abierta en tu navegador no puede hablarle a JARVIS: el núcleo revisa `Origin` y `Host`, también en los WebSocket.

- Por defecto solo escucha en `127.0.0.1`. Si lo expones en la red, exige clave.
- Las llaves viven solo en `.env` (excluido de git). La API nunca las devuelve completas.
- Telegram solo atiende a los IDs autorizados.

## Estructura

```
jarvis/
  proveedores.py   catálogo de IAs gratis (añadir una = añadir un diccionario)
  router.py        rotación, enfriamientos, streaming, protocolo de herramientas
  agente.py        personalidad, contexto, bucle de herramientas, aprendizaje
  herramientas.py  las 31 herramientas
  memoria.py       SQLite: conversaciones, hechos (FTS5), recordatorios
  voz.py           edge-tts      telegram.py   bot      servidor.py   FastAPI + WebSocket
web/               interfaz HUD (reactor, matriz neuronal, voz)
tests/             pruebas del router con proveedores simulados
```

Pruebas: `.venv\Scripts\python -m tests.test_rotacion`, `-m tests.test_impresion3d`, `-m tests.test_modos` y `-m tests.test_claude`
Logs: `data\jarvis.log` · Detener: `scripts\detener.bat` · Arrancar con Windows: `scripts\instalar.ps1 -ConWindows`
