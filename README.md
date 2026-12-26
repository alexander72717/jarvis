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

Doble clic en `JARVIS-lateral.bat` (o, para que arranque con Windows, `scripts\instalar_inicio.ps1`): aparece la isla
arriba al centro de la pantalla.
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
| Ollama | ollama.com | 100% offline (`OLLAMA_URL`) |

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

- En el PC hablas con la isla: un clic y el micrófono 🎤 de la conversación, o la **tecla rombo**. Graba con el micrófono
  de Windows y lo transcribe Whisper (Groq). En el celular, el micrófono de la app.
- Habla con la voz neuronal de Microsoft que elijas (por defecto **Alonso**, `VOZ` en `.env`), pedida directo a su
  servicio desde JARVIS, sin abrir ningún navegador. Siempre es la misma voz: si el servicio falla se
  reintenta, y sin internet responde por escrito. También puedes elegir en `VOZ` una de **Piper**, que corre en el mismo PC
  (`data/voces`, por ejemplo `es_MX-ald-medium` de huggingface.co/rhasspy/piper-voices). `VOZ_TONO` cambia el tono.
- **En el PC solo habla con audífonos**: si el sonido de Windows sale por parlantes o por un televisor, responde por escrito,
  y si te los quitas a media frase se calla.

## Herramientas (31)

Web y conocimiento: `buscar_web`, `leer_web`, `noticias`, `wikipedia`, `clima`, `calcular`, `fecha_hora`.
Memoria: `recordar`, `buscar_memoria`, `olvidar` (borra todo lo que sabe de un tema y no lo vuelve a aprender solo),
recordatorios (`crear/listar/cancelar`).
PC: `abrir` (cualquier app del menú Inicio/escritorio por nombre aproximado), `multimedia` (volumen, pausa,
siguiente), `ver_pantalla`, `portapapeles`, `estado_sistema`, archivos, `ejecutar_comando`⚠, `energia`⚠.
Servidor: `servidor_estado`, `servidor_comando`⚠, `servidor_encender` (Wake-on-LAN).
Otros: protocolos, `estado_ia` ("¿cuántos tokens me quedan?"), `enviar_al_telefono`.  ⚠ = pide confirmación.

## Telegram (JARVIS desde cualquier lugar, gratis)

1. En Telegram habla con **@BotFather** → `/newbot` → copia el token a `TELEGRAM_TOKEN`.
2. Reinicia JARVIS y escríbele a tu bot: te responde con tu ID. Ponlo en `TELEGRAM_USUARIOS`.
3. Los recordatorios también te llegan al teléfono. No abre puertos (usa long polling).

## Un servidor aparte (opcional)

JARVIS funciona entero en el PC. Si algún día quieres que piense en un servidor siempre encendido, el código lo
sigue permitiendo: `scripts/desplegar_casaos.ps1` (desde PowerShell) lo sube con Docker y el PC se conecta a él como
«nodo» con `JARVIS_HUB` y `JARVIS_HUB_CLAVE`; `scripts/ollama_servidor.sh` le pone una IA local con límites.

## El celular, directo al PC

```
 📱 celular ──(Tailscale, HTTPS)──► 💻 JARVIS en el PC: memoria, historial, recordatorios, IAs y el escritorio
```

1. En el `.env` del PC: `JARVIS_HOST=0.0.0.0`, una `JARVIS_CLAVE` larga y
   `JARVIS_CELULAR_URL=https://<pc>.<tailnet>.ts.net:8443`.
2. HTTPS solo dentro de Tailscale (el micrófono del celular lo exige): `tailscale serve --bg --https=8443 http://127.0.0.1:8765`
3. Clic derecho en la isla → **App para el celular (QR)**, o dile «¿dónde descargo la app?»: sale en la conversación un QR que
   vale 15 minutos. Con Tailscale encendido en el celular, escanéalo.
4. En la página que se abre toca **Instalar** (también está en ⚙ → «Instalar JARVIS como app»; en iPhone, Safari → Compartir → «Agregar a
   inicio»). Queda como una app más. Solo funciona con el PC encendido.

Usarlo desde el celular no cambia nada en el PC: no abre ventanas, no habla ni pausa la música. Si quieres ver algo allá, dilo:
«muéstrame la lista en el PC».

**Archivos entre dispositivos** (pasan por el PC, dentro de Tailscale, y se borran a los 7 días):
- PC → celular: «mándame al celular la factura que tengo en el escritorio» → aparece una tarjeta para descargarla.
- Celular → PC: en Android, **Compartir → JARVIS** (app instalada) o el 📎 de la app; luego «guárdalo en el escritorio
  del PC». Nunca sobrescribe y nunca envía archivos con llaves (.env, SSH, .pem).

## Visuales, tableros y calendario

Nada se abre en una página aparte: todo se ve dentro de JARVIS.
- **Lienzo visual**: cuando ver ayuda más que oír («muéstrame cómo está el PC», «explícame a fondo…») JARVIS dibuja
  medidores, diagramas, pasos o comparaciones. En el PC salen en el **visor**, dentro de la misma ventana de la
  conversación: se ensancha y lo muestra a la izquierda del chat (`scripts/jarvis_visor.py`), aislado, sin acceso a
  internet ni a nada más. ✕ o Esc lo cierran y la ventana vuelve a su tamaño; en la charla queda un «◈ … · ver».
- **Listas**: «hazme una lista de compras con leche y pan», «ya compré la leche», «¿qué me falta?». Tienen casillas: también las marcas,
  editas y completas a mano, en el PC y en el celular, y JARVIS sabe siempre cómo van.
- **Todo queda guardado**: las listas y lo que dibuja. Se ve en el botón de listas de la conversación, y le puedes pedir «abre el
  diagrama del ciclo del agua» o «agrégale un paso» (con *Deshacer* si no te gustó). Vive en `data/guardados/`.
- Los **tableros de análisis** también se abren en el visor, con todo lo que hacen (mover, conectar, responderle).
- El **calendario** de la semana se ve dentro de la misma conversación (el botón 📅 o «muéstrame la semana»): ahí
  agregas, marcas y quitas tareas. El **QR para el celular** aparece en la conversación.
- El visor usa el motor web que ya trae Windows (WebView2, por pywebview): no abre ningún navegador ni ventana de Edge.
- JARVIS responde de memoria lo que ya sabe y busca en internet solo lo reciente; si una acción tarda, te dice
  «en ello» mientras trabaja.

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
- **Control remoto:** pantalla del PC en vivo con ratón y teclado desde un celular emparejado. **Apagado por defecto:** se prende con ⚙ → «Prender el control remoto» o diciendo «prende el control remoto» (pide confirmación). Queda guardado como `CONTROL_REMOTO` en el `.env` del PC, y cada vez que alguien lo toma queda anotado en la conversación del PC y en el registro, sin voz ni ventanas. La IA solo puede abrir el panel, no mover nada. Gira el celular para ver el PC más grande; si la red se corta un momento, vuelve solo.

## Para usarlo de verdad cada día

JARVIS arranca solo con Windows: `scripts/instalar_inicio.ps1` deja la isla arriba al centro (y arranca el núcleo si no está), sin ventanas (con `-Quitar` se deshace). La primera vez que te sientas al PC por la mañana, el panel sale y te cuenta lo del día, una sola vez y nunca en modo juego o enfoque.

## Tareas programadas y resumen de la mañana

«Todos los días a las 7 dame mi resumen», «los lunes a las 9 revisa cómo van las impresoras». El cerebro las hace solo y te avisa en las pantallas y en el celular.

Corren sin nadie presente: lo que pediría confirmación se deniega, y una tarea no puede crear otras. En el servidor, define `TZ` en su `.env` (por ejemplo `TZ=America/Bogota`) o las horas saldrán corridas.

## La isla

En el PC, JARVIS es solo una isla gris arriba al centro de la pantalla, con el aspecto de Windows 11. Muestra lo que vale
la pena ver de un vistazo: la canción que suena con su portada (y se tiñe apenas con su color), un aviso, cuando JARVIS
habla o escucha, o lo que viene en menos de una hora; sin nada de eso queda en reposo como una cápsula pequeña. Para no
estorbar, si el ratón solo pasa por encima se vuelve casi transparente y los clics llegan a lo que hay debajo; si lo dejas
quieto encima medio segundo, crece con los controles de música y lo próximo de tu día. Un clic (o la tecla rombo) despliega debajo la
conversación: una ventana propia de JARVIS, sin navegador, que se guarda sola cuando sigues con otra cosa. Clic derecho:
dejarla abierta, ver lo guardado, instalar la app del celular o salir. Se aparta en juegos o presentaciones a pantalla completa. Toda la interfaz
va en grises con toques de color sutiles. Lo dibujan `scripts/jarvis_lateral.pyw`, `scripts/jarvis_isla.py` y
`scripts/jarvis_conversacion.py`.

## Estudio, taller y día a día

Todo está en **clic derecho en la isla → Todo lo que sabe hacer** (o `/mas` en el celular). Cada función es un archivo de `jarvis/extras/`.

| Para | Qué hace | Dile |
|---|---|---|
| **Manos libres** | Atiende a su nombre. Lo decide el PC, nada sale a internet hasta que lo llamas. Viene apagado: clic derecho en la isla (los modelos, con `scripts\descargar_oido.ps1`; el de la palabra es solo para uso no comercial) | «Oye Jarvis…» |
| **Tiempos** | Temporizadores, pomodoro y cronómetro en la isla | «Pon 25 minutos de física» |
| **Apuntes** | Lee tus PDF, Word y fotos, y responde citando archivo y página | «Según mis apuntes, ¿qué es…?» |
| **Repaso** | Tarjetas con repetición espaciada (FSRS), quices e idiomas con audio | «Hazme tarjetas de…», «¿qué repaso hoy?» |
| **Podcast** | Tus apuntes contados por dos voces | «Hazme un podcast de…» |
| **Tutor** | Te guía con preguntas en vez de darte la respuesta | «Ayúdame a entender…» |
| **Clases** | Graba solo cuando se lo pides, transcribe, resume y saca tareas; el audio se borra después | «Graba la clase de…» |
| **Tu día** | En qué se fue el tiempo en el PC (solo nombres de programas; se guarda en este PC, no entra en los respaldos y se pausa en `/tiempo`; la IA solo ve lo que le preguntes) | «¿En qué se me fue el día?» |
| **Orden** | Propone cómo ordenar Descargas y se puede deshacer | «Ordena mis descargas» |
| **Bitácora** | Arma el informe de un proyecto con sus fotos y cambios | «Arma la bitácora de…» |
| **Exposición** | Cronómetro, notas y control de diapositivas desde el celular | «Modo exposición» |
| **Taller** | Resistencias, pistas de PCB, baterías, engranajes, CNC… con la fórmula, sin que la IA improvise | «¿Qué ancho de pista para 3 A?» |
| **Inventario** | Qué componentes tienes, dónde y qué falta | «Guardé 10 M3x10 en el cajón 2» |
| **Cohete** | Horas buenas para lanzar según el viento, y revisión del CSV de un vuelo | «¿A qué hora puedo lanzar mañana?» |
| **Placas** | Monitor serial que explica por qué falla un ESP32 y en qué línea del programa (solo lee) | «Vigila la placa» |
| **Avisos** | Cualquier programa puede avisarte: `python scripts\avisar.py -- npm run build` avisa cuando ese comando acabe, y si falló | |

**Soltar archivos:** arrastra uno o varios sobre la isla y quédate quieto medio segundo. JARVIS te ofrece resumirlos, hacer tarjetas, unirlos en un PDF, mandarlos al celular…

## Mejora nocturna

Cada noche a las 11 (o al encender el PC, si estaba apagado) JARVIS junta lo que le falló en el día: errores del registro, herramientas que fallaron y las veces que lo corregiste («eso no es», «no funcionó»). Si hay algo, Claude Code lo arregla en una copia aparte (rama `mejora/AAAA-MM-DD`); lo que parezca una llave se tapa antes de enviárselo. Por la mañana el saludo te cuenta qué arregló. Nada se ejecuta ni se aplica hasta que dices «aplica las mejoras»: entonces corre todas las pruebas sin tu `.env` y, si pasan, lo mezcla, lo sube al servidor (necesita `SERVIDOR_USUARIO` en el `.env`) y reinicia. También puedes pedir «revisa ya cómo funcionaste hoy» o «descarta los arreglos». Usa el cupo de tu cuenta de Claude.

## Calendario

Lo que tienes que hacer tú: «anota para el viernes el examen», «todos los días repasar inglés», «¿qué tengo el jueves?», «ya terminé el informe» o «muéstrame la semana». El botón del calendario abre la semana completa dentro de la conversación, donde también puedes agregar, marcar y quitar. El saludo de la mañana incluye lo del día. Vive en el cerebro, así que es el mismo en el PC y en el celular.

## Memoria por proyecto y cierre del día

«¿En qué quedamos con el cohete?» devuelve decisiones, pendientes y notas de ese proyecto, desde cualquier pantalla. JARVIS las anota solo cuando se decide algo. «Programa mi cierre del día a las 9» te cuenta cada noche qué se hizo y qué sigue.

## Atajos del PC

- **Win+Shift+J:** selecciona un texto o un error en cualquier programa y JARVIS te lo traduce o explica en español, en pocos segundos.
- **Win+Shift+K:** dicta, y lo que digas se escribe donde esté el cursor. Otra pulsación termina.
- «¿Qué copié sobre el sensor?» busca en lo que copiaste. El historial vive solo en la RAM y no guarda lo que parece una contraseña.
- «Modo enfoque 50 minutos» calla a JARVIS y las notificaciones de Windows, y te avisa al terminar.

## Copias de seguridad y registro

Cada noche se guarda una copia de la memoria, las listas y dibujos, los tableros, los modos, las tareas y las habilidades en `data/respaldos/` (las últimas 7, sin claves). El PC enlazado se trae también la del cerebro, así un disco dañado en el servidor no se lleva todo. Para restaurar, detén JARVIS y descomprime el `.zip` dentro de `data/`.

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
