# Plan de la noche del 25 al 26 de diciembre

De 42 ideas encontradas en proyectos parecidos (openWakeWord, isair/jarvis, brocode47/jarvis, Pipecat, Home Assistant Assist, Khoj, Leon,
OpenClaw, screenpipe, Raycast, PowerToys, NotchNook, Wispr Flow, NotebookLM, Anki/FSRS) y las propias, se integran estas. Cada una se
construye, se prueba hasta que funciona y se guarda en su propio commit antes de pasar a la siguiente.

**Reglas:** gratis y sin cuentas nuevas; el micrófono abierto y todo lo que registre actividad se puede apagar de un clic; nada toca
hardware ni mueve archivos sin que se pida; los puertos seriales no se abren solos; lo dicho desde el celular no altera el PC.

## Base
- [x] 0. Funciones en archivos sueltos (`jarvis/extras/`), página «Todo lo que sabe hacer» y candado contra instrucciones escondidas

## Estudiar
- [x] 1. Mis apuntes: pregunta a tus PDF y notas, con archivo y página
- [x] 2. Tarjetas y quices con repetición espaciada (FSRS), también de idiomas con pronunciación
- [x] 3. Podcast de un tema a dos voces, para oír en el celular
- [x] 4. Tutor: pregunta en vez de dar la respuesta, y «explícamelo tú»
- [x] 5. Grabar la clase: transcripción, resumen, tareas y tarjetas

## Hablarle sin manos
- [x] 6. «Hey Jarvis», deja de grabar solo, conversación seguida e interrumpirlo hablando

## La isla
- [x] 7. Temporizadores, pomodoro y cronómetro vivos
- [x] 8. Soltar archivos encima y elegir qué hacer

## Escribir en cualquier programa
- [x] 9. Modo comando: «hazlo más formal» sobre lo seleccionado
- [x] 10. Dictado que se corrige y conoce tu vocabulario
- [x] 11. Copiar el texto de cualquier parte de la pantalla

## Taller
- [x] 12. Calculadora de taller: electrónica, engranajes, baterías, impresión
- [x] 13. Vuelo del cohete: análisis del registro y ventana de lanzamiento según el viento
- [x] 14. Monitor serial de ESP32 que explica los fallos
- [x] 15. Inventario de componentes: qué tengo, dónde, qué me falta

## Día a día
- [x] 16. En qué se va el tiempo del PC y los juegos de Steam
- [x] 17. Ordenar descargas y escaneos con nombre de verdad, con deshacer
- [x] 18. Bitácora de un proyecto para la feria, con evidencia
- [x] 19. Buscar en todo lo que hemos hablado
- [x] 20. Modo exposición: el celular pasa las diapositivas
- [x] 21. Que cualquier programa avise a la isla al terminar

## Cierre
- [x] Revisión final con varios agentes, prueba completa en vivo, README y resumen

**Descartado:** grabar la pantalla todo el tiempo (privacidad), gestos con la cámara (muy pesado y se equivoca), servidores MCP y habilidades de
mercados (código ajeno), instalar Khoj u otro asistente entero (duplica lo que hay).

## Estado (26/12, 03:40)
Terminado. La revisión con agentes confirmó 54 fallos (seguridad, clases, día a día, taller y ventanas) y una segunda mirada, unos 30 más: todos corregidos y con su prueba.
Sin comprobar con equipos reales: grabar desde un celular, un ESP32 por el puerto serial, desconectar un micrófono y el PC bloqueado.
